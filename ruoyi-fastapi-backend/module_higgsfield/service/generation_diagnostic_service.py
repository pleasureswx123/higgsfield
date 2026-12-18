"""从已记录调用事实生成固定脱敏说明，不展示供应商自由文本。"""

from datetime import datetime, timezone

from module_higgsfield.service.videoplus_asset_response_service import VideoPlusAssetResponseService
from module_higgsfield.dao.generation_read_dao import GenerationReadDao
from module_higgsfield.service.submission_rejection_service import SubmissionRejectionService
from module_higgsfield.service.preparation_diagnostic_service import PreparationDiagnosticService


class GenerationDiagnosticService:
    @staticmethod
    def video_edit_failure(call, task_id):
        """仅解释同一已受理任务的完整失败回执，不能把 HTTP 200 当作生成成功。"""
        latest = SubmissionRejectionService.latest(call)
        body = latest.get('response')
        if (call.state != '2' or call.http_status != 200 or latest.get('httpStatus') != 200
                or not latest.get('finishedAt') or latest.get('transport') != 'response'
                or not isinstance(body, dict) or body.get('id') != task_id or body.get('status') != 'failed'):
            return None
        error = body.get('error')
        if not isinstance(error, dict) or error.get('code') != 'InvalidParameter.TaskTypeConstraint':
            return None
        message = error.get('message')
        if not isinstance(message, str) or 'Seedance identified your task as video editing' not in message:
            return None
        if '`ratio` must be `adaptive`' not in message and '`duration` must be -1' not in message:
            return None
        return {
            'code': 'VIDEO_EDIT_PARAMETER_CONSTRAINT', 'phase': 'poll',
            'title': '视频编辑参数不符合要求',
            'message': '模型识别到本次任务为视频编辑，输出比例和时长必须跟随原视频。\n\n'
                       '请将画面比例调整为「自适应」，生成时长调整为「自动」，或切换到「编辑视频」模式后重新生成。',
        }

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
                    failure = GenerationDiagnosticService.video_edit_failure(call, job.upstream_task_id)
                    if failure:
                        return failure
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
            rejected = job.upstream_state == '4' and call.acceptance == 'rejected'
            historical = job.orchestration_state == '3' and call.acceptance == 'unknown' and not job.upstream_task_id
            if rejected or historical:
                code = SubmissionRejectionService.from_call(call)
            if code:
                snapshot = getattr(job, 'input_snapshot', None) or {}
                title, message = SubmissionRejectionService.describe(code, call, snapshot.get('compiled'))
                return {'code': code, 'phase': phase, 'title': title, 'message': message}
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

    @staticmethod
    async def preparation_failure(db, job):
        # 历史审核拒绝写为阻塞，仅依据匹配当前修订的诊断识别，避免误判其他阻塞。
        if (job.kind != 'video' or job.orchestration_state not in {'5', '6'}
                or job.upstream_state != '0' or job.upstream_task_id or job.cancel_state != '0'):
            return None
        diagnostic = await PreparationDiagnosticService.read(db, job)
        if not diagnostic or diagnostic['code'] != 'ASSET_REGISTRATION_REJECTED':
            return None
        call = await GenerationReadDao.latest_asset_query(db, job.job_id)
        body = VideoPlusAssetResponseService.failed_query(call)
        reason = VideoPlusAssetResponseService.rejection_reason(body) if body else None
        if reason:
            diagnostic['message'] = reason + '请更换参考素材后重新生成。'
        return diagnostic

    @classmethod
    async def read(cls, db, job):
        rejection = await cls.preparation_failure(db, job)
        if rejection:
            return rejection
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
        if job.orchestration_state in {'0', '1'} or (job.orchestration_state == '6' and job.upstream_state == '0'):
            diagnostic = await PreparationDiagnosticService.read(db, job)
            if diagnostic or job.orchestration_state != '6':
                return diagnostic
            issue = await GenerationReadDao.upload_issue(db, job.job_id)
            reason = {
                'UPLOAD_REJECTED': '供应商拒绝了参考素材，请检查文件格式、大小及账号权限后再生成。',
                'UPLOAD_RESULT_UNKNOWN': '上传结果未确认，已停止自动处理。请联系管理员核查上传接口，尚未提交生成。',
                'UPLOAD_ADDRESS_UNUSABLE': '重新上传后仍未获得有效链接，已停止重试。请联系管理员检查上传服务。',
            }.get(issue)
            return {'code': issue, 'phase': 'prepare', 'message': reason} if reason else None
        if job.upstream_state not in {'4', '6'} and job.orchestration_state != '3':
            return None
        return cls.project(job, await GenerationReadDao.latest_execution_call(db, job.job_id))
