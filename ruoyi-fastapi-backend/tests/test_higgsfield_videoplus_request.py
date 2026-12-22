"""固定序号的引用文本、媒体数组及供应商参数映射验证。"""

import unittest

from pydantic import SecretStr

from module_higgsfield.service.videoplus_request_service import VideoPlusRequestService
from tests.test_higgsfield_model_capabilities import capability


class VideoPlusRequestTests(unittest.TestCase):
    def test_h3_native_audio_and_tail_frame(self):
        from module_higgsfield.entity.vo.model_capability_vo import MediaRoleRule
        cap = capability()
        cap.reference_rules.roles['first_frame'].min_count = 0
        cap.reference_rules.roles['last_frame'] = MediaRoleRule(mediaTypes=['image'], maxCount=1)
        cap.reference_rules.roles['reference_audio'] = MediaRoleRule(mediaTypes=['audio'], maxCount=3)

        def compile_item(*items):
            return VideoPlusRequestService.video('mm-h3', cap, {
                'parameters': {'duration': 6}, 'compiled': {'compilerVersion': 1, 'media': [dict(item, ordinal=i) for i, item in enumerate(items)],
                'promptParagraphs': [[{'type': 'text', 'text': '海边日出'}]]}},
                {i: SecretStr('https://example.com/media') for i in range(len(items))}, native=True)

        audio = dict(mediaRole='reference_audio', mediaType='audio', seconds='15', mimeType='audio/wav', byteSize=100)
        picture = dict(mediaRole='reference_image', mediaType='image', width=1280, height=720, mimeType='image/png', byteSize=100)
        with self.assertRaisesRegex(ValueError, '先添加参考图或视频'):
            compile_item(audio)
        self.assertEqual(compile_item(audio, picture)['content'][1]['role'], 'reference_audio')
        with self.assertRaisesRegex(ValueError, '15 秒'):
            compile_item(dict(audio, seconds='16'), picture)
        tail = dict(mediaRole='last_frame', mediaType='image', width=1280, height=720, mimeType='image/png', byteSize=100)
        self.assertEqual(compile_item(tail)['ratio'], 'adaptive')
        with self.assertRaisesRegex(ValueError, '宽高比'):
            compile_item(dict(tail, mediaRole='reference_image', height=256))
        with self.assertRaisesRegex(ValueError, '30 MB'):
            compile_item(dict(tail, byteSize=30_000_001))

    def test_eva_sample_poll_from_job_34(self):
        from datetime import datetime, timedelta, timezone
        from module_higgsfield.service.sample_video_service import SampleVideoService

        identity = 'cgt-20261207140630-pg4dv'
        receipt = {'id': identity, 'model': 'eva-video-2.5-t2v-480p-720p', 'draft': True,
                   'status': 'succeeded', 'resolution': '480p', 'created_at': 1796623590}
        created = datetime.fromtimestamp(receipt['created_at'], timezone.utc)
        def parse(body):
            return SampleVideoService.reference(body, created, expected_task_id=identity)
        self.assertEqual(parse(receipt), {'id': identity, 'expiresAt': (created + timedelta(days=14)).isoformat()})
        for change in ({'id': 'other'}, {'draft': False}, {'status': 'running'}, {'resolution': '1080p'},
                       {'model': 'another-model'}, {'cgtid': 'one', 'draft_task_id': 'two'}):
            self.assertIsNone(parse(receipt | change))

    def test_nova_sample_poll_from_job_37(self):
        from datetime import datetime, timedelta, timezone
        from module_higgsfield.service.sample_video_service import SampleVideoService

        identity = 'cgt-20261207143518-jhae2'
        receipt = {'id': identity, 'model': 'nova-video-2.5-t2v-480p-720p', 'draft': True,
                   'status': 'succeeded', 'resolution': '480p', 'created_at': 1796625319}
        created = datetime.fromtimestamp(receipt['created_at'], timezone.utc)
        reference = SampleVideoService.reference(receipt, created, expected_task_id=identity)
        self.assertEqual(reference, {'id': identity, 'expiresAt': (created + timedelta(days=14)).isoformat()})
        for change in ({'id': 'other'}, {'status': 'running'}, {'draft': False}, {'resolution': '720p'}):
            self.assertIsNone(SampleVideoService.reference(receipt | change, created, expected_task_id=identity))

    def test_completed_sample_and_historical_exchange(self):
        import asyncio
        from datetime import datetime, timezone
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, patch
        from module_higgsfield.dao.provider_call_dao import ProviderCallDao
        from module_higgsfield.service.sample_video_service import SampleVideoService

        job = SimpleNamespace(job_id=1, upstream_task_id='example-1', create_time=datetime.now(timezone.utc),
                              input_snapshot={'videoStage': 'sample'})
        for family in ('eva', 'nova'):
            receipt = {'id': job.upstream_task_id, 'model': f'{family}-video-2.5-t2v-480p-720p',
                       'draft': True, 'resolution': '480p', 'status': 'completed'}
            exchanges = {
                'wrong-task': {'httpStatus': 200, 'response': receipt | {'id': 'other', 'cgtid': 'wrong'}},
                'still-running': {'httpStatus': 200, 'response': receipt | {'status': 'running', 'cgtid': 'wrong'}},
                'not-sample': {'httpStatus': 200, 'response': receipt | {'draft': False, 'cgtid': 'wrong'}},
                'failed-http': {'httpStatus': 500, 'response': receipt | {'cgtid': 'wrong'}},
                'success': {'httpStatus': 201, 'response': receipt},
            }
            with patch.object(ProviderCallDao, 'sample_reference', AsyncMock(return_value=None)), patch.object(
                    ProviderCallDao, 'successful_sample_poll', AsyncMock(return_value=exchanges)):
                reference = asyncio.run(SampleVideoService.saved_reference(None, job))
            self.assertEqual(reference['id'], job.upstream_task_id)

    def test_sample_limits_and_reference_evidence(self):
        from datetime import datetime, timezone
        from module_higgsfield.entity.vo.generation_input_vo import GenerationInput
        from module_higgsfield.service.sample_video_service import SampleVideoService

        request = dict(projectId='1', modelVersionId='5', kind='video', prompt={}, references=[])
        for resolution in ('720p', '1080p', '4k'):
            with self.assertRaises(ValueError):
                GenerationInput(**request, videoStage='sample', parameters={'resolution': resolution})
        for parameters in ({'resolution': '720p'}, {'resolution': '1080p', 'duration': 5},
                           {'output_format': 'mp4'}, {'resolution': '4k', 'output_format': 'avi'},
                           {'resolution': '1080p', 'output_format': None}):
            with self.assertRaises(ValueError):
                GenerationInput(**request, videoStage='final', sourceJobId='1', parameters=parameters)
        for alias in ('mm-eva-sd-2.5', 'mm-nova-sd-2.5'):
            for resolution in ('1080p', '4k'):
                for fmt in ('mp4', 'mov'):
                    params = {'resolution': resolution, 'output_format': fmt}
                    final = GenerationInput(**request, videoStage='final', sourceJobId='1', parameters=params)
                    snapshot = {**final.model_dump(by_alias=True), 'sampleReferenceId': 'sample-id'}
                    self.assertEqual(VideoPlusRequestService.video(alias, capability(), snapshot, native=True),
                                     {'model': alias, 'content': [{'type': 'draft_task', 'draft_task': {'id': 'sample-id'}}],
                                      **params})
        now = datetime.now(timezone.utc)
        for response in ({'id': 'query-only'}, {'cgtid': 'one', 'draft_task_id': 'two'}, {'cgtid': 'https://invalid'}):
            self.assertIsNone(SampleVideoService.reference(response, now))
        with self.assertRaises(ValueError):
            VideoPlusRequestService.video('mm-eva-sd-2.5', capability(), {'videoStage': 'sample'}, native=False)

    def test_eva_multi_video_methods(self):
        from module_higgsfield.entity.vo.model_capability_vo import ParameterRule, MediaRoleRule
        cap = capability()
        cap.reference_rules.max_total = 50
        cap.reference_rules.roles['first_frame'].min_count = 0
        cap.reference_rules.roles['reference_video'] = MediaRoleRule(mediaTypes=['video'], maxCount=10)
        for name, choices in [('output_format', ['mp4', 'mov']), ('omni_reference_task_type', ['edit', 'extend']), ('extend_direction', ['before', 'after'])]:
            cap.parameters_schema.properties[name] = ParameterRule(type='string', enum=choices)

        def compile_video(lengths, *, native=False, alias='mm-eva-sd-2.5', **parameters):
            media = [dict(ordinal=i, mediaRole='reference_video', mediaType='video', seconds=str(length),
                          width=1280, height=720, mimeType='video/mp4', byteSize='4000') for i, length in enumerate(lengths)]
            return VideoPlusRequestService.video(alias, cap, {
                'compiled': {'compilerVersion': 1, 'media': media, 'promptParagraphs': []},
                'parameters': {'duration': 6, **parameters}
            }, {i: SecretStr(f'https://example.com/{i}') for i in range(len(media))}, native=native)

        for alias in ('mm-eva-sd-2.5', 'mm-nova-sd-2.5'):
            for method in (None, 'edit', 'extend'):
                media = [dict(ordinal=0, mediaRole='reference_video', mediaType='video', seconds='6',
                              width=1280, height=720, mimeType='video/mp4', byteSize='4000', virtualPortrait=True)]
                snapshot = {'compiled': {'compilerVersion': 1, 'media': media, 'promptParagraphs': [[{'type': 'text', 'text': '参考动作'}]]},
                            'parameters': {'duration': 6, **({'omni_reference_task_type': method} if method else {})}}
                urls = {0: SecretStr('asset://asset-video-123')}
                video = VideoPlusRequestService.video(alias, cap, snapshot, urls, native=True)['content'][-1]
                self.assertEqual(video, {'type': 'video_url', 'role': 'reference_video', 'video_url': {'url': 'asset://asset-video-123'}})
                media[0].pop('virtualPortrait')
                with self.assertRaises(ValueError):
                    VideoPlusRequestService.video(alias, cap, snapshot, urls, native=True)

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
        cap.reference_rules.roles['reference_audio'] = MediaRoleRule(mediaTypes=['audio'], maxCount=10)
        clip = dict(mediaRole='reference_video', mediaType='video', seconds='4', width=1280, height=720,
                    mimeType='video/mp4', byteSize=4000)
        audio = dict(mediaRole='reference_audio', mediaType='audio', seconds='3', mimeType='audio/wav', byteSize=100)
        media = [dict(item, ordinal=i) for i, item in enumerate([audio, clip, clip])]
        for direction, prefix in [('before', '向前'), ('after', '向后')]:
            body = VideoPlusRequestService.video('mm-nova-sd-2.5', cap, {
                'compiled': {'compilerVersion': 1, 'media': media,
                             'promptParagraphs': [[{'type': 'reference', 'ordinals': [2]}]]},
                'parameters': {'duration': 6, 'omni_reference_task_type': 'extend', 'extend_direction': direction},
            }, {i: SecretStr(f'https://example.com/{i}') for i in range(3)}, native=True)
            self.assertEqual(body['content'][0]['text'], f'{prefix}延长视频 1。视频 2')
            self.assertEqual([item['role'] for item in body['content'][1:]],
                             ['reference_audio', 'reference_video', 'reference_video'])
        for alias in ('mm-eva-sd-2.5', 'mm-nova-sd-2.5'):
            for mode, duration in [('edit', -1), ('extend', 6)]:
                result = compile_video([5], native=True, alias=alias, omni_reference_task_type=mode,
                                       output_format='mov', bitrate_mode='high')
                self.assertNotIn('bitrate_mode', result)
                self.assertEqual((result['ratio'], result['duration']), ('adaptive', duration))
                self.assertEqual(result['omni_reference_task_type'], mode)
                self.assertEqual(result['output_format'], 'mov')
                self.assertIn('视频 1', result['content'][0]['text'])
                self.assertEqual(result['content'][1], {'type': 'video_url', 'role': 'reference_video',
                                                        'video_url': {'url': 'https://example.com/0'}})
        for lengths, mode in [([3], 'edit'), ([16, 15], 'extend'), ([], 'edit')]:
            with self.assertRaises(ValueError):
                compile_video(lengths, omni_reference_task_type=mode)

    def test_edit_source_swap_preserves_mentioned_video(self):
        from module_higgsfield.entity.vo.model_capability_vo import ParameterRule, MediaRoleRule
        from module_higgsfield.entity.vo.reference_vo import ReferenceInput
        from module_higgsfield.service.reference_compile_service import ReferenceCompileService

        cap = capability()
        cap.reference_rules.roles['first_frame'].min_count = 0
        cap.reference_rules.roles['reference_video'] = MediaRoleRule(mediaTypes=['video'], maxCount=10)
        cap.parameters_schema.properties['omni_reference_task_type'] = ParameterRule(type='string', enum=['edit'])
        metadata = dict(mediaType='video', seconds='5', width=1280, height=720, mimeType='video/mp4', byteSize='4000')
        for order, mentioned_number in [(('10', '11'), 2), (('11', '10'), 1)]:
            rows = [dict(referenceKey=version, assetVersionId=version, ordinal=i, mediaRole='reference_video')
                    for i, version in enumerate(order)]
            payload = ReferenceInput(references=rows, prompt={'content': [{'content': [
                {'type': 'text', 'text': '采用这个镜头的色调：'}, {'type': 'mention', 'referenceKey': '11'},
            ]}]})
            compiled = ReferenceCompileService.compile(payload, dict.fromkeys(order, metadata))
            urls = {i: SecretStr(f'https://example.com/{version}.mp4') for i, version in enumerate(order)}
            for alias in ('mm-eva-sd-2.5', 'mm-nova-sd-2.5'):
                request = VideoPlusRequestService.video(alias, cap, {
                    'parameters': {'duration': 6, 'omni_reference_task_type': 'edit'}, 'compiled': compiled,
                }, urls, native=True)
                prompt, source, reference = request['content']
                self.assertEqual(prompt['text'], f'编辑视频 1。采用这个镜头的色调：视频 {mentioned_number}')
                self.assertEqual(source['video_url']['url'], f'https://example.com/{order[0]}.mp4')
                self.assertEqual(reference['video_url']['url'], f'https://example.com/{order[1]}.mp4')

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

    def test_seedance_guided_frames(self):
        from copy import deepcopy
        from module_higgsfield.entity.vo.model_capability_vo import MediaRoleRule

        cap = capability()
        rules = cap.reference_rules
        rules.max_total = 6
        rules.roles['first_frame'].min_count = 0
        rules.roles['last_frame'] = rules.roles['first_frame'].model_copy()
        rules.roles['reference_image'].max_count = 3
        for kind in ('video', 'audio'):
            rules.roles['reference_' + kind] = MediaRoleRule(mediaTypes=[kind], maxCount=1)

        def build(alias, roles, paragraphs, native=True):
            media = [dict(ordinal=i, mediaRole=role, mediaType=role.split('_')[1] if role in (
                'reference_video', 'reference_audio') else 'image', seconds='5', mimeType='audio/wav', byteSize=100)
                for i, role in enumerate(roles)]
            snapshot = {'parameters': {'duration': 6}, 'compiled': {
                'compilerVersion': 1, 'videoAdaptation': 1, 'media': media, 'promptParagraphs': paragraphs}}
            original = deepcopy(snapshot)
            urls = {i: SecretStr(f'https://example.com/{i}') for i in range(len(media))}
            result = VideoPlusRequestService.video(alias, cap, snapshot, urls, native=native)
            self.assertEqual(snapshot, original)
            return result

        mixed = ['reference_video', 'reference_image', 'last_frame', 'reference_audio', 'first_frame']
        for alias in ('mm-eva-sd-2.5', 'mm-nova-sd-2.5'):
            result = build(alias, mixed, [[{'type': 'text', 'text': '参考'}, {'type': 'reference', 'ordinals': [1]}]])
            self.assertEqual(result['content'][0]['text'],
                             '视频以图片 3作为开始画面，以图片 2作为结束画面。尽量保持对应画面的构图和主体外观一致。\n参考图片 1')
            self.assertEqual([row['role'] for row in result['content'][1:]], [
                'reference_video', 'reference_image', 'reference_image', 'reference_audio', 'reference_image'])
            self.assertNotIn('ratio', result)
            tail = build(alias, ['last_frame'], [])['content']
            self.assertIn('图片 1作为结束画面', tail[0]['text'])
            self.assertEqual(tail[1]['role'], 'reference_image')
        legacy = build('mm-eva-sd-2.5', ['first_frame', 'reference_image'], [], native=False)
        self.assertEqual(legacy['omni_reference_task_type'], 'reference')
        self.assertEqual(legacy['messages'][0]['content'][1]['role'], 'reference_image')
        rules.roles['reference_image'].max_count = 2
        with self.assertRaisesRegex(ValueError, '合计最多'):
            build('mm-nova-sd-2.5', mixed, [])

    def test_seedance_frame_prompt_is_optional(self):
        cap = capability()
        cap.reference_rules.roles['last_frame'] = cap.reference_rules.roles['first_frame'].model_copy(update={'min_count': 0})
        for roles in [('first_frame',), ('first_frame', 'last_frame')]:
            media = [dict(ordinal=i, mediaRole=role, mediaType='image') for i, role in enumerate(roles)]
            urls = {i: SecretStr(f'https://example.com/frame-{i}.png') for i in range(len(media))}
            frames = [{'type': 'image_url', 'image_url': {'url': urls[i].get_secret_value()}, 'role': role}
                      for i, role in enumerate(roles)]
            for alias, native in [('mm-eva-sd-2.5', False), ('mm-eva-sd-2.5', True), ('mm-nova-sd-2.5', True)]:
                for prompt in ['', '  \n  ', '镜头缓缓拉远']:
                    with self.subTest(roles=roles, alias=alias, native=native, prompt=prompt):
                        snapshot = {'parameters': {'duration': 6}, 'compiled': {
                            'compilerVersion': 1, 'media': media,
                            'promptParagraphs': [[{'type': 'text', 'text': prompt}]] if prompt else [],
                        }}
                        result = VideoPlusRequestService.video(alias, cap, snapshot, urls, native=native)
                        content = result['content'] if native else result['messages'][0]['content']
                        expected = [{'type': 'text', 'text': prompt}] if prompt.strip() else []
                        self.assertEqual(content, expected + frames)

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
