"""图片请求固定顺序、契约参数边界及原始快照不变性。"""

import copy
import unittest

from pydantic import SecretStr, ValidationError

from exceptions.exception import ServiceWarning
from module_higgsfield.entity.vo.model_capability_vo import ModelCapabilities
from module_higgsfield.service.image_request_service import ImageRequestService


def capability() -> ModelCapabilities:
    return ModelCapabilities.model_validate(
        {
            'parametersSchema': {
                'properties': {
                    'n': {'type': 'integer'},
                    'size': {'type': 'string'},
                    'quality': {'type': 'string'},
                    'output_format': {'type': 'string'},
                    'output_compression': {'type': 'integer'},
                    'moderation': {'type': 'string'},
                }
            },
            'defaultParameters': {'n': 1, 'size': 'auto', 'output_format': 'png'},
            'referenceRules': {'maxTotal': 16, 'roles': {'reference_image': {'mediaTypes': ['image'], 'maxCount': 16}}},
        }
    )


def snapshot() -> dict:
    return {
        'parameters': {},
        'compiled': {
            'compilerVersion': 1,
            'media': [],
            'promptParagraphs': [[{'type': 'text', 'text': '晨光中的摄影棚'}]],
        },
    }


class ImageRequestTests(unittest.TestCase):
    def test_inline_reference_limits(self):
        from unittest.mock import patch
        from module_higgsfield.service.image_reference_policy import MAX_IMAGE_URL_LENGTH, validate_image_references

        for mime in ('image/png', 'image/jpeg', 'image/webp'):
            limit = (MAX_IMAGE_URL_LENGTH - len(f'data:{mime};base64,')) // 4 * 3
            item = {'mimeType': mime, 'byteSize': limit}
            with self.subTest(mime=mime), patch.dict('os.environ', clear=True):
                validate_image_references([item] * 16)
                with self.assertRaisesRegex(ValueError, '单图上限'):
                    validate_image_references([{**item, 'byteSize': limit + 1}])
                with self.assertRaisesRegex(ValueError, '16 张'):
                    validate_image_references([item] * 17)

    def test_custom_dimensions_and_transparency(self):
        from module_higgsfield.service.image_size_service import ImageSizeService
        from module_higgsfield.entity.vo.image_request_vo import ImageRequestParameters
        values = ImageSizeService.parameters({'aspect_ratio': 'Custom', 'resolution': '2K', 'custom_size': '1536x864'})
        self.assertEqual(values, {'size': '1536x864'})
        self.assertEqual(ImageRequestParameters(**values, background='transparent', output_format='webp').size, '1536x864')
        with self.assertRaises(ValueError):
            ImageRequestParameters(**values, background='transparent', output_format='jpeg')

    def test_native_background_requires_published_parameter(self):
        source = snapshot()
        current = capability()
        self.assertNotIn('background', ImageRequestService.compile('mm-imagen2', current, source, native=True))
        source['parameters'] = {'background': 'transparent'}
        with self.assertRaises(ServiceWarning) as caught:
            ImageRequestService.compile('mm-imagen2', current, source, native=True)
        self.assertEqual(caught.exception.data['errorCode'], 'MODEL_PARAMETER_UNKNOWN')

        # 模拟新版本显式开放背景参数，只验证本地组包，不调用供应商。
        config = current.model_dump(by_alias=True)
        config['parametersSchema']['properties']['background'] = {
            'type': 'string', 'enum': ['auto', 'opaque', 'transparent'],
        }
        enabled = ModelCapabilities.model_validate(config)
        for fmt in ('png', 'webp', 'jpeg'):
            for edit in (False, True):
                with self.subTest(fmt=fmt, edit=edit):
                    source['parameters']['output_format'] = fmt
                    source['compiled']['media'] = [
                        {'ordinal': 0, 'mediaRole': 'reference_image', 'mediaType': 'image'}
                    ] if edit else []
                    urls = {0: SecretStr('https://example.com/base.png')} if edit else {}
                    if fmt == 'jpeg':
                        with self.assertRaisesRegex(ValidationError, '透明背景'):
                            ImageRequestService.compile('mm-imagen2', enabled, source, urls, native=True)
                        continue
                    payload = ImageRequestService.compile('mm-imagen2', enabled, source, urls, native=True)
                    self.assertEqual(payload['background'], 'transparent')
                    self.assertEqual(payload['output_format'], fmt)
                    self.assertEqual('images' in payload, edit)

    def test_transparent_admin_preview(self):
        from types import SimpleNamespace
        from module_higgsfield.service.credential_test_image_probe_service import CredentialTestImageProbeService
        from module_higgsfield.service.gateway_image_test import BASE

        config = capability().model_dump(by_alias=True)
        for field in ('aspect_ratio', 'resolution', 'background'):
            config['parametersSchema']['properties'][field] = {'type': 'string'}
        config['defaultParameters'].pop('size')
        binding = SimpleNamespace(config=SimpleNamespace(base_url=BASE), model_kind='image',
                                  model_version=SimpleNamespace(gateway_alias='mm-imagen2', capabilities=config))
        for operation in ('generate', 'edit'):
            options = {'operation': operation, 'background': 'transparent'}
            body = CredentialTestImageProbeService.compile(binding, options)
            self.assertEqual(body['background'], 'transparent')
            self.assertIn('透明', body['prompt'])
            self.assertEqual('images' in body, operation == 'edit')
            custom = CredentialTestImageProbeService.compile(binding, {**options, 'prompt': '蓝色小球'})
            self.assertEqual(custom['prompt'], '蓝色小球')
            with self.assertRaisesRegex(ValidationError, '透明背景'):
                CredentialTestImageProbeService.compile(binding, {**options, 'format': 'jpeg'})

    def test_native_edit_rejects_undeclared_mask(self):
        source = snapshot()
        source['compiled']['media'] = [{'ordinal': 0, 'mediaRole': 'reference_image', 'mediaType': 'image'}]
        urls = {0: SecretStr('https://example.com/base.png')}
        for mask in ('https://example.com/mask.png', {'image_url': 'https://example.com/mask.png'}):
            source['parameters'] = {'mask': mask}
            with self.assertRaises(ServiceWarning) as caught:
                ImageRequestService.compile('mm-imagen2', capability(), source, urls, native=True)
            self.assertEqual(caught.exception.data['errorCode'], 'MODEL_PARAMETER_UNKNOWN')

    def test_gateway_generation_and_edit_contract(self):
        from module_higgsfield.service.gateway_image_test import EDIT_PATH, IMAGE_PATH, image_path
        source = snapshot()
        source['parameters'] = {'size': '2048x1152', 'quality': 'medium', 'output_format': 'webp',
                                'output_compression': 80, 'n': 3}
        generate = ImageRequestService.compile('mm-imagen2', capability(), source, native=True)
        self.assertEqual(image_path(generate), IMAGE_PATH)
        self.assertEqual(generate['size'], '2048x1152')
        self.assertEqual(generate['output_compression'], 80)
        self.assertNotIn('images', generate)
        source['compiled']['media'] = [{'ordinal': i, 'mediaRole': 'reference_image', 'mediaType': 'image'} for i in range(2)]
        urls = {i: SecretStr(f'https://example.com/{i}.png') for i in range(2)}
        edited = ImageRequestService.compile('mm-imagen2', capability(), source, urls, native=True)
        self.assertEqual(image_path(edited), EDIT_PATH)
        self.assertEqual(edited['images'], [urls[i].get_secret_value() for i in range(2)])
        self.assertEqual(edited['n'], 3)

    def test_text_defaults_and_png_compression_not_sent(self) -> None:
        source = snapshot()
        source['parameters'] = {'n': 2, 'output_compression': 50}
        before = copy.deepcopy(source)
        result = ImageRequestService.compile('mm-imagen2', capability(), source)
        self.assertEqual(result['messages'], [{'role': 'user', 'content': '晨光中的摄影棚'}])
        self.assertEqual(result['n'], 2)
        self.assertNotIn('output_compression', result)
        self.assertEqual(source, before)
        source['parameters']['output_format'] = 'jpeg'
        self.assertEqual(ImageRequestService.compile('mm-imagen2', capability(), source)['output_compression'], 50)

    def test_fixed_media_order_and_mentions(self) -> None:
        source = snapshot()
        source['compiled']['media'] = [
            {'ordinal': i, 'mediaType': 'image', 'mediaRole': 'reference_image'} for i in range(2)
        ]
        source['compiled']['promptParagraphs'][0].append({'type': 'reference', 'ordinals': [1, 0]})
        urls = {i: SecretStr(f'https://media.example/{i}') for i in range(2)}
        result = ImageRequestService.compile('mm-imagen2', capability(), source, urls)
        content = result['messages'][0]['content']
        self.assertEqual(content[0]['text'], '晨光中的摄影棚图片 2、图片 1')
        self.assertEqual(content[1], {'type': 'image_url', 'image_url': {'url': 'https://media.example/0'}})
        with self.assertRaises(ValueError):
            ImageRequestService.compile('mm-imagen2', capability(), source)
        source['compiled']['promptParagraphs'][0][-1]['ordinals'] = [False]
        with self.assertRaises(ValueError):
            ImageRequestService.compile('mm-imagen2', capability(), source, urls)

    def test_contract_limits_override_loose_capability(self) -> None:
        for parameters in (
            {'n': 11},
            {'size': '3841x1024'},
            {'size': '1025x1024'},
            {'size': '3840x1024'},
            {'size': '1024x576'},
            {'size': '576x1024'},
            {'size': '3840x3840'},
            {'quality': 'extreme'},
            {'moderation': 'low'},
            {'output_compression': 101},
        ):
            source = snapshot()
            source['parameters'] = parameters
            with self.subTest(parameters=parameters), self.assertRaises(ValidationError):
                ImageRequestService.compile('mm-imagen2', capability(), source)
        for size in ('auto', '3840x1280', '1024x1024', '1024x640', '2048x1152', '3840x2160'):
            source = snapshot()
            source['parameters'] = {'size': size}
            self.assertEqual(ImageRequestService.compile('mm-imagen2', capability(), source)['size'], size)

    def test_prompt_length_and_empty_prompt_rejected(self) -> None:
        for prompt in (' ', '图' * 32001):
            source = snapshot()
            source['compiled']['promptParagraphs'][0][0]['text'] = prompt
            with self.assertRaises(ValueError):
                ImageRequestService.compile('mm-imagen2', capability(), source)
