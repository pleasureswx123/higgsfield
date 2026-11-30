"""固定序号的引用文本、媒体数组及供应商参数映射验证。"""

import unittest

from pydantic import SecretStr

from module_higgsfield.service.videoplus_request_service import VideoPlusRequestService
from tests.test_higgsfield_model_capabilities import capability


class VideoPlusRequestTests(unittest.TestCase):
    def test_eva_multi_video_methods(self):
        from module_higgsfield.entity.vo.model_capability_vo import ParameterRule, MediaRoleRule
        cap = capability()
        cap.reference_rules.max_total = 50
        cap.reference_rules.roles['first_frame'].min_count = 0
        cap.reference_rules.roles['reference_video'] = MediaRoleRule(mediaTypes=['video'], maxCount=10)
        for name, choices in [('omni_reference_task_type', ['edit', 'extend']), ('extend_direction', ['before', 'after'])]:
            cap.parameters_schema.properties[name] = ParameterRule(type='string', enum=choices)

        def compile_video(lengths, **parameters):
            media = [dict(ordinal=i, mediaRole='reference_video', mediaType='video', seconds=str(length),
                          width=1280, height=720, mimeType='video/mp4', byteSize='4000') for i, length in enumerate(lengths)]
            return VideoPlusRequestService.video('mm-eva-sd-2.5', cap, {
                'compiled': {'compilerVersion': 1, 'media': media, 'promptParagraphs': []},
                'parameters': {'duration': 6, **parameters}
            }, {i: SecretStr(f'https://example.com/{i}') for i in range(len(media))})

        self.assertEqual(compile_video([3]*10)['omni_reference_task_type'], 'reference')
        edited = compile_video([4, 5], omni_reference_task_type='edit')
        self.assertEqual((edited['ratio'], edited['duration']), ('adaptive', -1))
        content = edited['messages'][0]['content']
        self.assertIn('编辑视频 1', content[0]['text'])
        self.assertEqual([item['video_url']['url'] for item in content[1:]],
                         ['https://example.com/0', 'https://example.com/1'])
        extended = compile_video([5], omni_reference_task_type='extend', extend_direction='before')
        self.assertNotIn('extend_direction', extended)
        self.assertIn('向前延长', extended['messages'][0]['content'][0]['text'])
        self.assertEqual(extended['duration'], 6)
        for lengths, mode in [([3], 'edit'), ([16, 15], 'extend'), ([], 'edit')]:
            with self.assertRaises(ValueError):
                compile_video(lengths, omni_reference_task_type=mode)

    def test_reference_dimensions_before_submission(self):
        image = {'ordinal': 0, 'mediaType': 'image', 'mediaRole': 'first_frame', 'height': 100}
        snapshot = {'parameters': {'duration': 6}, 'compiled': {
            'compilerVersion': 1, 'media': [image], 'promptParagraphs': []}}
        urls = {0: SecretStr('https://example.com/reference')}
        for width in (38, 39, 250, 251, 461):
            image['width'] = width
            VideoPlusRequestService.video('mm-eva-sd-2.5', capability(), snapshot, urls)

    def test_frame_ratio_and_ordinary_reference_modes(self):
        cap = capability()
        roles = cap.reference_rules.roles
        roles['first_frame'].min_count = 0
        roles['last_frame'] = roles['first_frame'].model_copy()
        cap.parameters_schema.properties['ratio'] = cap.parameters_schema.properties['resolution'].model_copy(
            update={'enum': ['16:9', 'adaptive']})
        for kinds, expected in [(['first_frame'], 'adaptive'), (['first_frame', 'last_frame'], 'adaptive'),
                                (['reference_image'], '16:9')]:
            media = [dict(ordinal=i, mediaRole=k, mediaType='image') for i, k in enumerate(kinds)]
            snapshot = {'compiled': {'compilerVersion': 1, 'media': media, 'promptParagraphs': []},
                        'parameters': {'duration': 6, 'ratio': '16:9'}}
            urls = {i: SecretStr('https://example.com/test') for i in range(len(media))}
            result = VideoPlusRequestService.video('mm-eva-sd-2.5', cap, snapshot, urls)
            self.assertEqual(result['ratio'], expected)

    def test_asset_reference_and_url_keep_original_order(self) -> None:
        snapshot = {
            'parameters': {'duration': 6},
            'compiled': {
                'compilerVersion': 1,
                'media': [
                    {'ordinal': 0, 'mediaType': 'image', 'mediaRole': 'reference_image'},
                    {'ordinal': 1, 'mediaType': 'image', 'mediaRole': 'reference_image'},
                ],
                'promptParagraphs': [[{'type': 'reference', 'ordinals': [0, 1]}]],
            },
        }
        urls = {0: SecretStr('https://example.com/room.png'), 1: SecretStr('asset://asset-20261023155807-t6lpb')}
        cap = capability()
        cap.reference_rules.roles['first_frame'].min_count = 0
        result = VideoPlusRequestService.video('mm-eva-sd-2.5', cap, snapshot, urls)
        content = result['messages'][0]['content']
        self.assertEqual(content[0]['text'], '图片 1、图片 2')
        self.assertEqual(content[1]['image_url']['url'], urls[0].get_secret_value())
        self.assertEqual(content[2]['image_url']['url'], urls[1].get_secret_value())
        for invalid in ('asset://wrong-id', 'asset://asset-valid/path', 'asset://asset-valid?key=value'):
            with self.subTest(url=invalid), self.assertRaises(ValueError):
                VideoPlusRequestService.video('mm-eva-sd-2.5', cap, snapshot, {**urls, 1: SecretStr(invalid)})

    def test_mentions_use_fixed_order_and_audio_is_mapped(self) -> None:
        snapshot = {
            'parameters': {'duration': 6},
            'compiled': {
                'compilerVersion': 1,
                'media': [
                    {'ordinal': 0, 'mediaType': 'image', 'mediaRole': 'first_frame'},
                    {'ordinal': 1, 'mediaType': 'image', 'mediaRole': 'reference_image'},
                ],
                'promptParagraphs': [[{'type': 'text', 'text': '使用'}, {'type': 'reference', 'ordinals': [1, 0]}]],
            },
        }
        result = VideoPlusRequestService.video(
            'test-model',
            capability(),
            snapshot,
            {
                0: SecretStr('https://example.com/first'),
                1: SecretStr('https://example.com/reference'),
            },
        )
        self.assertEqual(result['generate_audio'], False)
        self.assertNotIn('audio', result)
        content = result['messages'][0]['content']
        self.assertEqual(content[0], {'type': 'text', 'text': '使用图片 2、图片 1'})
        self.assertEqual(content[1]['role'], 'first_frame')
        self.assertEqual(content[2]['image_url']['url'], 'https://example.com/reference')
        self.assertEqual(snapshot['parameters'], {'duration': 6})
        with self.assertRaises(ValueError):
            VideoPlusRequestService.video('test-model', capability(), snapshot)
