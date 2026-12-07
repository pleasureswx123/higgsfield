"""从已记录调用事实生成固定脱敏说明，不展示供应商自由文本。"""

from datetime import datetime, timezone

from module_higgsfield.dao.generation_read_dao import GenerationReadDao
from module_higgsfield.service.preparation_diagnostic_service import PreparationDiagnosticService


class GenerationDiagnosticService:
    @staticmethod
    def project(job, call):
        if (call is None or call.job_id != job.job_id
                or call.credential_version_id != job.credential_version_id or call.state not in {'2', '3'}):
            return None
        data = call.response_metadata if isinstance(call.response_metadata, dict) else {}
        phase = 'poll' if call.operation == 'video_poll' else 'submit'
        code, message = None, None
        if phase == 'poll':
            request = call.request_metadata if isinstance(call.request_metadata, dict) else {}
            if not job.upstream_task_id or request.get('upstreamTaskId') != job.upstream_task_id:
                return None
            if job.upstream_state == '4' and data.get('upstreamState') == 'failed':
                if data.get('failureReason') == 'expired':
                    code, message = 'UPSTREAM_TASK_EXPIRED', '供应商查询结果表明原生成任务已过期。'
                elif data.get('failureReason') == 'failed':
                    code, message = 'UPSTREAM_TASK_FAILED', '供应商查询结果表明生成执行失败，未提供可发布的更具体原因。'
            elif job.upstream_state == '6':
                issues = data.get('issues') if isinstance(data.get('issues'), list) else []
                known = {
                    'TASK_ID_MISMATCH': '查询响应的任务编号与原任务不一致，结果不能采信。',
                    'QUERY_RESPONSE_INVALID': '查询响应不符合预期协议，暂不能确认上游结果。',
                    'UPSTREAM_STATUS_UNKNOWN': '查询返回了未识别的任务状态，需要管理员核查。',
                    'QUERY_TRANSPORT_UNKNOWN': '查询未取得确定响应，暂不能确认上游结果。',
                }
                for item, text in known.items():
                    if item in issues:
                        code, message = item, text
                        break
        elif call.operation in {'image', 'video_submit'}:
            if job.upstream_state == '4' and call.acceptance == 'rejected':
                code, message = 'SUBMISSION_REJECTED', '供应商提交结果明确拒绝本次请求。'
                if call.business_code == 'INPUT_REAL_PERSON_REJECTED':
                    code, message = 'INPUT_REAL_PERSON_REJECTED', '供应商认为输入图片可能包含真人，已拒绝本次生成。请核对该模型的人物素材要求，或改用符合要求的素材后再提交。'
                elif call.business_code == 'INPUT_IMAGE_ASPECT_RATIO':
                    code, message = call.business_code, '供应商拒绝了本次提交的图片比例。新提交的普通参考图、首帧和尾帧会自动补边。'
                elif call.http_status in {401, 403}:
                    code, message = 'SUBMISSION_AUTH_REJECTED', '供应商在提交阶段拒绝了身份或访问授权，请管理员核查接入配置。'
                elif call.http_status == 429:
                    code, message = 'SUBMISSION_RATE_REJECTED', '供应商在提交阶段明确拒绝请求，并返回请求频率或额度限制状态。'
            elif job.orchestration_state == '3' and call.acceptance == 'unknown':
                transport = data.get('transport')
                if transport == 'response' and call.http_status == 504:
                    code = 'SUBMISSION_GATEWAY_TIMEOUT'
                    message = '供应商网关返回超时（HTTP 504），生成结果尚未确认。请联系管理员向供应商核对本次记录，避免重复提交产生费用。'
                elif transport == 'timeout':
                    code, message = 'SUBMISSION_TIMEOUT', '提交等待响应超时，不能据此判断供应商未受理。'
                elif transport == 'network_error':
                    code, message = 'SUBMISSION_NETWORK_UNKNOWN', '提交通信发生错误，不能据此判断供应商未受理。'
                    exchanges = (call.request_metadata or {}).get('exchanges', {})
                    if any((item.get('diagnostic') or {}).get('exceptionType') == 'RemoteProtocolError'
                           for item in exchanges.values()):
                        code, message = 'SUBMISSION_CONNECTION_INTERRUPTED', '与供应商通信时连接中断，未取得完整响应，无法确认生成结果。为避免重复计费，系统不会自动重发。'
        return {'code': code, 'phase': phase, 'message': message} if code else None

    @classmethod
    async def read(cls, db, job):
        if job.orchestration_state == '6' and (job.input_snapshot or {}).get('videoStage') == 'final':
            expires = job.input_snapshot.get('sampleExpiresAt')
            if expires and datetime.fromisoformat(expires) <= datetime.now(timezone.utc):
                return {'code': 'SAMPLE_EXPIRED', 'phase': 'submit', 'message': '样片引用已过期，请重新生成样片后出片。'}
        if job.orchestration_state == '3':
            actual = cls.project(job, await GenerationReadDao.latest_execution_call(db, job.job_id))
            if actual:
                return actual
        if job.kind == 'image' and job.orchestration_state == '3' and job.next_action_time is None:
            return {'code': 'IMAGE_MANUAL_REVIEW_REQUIRED', 'phase': 'submit',
                    'message': '本次未取得可恢复的完整图片结果，自动恢复已停止。可展开执行过程查看实际请求与响应；系统不会自动重新生成。'}
        if job.orchestration_state in {'3', '4'} and job.next_action_time is None:
            return {'code': 'MEDIA_MANUAL_REVIEW_REQUIRED', 'phase': 'poll' if job.upstream_task_id else 'submit',
                    'message': '自动核查已暂停，生成结果尚未确认，供应商名额暂保留。请管理员核查后继续查询或结束追踪并释放名额；不会自动重新生成。'}
        if job.orchestration_state in {'0', '1'}:
            return await PreparationDiagnosticService.read(db, job)
        if job.upstream_state not in {'4', '6'} and job.orchestration_state != '3':
            return None
        return cls.project(job, await GenerationReadDao.latest_execution_call(db, job.job_id))
