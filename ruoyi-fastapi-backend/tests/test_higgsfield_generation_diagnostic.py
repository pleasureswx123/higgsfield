"""诊断只依据同任务的固定调用事实，未知与失败不得混淆。"""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from module_higgsfield.service.generation_diagnostic_service import GenerationDiagnosticService as Service
from module_higgsfield.service.task_event_service import TaskEventService


class GenerationDiagnosticTests(unittest.IsolatedAsyncioTestCase):
    def job(self, **changes):
        return SimpleNamespace(**(dict(job_id=1, credential_version_id=7, upstream_state='4', kind='video', next_action_time=None,
                                      orchestration_state='5', upstream_task_id='original') | changes))

    def call(self, **changes):
        return SimpleNamespace(**(dict(job_id=1, credential_version_id=7, state='2', operation='video_submit',
                                      acceptance='rejected', http_status=403, business_code=None, request_metadata={},
                                      response_metadata={'message': 'secret-key', 'url': 'private-url'}) | changes))

    async def test_asset_failure_old_and_new_states(self):
        response = {'Id': 'asset-1', 'Status': 'Failed', 'AssetType': 'Video',
                    'Error': {'Message': {'Code': 'InputVideoSensitiveContentDetected.PolicyViolation',
                                          'Message': 'private detail'}}}
        exchange = {'request': {'body': {'Id': 'asset-1'}}, 'response': response, 'httpStatus': 200, 'finishedAt': 'end'}
        call = self.call(operation='asset_get', http_status=200, response_metadata={'assetStatus': 'Failed'},
                         request_metadata={'exchanges': {'a': exchange}})
        for state in ('5', '6'):
            job = self.job(orchestration_state=state, upstream_state='0', upstream_task_id=None,
                           cancel_state='0', revision=4, input_snapshot={})
            audit = SimpleNamespace(before_after={'code': 'ASSET_REGISTRATION_REJECTED', 'revision': '4'})
            db = AsyncMock()
            db.scalar.side_effect = [audit, call]
            job.project_id = 11
            result = await Service.read(db, job)
            self.assertIn('输入视频可能涉及版权限制', result['message'])
            self.assertNotIn('private detail', str(result))

    def test_rejection_and_unknown_are_distinct_and_no_raw_text_is_exposed(self):
        result = Service.project(self.job(), self.call())
        self.assertEqual(result['code'], 'SUBMISSION_AUTH_REJECTED')
        self.assertNotIn('secret', str(result))
        self.assertNotIn('private-url', str(result))
        job = self.job(upstream_state='6', orchestration_state='3')
        call = self.call(acceptance='unknown', http_status=403, response_metadata={})
        self.assertIsNone(Service.project(job, call))
        call.response_metadata = {'transport': 'timeout'}
        self.assertEqual(Service.project(job, call)['code'], 'SUBMISSION_TIMEOUT')

    def test_real_person_rejection_has_actionable_safe_message(self):
        result = Service.project(self.job(), self.call(http_status=400, business_code='INPUT_REAL_PERSON_REJECTED'))
        self.assertEqual(result['code'], 'INPUT_REAL_PERSON_REJECTED')
        self.assertIn('可能包含真人', result['message'])
        self.assertNotIn('secret-key', result['message'])

    def test_edit_failure_needs_matching_final_poll_and_verified_constraints(self):
        error = {'code': 'InvalidParameter.TaskTypeConstraint', 'message':
                 'Seedance identified your task as video editing based on your prompt. '
                 'Issues: [0] `ratio` must be `adaptive`. [1] `duration` must be -1. private'}
        body = {'id': 'original', 'status': 'failed', 'error': error}
        exchange = {'httpStatus': 200, 'transport': 'response', 'finishedAt': 'end', 'response': body}
        call = self.call(operation='video_poll', acceptance='not_applicable', http_status=200,
                         request_metadata={'upstreamTaskId': 'original', 'exchanges': {'one': exchange}},
                         response_metadata={'upstreamState': 'failed', 'failureReason': 'failed'})
        result = Service.project(self.job(), call)
        self.assertEqual(result['code'], 'VIDEO_EDIT_PARAMETER_CONSTRAINT')
        self.assertEqual(result['title'], '视频编辑参数不符合要求')
        self.assertEqual(result['message'], '模型识别到本次任务为视频编辑，输出比例和时长必须跟随原视频。\n\n请将画面比例调整为「自适应」，生成时长调整为「自动」，或切换到「编辑视频」模式后重新生成。')
        self.assertNotIn('private', str(result))
        for change in ({'id': 'another'}, {'status': 'running'}, {'error': error | {'code': 'other'}},
                       {'error': error | {'message': 'other'}}):
            exchange['response'] = body | change
            self.assertEqual(Service.project(self.job(), call)['code'], 'UPSTREAM_TASK_FAILED')
        exchange['response'] = body
        exchange['transport'] = 'timeout'
        self.assertEqual(Service.project(self.job(), call)['code'], 'UPSTREAM_TASK_FAILED')

    def test_poll_reason_requires_original_binding_and_matching_current_state(self):
        call = self.call(operation='video_poll', acceptance='not_applicable',
                         request_metadata={'upstreamTaskId': 'original'},
                         response_metadata={'upstreamState': 'failed', 'failureReason': 'expired'})
        self.assertEqual(Service.project(self.job(), call)['code'], 'UPSTREAM_TASK_EXPIRED')
        self.assertIsNone(Service.project(self.job(upstream_state='3'), call))
        call.request_metadata = {'upstreamTaskId': 'other'}
        self.assertIsNone(Service.project(self.job(), call))

    def test_wrong_identity_credential_or_inflight_record_cannot_supply_reason(self):
        for changes in ({'job_id': 2}, {'credential_version_id': 8}, {'state': '1'}):
            with self.subTest(changes=changes):
                self.assertIsNone(Service.project(self.job(), self.call(**changes)))

    async def test_healthy_task_does_not_read_stale_failure_call(self):
        with patch('module_higgsfield.service.generation_diagnostic_service.GenerationReadDao.latest_execution_call', AsyncMock()) as read:
            self.assertIsNone(await Service.read(None, self.job(upstream_state='3')))
            read.assert_not_awaited()

    async def test_unknown_image_without_schedule_requires_manual_review(self):
        with patch('module_higgsfield.service.generation_diagnostic_service.GenerationReadDao.latest_execution_call', AsyncMock(return_value=None)):
            result = await Service.read(None, self.job(kind='image', orchestration_state='3', upstream_state='6'))
        self.assertEqual(result['code'], 'IMAGE_MANUAL_REVIEW_REQUIRED')
        self.assertIn('自动恢复已停止', result['message'])

    async def test_image_gateway_timeout_takes_priority_over_generic_recovery_message(self):
        call = self.call(operation='image', state='3', acceptance='unknown', http_status=504,
                         response_metadata={'transport': 'response'})
        with patch('module_higgsfield.service.generation_diagnostic_service.GenerationReadDao.latest_execution_call', AsyncMock(return_value=call)):
            result = await Service.read(None, self.job(kind='image', orchestration_state='3', upstream_state='6'))
        self.assertEqual(result['code'], 'SUBMISSION_GATEWAY_TIMEOUT')
        self.assertIn('HTTP 504', result['message'])

    async def test_actual_connection_error_takes_priority_over_generic_recovery_message(self):
        call = self.call(operation='image', state='3', acceptance='unknown', http_status=None,
                         response_metadata={'transport': 'network_error'},
                         request_metadata={'exchanges': {'a': {'diagnostic': {'exceptionType': 'RemoteProtocolError'}}}})
        with patch('module_higgsfield.service.generation_diagnostic_service.GenerationReadDao.latest_execution_call', AsyncMock(return_value=call)):
            result = await Service.read(None, self.job(kind='image', orchestration_state='3', upstream_state='6'))
        self.assertEqual(result['code'], 'SUBMISSION_CONNECTION_INTERRUPTED')
        self.assertNotIn('管理员', result['message'])

    async def test_changed_poll_diagnostic_refreshes_stream_without_new_job_event(self):
        snapshot = dict(eventCursor='1:7', allowedActions=[], elementDestination=None,
                        outputs=[], outputsVisibility='visible', billingVisibility='hidden', diagnostic=None)
        with patch('module_higgsfield.service.task_event_service.GenerationReadService.snapshot', AsyncMock(return_value=snapshot)) as read, patch(
            'module_higgsfield.service.task_event_service.TaskEventDao.after', AsyncMock(return_value=[])
        ):
            _, seq, visibility = await TaskEventService.batch(None, None, 1, None)
            read.assert_awaited_once_with(None, None, 1, include_media_urls=True)
            snapshot['diagnostic'] = dict(code='QUERY_RESPONSE_INVALID', phase='poll', message='查询响应异常')
            frames, new_seq, new_visibility = await TaskEventService.batch(None, None, 1, seq, visibility)
            self.assertEqual(seq, new_seq)
            self.assertIn('stream.reset', frames[0])
            self.assertIn('QUERY_RESPONSE_INVALID', frames[0])
            self.assertNotEqual(visibility, new_visibility)

    def test_poll_issues_use_fixed_whitelist(self):
        call = self.call(operation='video_poll', request_metadata={'upstreamTaskId': 'original'},
                         response_metadata={'issues': ['secret-key', 'TASK_ID_MISMATCH']})
        result = Service.project(self.job(upstream_state='6'), call)
        self.assertEqual(result['code'], 'TASK_ID_MISMATCH')
        self.assertNotIn('secret', str(result))
