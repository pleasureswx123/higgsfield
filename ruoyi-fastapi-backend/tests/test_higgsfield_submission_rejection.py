"""验证明确拒绝与受理未知的边界，不调用供应商。"""
import unittest
from types import SimpleNamespace

from module_higgsfield.service.generation_read_service import GenerationReadService
from module_higgsfield.service.submission_rejection_service import SubmissionRejectionService
from module_higgsfield.service.videoplus_response_service import VideoPlusResponseService


class SubmissionRejectionTests(unittest.TestCase):
    def setUp(self):
        self.body = {'error': {'code': '400', 'message': (
            'litellm.BadRequestError: A text prompt is required. Please provide text content.. Received Model Group=private'
        )}}
        self.exchange = {'startedAt': '01', 'finishedAt': '02', 'transport': 'response',
                         'httpStatus': 400, 'response': self.body}
        self.job = SimpleNamespace(job_id=17, credential_version_id=1, orchestration_state='3',
                                   upstream_state='6', upstream_task_id=None)
        self.call = SimpleNamespace(job_id=17, credential_version_id=1, state='3', acceptance='unknown',
                                    operation='video_submit', http_status=400, response_metadata={},
                                    request_metadata={'exchanges': {'a': self.exchange}})

    def context(self):
        return GenerationReadService.request_context(self.job, self.call)

    def test_prompt_rejection_is_consistent_and_redacted(self):
        result = VideoPlusResponseService.submission(400, self.body)
        self.assertEqual((result.acceptance, result.business_code), ('rejected', 'INPUT_TEXT_PROMPT_REQUIRED'))
        issue = self.context()['submissionIssue']
        self.assertIn('补充提示词', issue['message'])
        self.assertNotIn('private', str(issue))
        self.assertEqual(self.call.acceptance, 'unknown')
        self.call.state, self.call.acceptance, self.call.business_code = '2', 'rejected', result.business_code
        self.job.orchestration_state, self.job.upstream_state = '5', '4'
        self.call.request_metadata = {}
        self.assertEqual(self.context()['submissionIssue'], issue)

    def test_uncertain_response_never_becomes_rejection(self):
        for key in ('id', 'task', 'task_id', 'taskId', 'data', 'choices', 'status', 'output', 'result'):
            body = self.body | {key: 'conflicting'}
            self.assertEqual(VideoPlusResponseService.submission(400, body).acceptance, 'unknown')
            self.assertIsNone(SubmissionRejectionService.classify(400, body, image=True))
        for status in (200, 403, 429, 500, 504):
            self.assertEqual(VideoPlusResponseService.submission(status, self.body).acceptance, 'unknown')
        for change in ({'finishedAt': None}, {'transport': 'timeout'}, {'transport': 'network_error'},
                       {'httpStatus': 504}, {'response': {'error': {'code': '400', 'message': 'Bad gateway'}}}):
            self.call.request_metadata['exchanges']['b'] = self.exchange | change | {'startedAt': '03'}
            self.assertNotIn('submissionIssue', self.context())

    def test_history_requires_matching_unbound_submission(self):
        for obj, key in ((self.job, 'upstream_task_id'), (self.call, 'response_id'),
                         (self.call, 'credential_version_id'), (self.call, 'job_id')):
            original = getattr(obj, key, None)
            setattr(obj, key, 'other')
            self.assertNotIn('submissionIssue', self.context())
            setattr(obj, key, original)

    def test_conflicting_transport_or_exchange_order_requires_review(self):
        self.call.response_metadata = {'transport': 'timeout'}
        self.assertNotIn('submissionIssue', self.context())
        self.call.response_metadata = {}
        for started in (None, '01'):
            self.call.request_metadata['exchanges']['b'] = {'startedAt': started}
            self.assertNotIn('submissionIssue', self.context())

    def test_image_safety_rejection_new_and_historical(self):
        self.call.operation = 'image'
        body = {'created': 0, 'trace_id': 'private', 'base_resp': {
            'status_code': 400, 'status_msg': 'Your request was rejected by the content safety system. '
            'The generated image may not comply with the content policy — please modify your prompt '
            'and try again. (request id: private)'}}
        self.exchange['response'] = body
        classify = SubmissionRejectionService.classify
        code = classify(400, body, image=True)
        self.assertEqual(code, 'IMAGE_CONTENT_SAFETY_REJECTED')
        issue = self.context()['submissionIssue']
        self.assertEqual(issue['title'], '生成失败 · 内容安全审核未通过')
        self.assertNotIn('private', str(issue))
        self.assertIsNone(classify(400, body))
        for status in (200, 504):
            self.assertIsNone(classify(status, body, image=True))
        for change in ({'id': 'task'}, {'data': []}, {'created': 123}, {'task_id': 'task'},
                       {'base_resp': {'status_code': 400, 'status_msg': 'Unknown error'}}):
            self.assertIsNone(classify(400, body | change, image=True))
        self.exchange['finishedAt'] = None
        self.assertNotIn('submissionIssue', self.context())
        self.exchange['finishedAt'] = '02'
        self.call.response_id = 'existing'
        self.assertNotIn('submissionIssue', self.context())
        self.call.response_id = None
        self.call.state, self.call.acceptance, self.call.business_code = '2', 'rejected', code
        self.job.orchestration_state, self.job.upstream_state = '5', '4'
        self.call.request_metadata = {}
        self.assertEqual(self.context()['submissionIssue'], issue)

    def test_image_errors_require_evidence(self):
        for error in (None, '', ' ', {}, []):
            self.assertIsNone(SubmissionRejectionService.classify(400, {'error': error}, image=True))
        for status, code in [(401, 'SUBMISSION_AUTH_REJECTED'), (429, 'SUBMISSION_RATE_REJECTED'),
                             (422, 'SUBMISSION_REJECTED')]:
            self.assertEqual(SubmissionRejectionService.classify(status, {'error': 'private'}, image=True), code)

    def test_privacy_matches_original_mixed_media_and_rejects_bad_indices(self):
        self.call.request_metadata['nativeVideo'] = True
        content = [{'type': name} for name in ('text', 'image_url', 'video_url', 'image_url')]
        self.exchange['request'] = {'body': {'content': content}}
        for kind, indices, title in [('image', "'content[1]' 'content[3]'", '第 1 张参考图、第 2 张参考图'),
                                     ('video', "'content[2]'", '第 1 段参考视频'),
                                     ('image', "'content[2]'", None), ('image', "'content[8]'", None)]:
            self.exchange['response'] = {'id': '', 'base_resp': {'status_code': 1033}, 'error': {
                'code': f'Input{kind.title()}SensitiveContentDetected.PrivacyInformation',
                'message': f'The request failed because the input {kind} {indices} may contain real person. Request id: private'}}
            issue = self.context()['submissionIssue']
            self.assertNotIn('private', str(issue))
            if title:
                self.assertEqual(issue['title'], title + '未通过隐私审核')
                self.assertIn('可能包含真人', issue['message'])
                self.assertIn('替换', issue['message'])
            else:
                self.assertIn('无法确认具体素材编号', issue['message'])

    def test_new_rejection_can_identify_frame_without_text(self):
        self.job.orchestration_state, self.job.upstream_state = '5', '4'
        self.call.state, self.call.acceptance, self.call.business_code = '2', 'rejected', 'INPUT_REAL_PERSON_REJECTED'
        content = [{'type': 'image_url', 'role': 'first_frame'}, {'type': 'image_url', 'role': 'last_frame'}]
        self.exchange['request'] = {'body': {'messages': [{'content': content}]}}
        self.exchange['response'] = {'error': {'code': '400', 'message':
            "litellm.BadRequestError: The request failed because the input image 'content[1]' may contain real person."}}
        self.assertEqual(self.context()['submissionIssue']['title'], '尾帧图片未通过隐私审核')

    def test_video_portrait_guidance(self):
        self.call.request_metadata['nativeVideo'] = True
        self.exchange['request'] = {'body': {'model': 'mm-eva-sd-2.5', 'content': [{'type': 'video_url'}]}}
        self.exchange['response'] = {'id': '', 'base_resp': {'status_code': 1033}, 'error': {
            'code': 'InputVideoSensitiveContentDetected.PrivacyInformation',
            'message': "The request failed because the input video 'content[0]' may contain real person."}}
        video = {'ordinal': 0, 'mediaType': 'video', 'mediaRole': 'reference_video'}
        self.job.input_snapshot = {'compiled': {'media': [video], 'sources': [{'compiledOrdinal': 0}]}}
        message = self.context()['submissionIssue']['message']
        self.assertIn('第 1 段参考视频', message)
        self.assertIn('标记为虚拟人物', message)
        self.assertIn('真人授权', message)
        video['virtualPortrait'] = True
        self.assertIn('已标记', self.context()['submissionIssue']['message'])

    def test_portrait_guidance_matches_fixed_source_and_supported_model(self):
        self.call.request_metadata['nativeVideo'] = True
        body = {'model': 'mm-eva-sd-2.5', 'content': [{'type': 'text'}, {'type': 'image_url'}, {'type': 'image_url'}]}
        self.exchange['request'] = {'body': body}
        self.exchange['response'] = {'id': '', 'base_resp': {'status_code': 1033}, 'error': {
            'code': 'InputImageSensitiveContentDetected.PrivacyInformation',
            'message': "The request failed because the input image 'content[1]' 'content[2]' may contain real person."}}
        media = [{'ordinal': i, 'mediaType': 'image', 'mediaRole': 'reference_image'} for i in range(2)]
        self.job.input_snapshot = {'compiled': {'media': media, 'sources': [
            {'compiledOrdinal': 0, 'elementRevisionId': '20'}, {'compiledOrdinal': 1, 'elementRevisionId': None}]}}
        message = self.context()['submissionIssue']['message']
        self.assertIn('第 1 张参考图中的人物确为虚构角色，请在「项目元素库」', message)
        self.assertIn('重新引用新版元素', message)
        self.assertIn('第 2 张参考图中的人物确为虚构角色，请在「全部素材」', message)
        self.assertIn('真实人物照片请直接更换', message)
        self.assertIn('素材 ID', message)
        body['model'] = 'mm-nova-sd-2.5'
        media[0]['mediaRole'] = 'reference_person'
        media[1]['virtualPortrait'] = True
        message = self.context()['submissionIssue']['message']
        self.assertIn('无需重复标记', message)
        self.assertNotIn('项目元素库', message)
        self.assertNotIn('全部素材', message)
        body['model'] = 'mm-h3'
        self.assertNotIn('虚拟人物', self.context()['submissionIssue']['message'])
