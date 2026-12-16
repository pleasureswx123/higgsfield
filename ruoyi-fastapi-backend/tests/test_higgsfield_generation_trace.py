"""执行过程只展示已有证据，并保持请求响应脱敏。"""
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from module_higgsfield.dao.generation_trace_dao import GenerationTraceDao
from module_higgsfield.service.generation_trace_service import GenerationTraceService
from module_higgsfield.service.videoplus_response_service import VideoPlusResponseService


class ReferenceRejectionTests(unittest.IsolatedAsyncioTestCase):
    async def test_only_current_failed_video_before_submit(self):
        job = SimpleNamespace(kind='video', orchestration_state='6', upstream_state='0', upstream_task_id=None)
        response = {'Id': 'asset-1', 'Status': 'Failed', 'AssetType': 'Video',
                    'Error': {'Message': {'Code': 'InputVideoSensitiveContentDetected.PolicyViolation',
                                          'Message': 'private detail'}}}
        row = {'request': {'body': {'Id': 'asset-1'}}, 'response': response, 'httpStatus': 200, 'finishedAt': 'end'}
        call = SimpleNamespace(operation='asset_get', http_status=200, response_metadata={'assetStatus': 'Failed'},
                               request_metadata={'assetVersionId': '144', 'exchanges': {'a': row}})
        refs = [{'assetVersionId': version, 'mediaType': 'video'} for version in ('194', '144')]
        with patch.object(GenerationTraceDao, 'reference_name', return_value='test.mp4') as name:
            await GenerationTraceService.mark_rejection(None, job, [call, SimpleNamespace(operation='video_submit')], refs)
            job.upstream_state = '6'
            await GenerationTraceService.mark_rejection(None, job, [call], refs)
            job.upstream_state = '0'
            response['Id'] = 'asset-other'
            await GenerationTraceService.mark_rejection(None, job, [call], refs)
            name.assert_not_awaited()
            response['Id'] = 'asset-1'
            await GenerationTraceService.mark_rejection(None, job, [call], refs)
            name.assert_awaited_once_with(None, 144)
        self.assertNotIn('rejection', refs[0])
        self.assertEqual(refs[1]['rejection'], {'name': 'test.mp4', 'copyright': True, 'reason': '输入视频可能涉及版权限制。'})


