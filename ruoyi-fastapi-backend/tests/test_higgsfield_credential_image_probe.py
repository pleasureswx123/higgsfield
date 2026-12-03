"""单张探针按能力编译，真实图片解码后才确认模型可用。"""
import base64
import io
import json
import unittest
from types import SimpleNamespace
from PIL import Image
from module_higgsfield.service.credential_test_image_probe_service import CredentialTestImageProbeService, UnsupportedCredentialProbe
from module_higgsfield.service.provider_http_service import ProviderHttpResult
from module_higgsfield.service.storage_service import StorageService


class CredentialImageProbeTests(unittest.TestCase):
    def binding(self, **changes):
        capabilities = {'parametersSchema': {'properties': {'n': {'type': 'integer', 'minimum': 1, 'maximum': 10}}},
                        'referenceRules': {'maxTotal': 0}, 'defaultParameters': {'n': 10}}
        values = dict(model_kind='image', config=SimpleNamespace(adapter_version='videoplus-v1'),
                      model_version=SimpleNamespace(gateway_alias='fixture-image', capabilities=capabilities))
        return SimpleNamespace(**(values | changes))

    def response(self, data=None, **changes):
        if data is None:
            handle = io.BytesIO()
            Image.new('RGB', (16, 16), 'blue').save(handle, format='PNG')
            data = handle.getvalue()
        inner = {'images': [{'b64_json': base64.b64encode(data).decode()}],
                 'output_format': 'png', 'size': '16x16'} | changes
        return ProviderHttpResult(transport='response', http_status=200,
            body={'id': 'probe-1', 'choices': [{'message': {'content': json.dumps(inner)}}]})

    def parse(self, response, max_pixels=1000, native=False):
        # 调用生产媒体校验实现，仅绕过无关的磁盘目录初始化。
        verifier = SimpleNamespace(policy=SimpleNamespace(max_pixels=max_pixels))
        return CredentialTestImageProbeService.parse(response, max_bytes=10000, native=native,
            verify_media=lambda handle: StorageService.verify_media(verifier, handle))

    def test_single_output_overrides_batch_default_and_rejects_other_probe(self):
        payload = CredentialTestImageProbeService.compile(self.binding())
        self.assertEqual(payload['n'], 1)
        self.assertEqual(payload['model'], 'fixture-image')
        for changes in ({'model_kind': 'video'}, {'model_version': None},
                        {'config': SimpleNamespace(adapter_version='unknown')}):
            with self.assertRaises(UnsupportedCredentialProbe):
                CredentialTestImageProbeService.compile(self.binding(**changes))
        binding = self.binding()
        binding.model_version.capabilities['parametersSchema']['properties']['n']['minimum'] = 2
        with self.assertRaises(UnsupportedCredentialProbe):
            CredentialTestImageProbeService.compile(binding)

    def test_native_single_image_and_usage(self):
        binding = self.binding()
        binding.config.base_url = 'https://mode-gw.videoplus.cc/gw/'
        binding.model_version.gateway_alias = 'mm-imagen2'
        payload = CredentialTestImageProbeService.compile(binding)
        self.assertEqual(set(payload), {'model', 'prompt', 'n'})
        self.assertEqual(payload['n'], 1)
        legacy = self.response().body['choices'][0]['message']['content']
        body = {'data': json.loads(legacy)['images'], 'usage': {'input_tokens': 5, 'output_tokens': 30}}
        response = ProviderHttpResult(transport='response', http_status=200, body=body)
        result = self.parse(response, native=True)
        self.assertTrue(result.diagnostic.model_verified)
        self.assertEqual(result.image_fact.usage['output_tokens'], '30')
        body['data'] = [{'url': 'https://example.org/unverified.png'}]
        self.assertFalse(self.parse(response, native=True).diagnostic.model_verified)

    def test_configured_gateway_edit_is_reproducible_and_uses_selected_parameters(self):
        binding = self.binding()
        binding.config.base_url = 'https://mode-gw.videoplus.cc/gw/'
        binding.model_version.gateway_alias = 'mm-imagen2'
        binding.model_version.capabilities = {
            'parametersSchema': {'properties': {k: {'type': t} for k, t in (
                ('aspect_ratio', 'string'), ('resolution', 'string'), ('quality', 'string'), ('output_format', 'string'),
                ('n', 'integer'), ('output_compression', 'integer'))}},
            'referenceRules': {'maxTotal': 16, 'roles': {'reference_image': {'mediaTypes': ['image'], 'maxCount': 16}}}}
        options = dict(operation='edit', ratio='16:9', resolution='2K', quality='high', format='webp',
                       compression=88, prompt='保留构图，换成红色')
        body = CredentialTestImageProbeService.compile(binding, options)
        self.assertEqual(body, CredentialTestImageProbeService.compile(binding, options))
        self.assertEqual(body['size'], '2048x1152')
        self.assertEqual(body['output_compression'], 88)
        self.assertEqual(body['prompt'], options['prompt'])
        self.assertTrue(body['images'][0].startswith('data:image/png;base64,'))
        with self.assertRaises(ValueError):
            CredentialTestImageProbeService.compile(binding, dict(options, ratio='1:1', resolution='4K'))

    def test_verified_pixels_pass_without_fabricating_usage(self):
        result = self.parse(self.response())
        self.assertTrue(result.diagnostic.model_verified)
        self.assertEqual(result.diagnostic.output_count, 1)
        self.assertEqual(result.image_fact.usage, {})
        self.assertNotIn('b64_json', str(result.diagnostic.model_dump()))

    def test_invalid_pixels_mismatch_and_limits_never_pass(self):
        for response in (self.response(b'not-an-image'), self.response(b'\x89PNG\r\n\x1a\ncorrupt'),
                         self.response(size='32x32'), self.response(output_format='jpeg'), self.response(output_format='exe'),
                         ProviderHttpResult(transport='response', http_status=200, body={'ok': True})):
            self.assertFalse(self.parse(response).diagnostic.model_verified)
        self.assertFalse(self.parse(self.response(), max_pixels=1).diagnostic.model_verified)

    def test_nullable_gateway_metadata_requires_real_valid_pixels(self):
        # 实际网关可返回空声明；格式和尺寸仍由原始图片解码验证。
        result = self.parse(self.response(output_format=None, size=None,
            usage={'input_tokens': 16, 'output_tokens': 8232}))
        self.assertTrue(result.diagnostic.model_verified)
        self.assertEqual(result.image_fact.usage['output_tokens'], '8232')
        self.assertFalse(self.parse(self.response(b'broken', output_format=None, size=None)).diagnostic.model_verified)
        self.assertFalse(self.parse(self.response(output_format='', size=None)).diagnostic.model_verified)
        self.assertFalse(self.parse(self.response(output_format=None, size='')).diagnostic.model_verified)

    def test_auth_rejection_and_transport_unknown_are_distinct(self):
        rejected = self.parse(ProviderHttpResult(transport='response', http_status=401, body={'error': 'secret'}))
        self.assertEqual(rejected.diagnostic.issue, 'AUTH_REJECTED')
        unknown = self.parse(ProviderHttpResult(transport='timeout'))
        self.assertEqual(unknown.diagnostic.acceptance, 'unknown')
        self.assertFalse(unknown.diagnostic.model_verified)
        error = self.parse(ProviderHttpResult(transport='response', http_status=500, body={}))
        self.assertEqual(error.diagnostic.acceptance, 'unknown')