class GenerationTraceTests(unittest.TestCase):
    def test_registration_group_precision_and_upload_curl(self):
        request = dict(method='POST', url='https://example.com/v1/register/assets',
                       headers={'Authorization': 'secret', 'Content-Type': 'application/json'},
                       body={'GroupId': 2128716887477284866, 'URL': '[媒体或外部地址已脱敏]',
                             'ProjectName': 'eva', 'AssetType': 'Video'})
        call = SimpleNamespace(call_id=3, operation='register', response_metadata={}, http_status=502, acceptance='unknown',
                               started_time='start', finished_time='end',
                               request_metadata={'exchanges': {'a': {'request': request, 'id': 'a'}}})
        row = GenerationTraceService.call(call)['exchanges'][0]
        self.assertEqual(row['request']['GroupId'], '2128716887477284866')
        self.assertIn('"GroupId": 2128716887477284866', row['curl'])
        self.assertNotIn('secret', str(row))
        link = 'https://media.example/video?signature=example'
        urls = {'a': {0: link}}
        resolved = GenerationTraceService.call(call, replay_urls=urls)['exchanges'][0]
        self.assertEqual(resolved['request']['URL'], link)
        self.assertNotIn('secret', str(resolved))
        self.assertNotIn(link, str(call.request_metadata))
        self.assertNotIn(link, str(GenerationTraceService.call(call, include_body=False, replay_urls=urls)))
        hidden = '[媒体或外部地址已脱敏]'
        response = {'data': {'url': hidden}, 'other': hidden}
        GenerationTraceService.restore_response('upload', {}, response, link, {})
        self.assertEqual(response, {'data': {'url': link}, 'other': hidden})
        video = {'content': {'video_url': hidden}}
        GenerationTraceService.restore_response('video_poll', {}, video, None, {0: link})
        self.assertEqual(video['content']['video_url'], link)
        request['headers']['Content-Type'] = 'multipart/form-data'
        call.operation = 'upload'
        call.request_metadata.update(mimeType='video/mp4', fileId='19')
        self.assertIn('file=@/path/to/file;type=video/mp4;filename=reference-19',
                      GenerationTraceService.call(call)['exchanges'][0]['curl'])

    def test_native_privacy_rejection_for_new_and_historical_submissions(self):
        for media in ('Image', 'Video'):
            body = {'id': '', 'base_resp': {'status_code': 1033},
                    'error': {'code': f'Input{media}SensitiveContentDetected.PrivacyInformation'}}
            exchange = {'transport': 'response', 'finishedAt': 'end', 'httpStatus': 400, 'response': body}
            call = SimpleNamespace(operation='video_submit', http_status=400, acceptance='unknown',
                                   request_metadata={'nativeVideo': True, 'exchanges': {'one': exchange}})
            fact = VideoPlusResponseService.submission(400, body, native=True)
            self.assertEqual(fact.acceptance, 'rejected')
            self.assertEqual(fact.business_code, f'INPUT_{media.upper()}_PRIVACY_REJECTED')
            self.assertEqual(GenerationTraceService.request_state(call), fact.business_code.lower())
            self.assertEqual(call.acceptance, 'unknown')
            for change in ({'id': 'accepted'}, {'task': {}}, {'base_resp': {}}, {'error': {'code': 'other'}}):
                exchange['response'] = body | change
                self.assertEqual(GenerationTraceService.request_state(call), 'response_received')
                self.assertEqual(VideoPlusResponseService.submission(400, body | change, native=True).acceptance, 'unknown')

    def test_headers_then_timeout_is_transport_error(self):
        for transport in ('timeout', 'network_error'):
            call = SimpleNamespace(request_metadata={'exchanges': {'a': {
                'httpStatus': 200, 'transport': transport, 'finishedAt': 'end',
                'requestSentAt': 'sent', 'responseHeadersAt': 'headers',
            }}})
            self.assertEqual(GenerationTraceService.request_state(call), 'transport_error')

    def test_latest_exchange_controls_request_state(self):
        exchanges = {'b': {'startedAt': '2026-11-05T02:00:00+00:00', 'requestSentAt': 'sent'},
                     'a': {'startedAt': '2026-11-05T01:00:00+00:00',
                           'transport': 'response', 'httpStatus': 200, 'finishedAt': 'end'}}
        call = SimpleNamespace(request_metadata={'exchanges': exchanges})
        self.assertEqual(GenerationTraceService.request_state(call), 'awaiting_response')
        exchanges['b'].update(transport='response', httpStatus=400, finishedAt='end')
        self.assertEqual(GenerationTraceService.request_state(call), 'response_received')
        exchanges['b']['httpStatus'] = 504
        self.assertEqual(GenerationTraceService.request_state(call), 'gateway_timeout')

    def test_milestone_and_old_event(self):
        event = SimpleNamespace(sequence=2, occurred_time='time', event_type='task.state',
                                payload={'stage': 'worker_claimed', 'orchestrationState': 'accepted'})
        self.assertEqual(GenerationTraceService.event(event)['label'], '后台已领取任务')
        event.payload = {'stage': 'unknown_capacity_released', 'orchestrationState': 'submission_unknown'}
        self.assertEqual(GenerationTraceService.event(event)['label'], '已释放平台并发名额')
        event.payload = {'orchestrationState': 'accepted'}
        self.assertEqual(GenerationTraceService.event(event)['label'], '任务已保存，等待后台领取')
        event.event_type = 'output.state'
        event.payload = {'archiveState': 'not_started'}
        self.assertEqual(GenerationTraceService.event(event)['label'], '生成结果已发现，等待保存')

    def test_no_response_is_not_success_and_media_secrets_are_redacted(self):
        call = SimpleNamespace(call_id=1, operation='image', http_status=None, acceptance='unknown',
            started_time='start', finished_time=None, request_metadata={'exchanges': {'a': {
                'startedAt': 'start', 'request': {'headers': {'Authorization': 'secret'},
                    'body': {'api_key': 'secret', 'image': 'data:image/png;base64,abc'}}}}})
        result = GenerationTraceService.call(call)
        self.assertIsNone(result['httpStatus'])
        self.assertIsNone(result['exchanges'][0]['response'])
        self.assertNotIn('secret', str(result))
        self.assertNotIn('base64,abc', str(result))
        call.request_metadata['exchanges']['a'].update(httpStatus=400, response={'error': {'message': 'bad size'}}, finishedAt='end')
        result = GenerationTraceService.call(call)
        self.assertEqual(result['exchanges'][0]['httpStatus'], 400)
        self.assertEqual(result['exchanges'][0]['response']['error']['message'], 'bad size')

    def test_exchange_display_is_chronological_after_jsonb_reordering(self):
        call = SimpleNamespace(call_id=1, operation='image', http_status=200, acceptance='accepted',
            started_time='start', finished_time='end', request_metadata={'exchanges': {
                'a': {'startedAt': '2026-11-05T02:00:00+00:00'},
                'z': {'startedAt': '2026-11-05T01:00:00+00:00'},
            }})
        result = GenerationTraceService.call(call)
        self.assertEqual([row['startedAt'] for row in result['exchanges']],
                         ['2026-11-05T01:00:00+00:00', '2026-11-05T02:00:00+00:00'])

    def test_inline_bytes_wait_and_missing_historical_evidence(self):
        row = {'requestSentAt': '2026-12-03T00:00:00+00:00', 'responseHeadersAt': '2026-12-03T00:00:01+00:00',
               'inlineMediaBytes': {'0': 400}, 'timingsMs': {'http11.send_request_body': 5}}
        call = SimpleNamespace(operation='image', request_metadata={'exchanges': {'a': row}})
        result = GenerationTraceService.transfer_summary([{'mediaType': 'image'}, {'ordinal': 1}], set(), [call])
        self.assertEqual(result['references'][0]['transfers'], [{'mode': 'inline', 'bytes': 400, 'durationMs': 5}])
        self.assertEqual(result['references'][1]['transfers'], [])
        self.assertEqual(result['supplierWaits'][0]['headersMs'], 1000)
        self.assertIsNone(result['supplierWaits'][0]['bodyMs'])
        del row['requestSentAt']
        result = GenerationTraceService.transfer_summary([{'ordinal': 0}], set(), [call])
        self.assertIsNone(result['references'][0]['transfers'][0]['bytes'])

    def test_video_ack_and_terminal_poll_are_separate(self):
        def call(operation, meta, response=None):
            return SimpleNamespace(operation=operation, request_metadata={'exchanges': {'a': meta}}, response_metadata=response)
        submit = call('video_submit', {'requestSentAt': '2026-12-03T00:00:00Z', 'responseBodyAt': '2026-12-03T00:00:01Z'})
        poll = call('video_poll', {'responseBodyAt': '2026-12-03T00:01:00Z', 'transport': 'response'}, {'upstreamState': 'succeeded'})
        wait = GenerationTraceService.transfer_summary([], set(), [submit, poll])['supplierWaits'][0]
        self.assertEqual((wait['bodyMs'], wait['videoResultMs']), (1000, 60000))
