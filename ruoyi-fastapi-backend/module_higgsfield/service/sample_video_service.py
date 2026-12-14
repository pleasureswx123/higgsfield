"""样片引用只取自本线路已验证成功的查询回执。"""

from datetime import datetime, timedelta, timezone

from pydantic import TypeAdapter, ValidationError

from module_higgsfield.dao.job_lease_dao import JobLeaseDao
from module_higgsfield.dao.provider_call_dao import ProviderCallDao
from module_higgsfield.entity.vo.provider_submission_vo import SafeIdentifier
from module_higgsfield.service.project_workspace_service import WorkspaceService
from module_higgsfield.service.videoplus_response_service import HTTP_SUCCESS_START, HTTP_SUCCESS_END, VIDEO_SUCCESS_STATES


class SampleVideoService:
    @staticmethod
    async def estimate_inputs(db, job):
        """自动画幅及时长优先取样片成功回执，输入视频沿用提交时固定的素材版本。"""
        snapshot = job.input_snapshot or {}
        params = snapshot.get('parameters') or {}
        actual = await ProviderCallDao.sample_parameters(db, job.job_id) or {}
        media = (snapshot.get('compiled') or {}).get('media')
        if not isinstance(media, list):
            return None
        return {
            'ratio': actual.get('ratio') or params.get('ratio'),
            'duration': actual.get('duration') or params.get('duration'),
            'references': [
                {'role': item.get('mediaRole'), 'seconds': item.get('seconds')}
                for item in media
            ],
        }

    @staticmethod
    def reference(body, fallback_time, *, expected_task_id=None):
        if not isinstance(body, dict):
            return None
        if expected_task_id and body.get('id') != expected_task_id:
            return None
        if 'status' in body and body['status'] not in VIDEO_SUCCESS_STATES:
            return None
        if 'draft' in body and body['draft'] is not True:
            return None
        values = [body[key] for key in ('draft_task_id', 'cgtid') if body.get(key)]
        # Eva 和 Nova 的原生样片查询可能只回传 id，必须与当前任务及成功样片回执一致。
        if (not values and expected_task_id
                and body.get('draft') is True and body.get('status') in VIDEO_SUCCESS_STATES
                and body.get('resolution') == '480p' and str(body.get('model')).startswith(('eva-video-2.5-', 'nova-video-2.5-'))):
            values = [expected_task_id]
        if not values or any(value != values[0] for value in values):
            return None
        try:
            identity = TypeAdapter(SafeIdentifier).validate_python(values[0])
            created = body.get('created_at')
            start = datetime.fromtimestamp(created, timezone.utc) if type(created) is int else fallback_time
            return {'id': identity, 'expiresAt': (start + timedelta(days=14)).isoformat()}
        except (ValidationError, ValueError, OverflowError, OSError):
            return None

    @staticmethod
    async def saved_reference(db, job):
        reference = await ProviderCallDao.sample_reference(db, job.job_id)
        if reference or (job.input_snapshot or {}).get('videoStage') != 'sample':
            return reference
        exchanges = await ProviderCallDao.successful_sample_poll(db, job)
        for exchange in (exchanges or {}).values():
            status = exchange.get('httpStatus') if isinstance(exchange, dict) else None
            if type(status) is int and HTTP_SUCCESS_START <= status < HTTP_SUCCESS_END:
                reference = SampleVideoService.reference(exchange.get('response'), job.create_time,
                                                         expected_task_id=job.upstream_task_id)
                if reference:
                    return reference
        return None

    @staticmethod
    async def require_reference(db, job):
        reference = await SampleVideoService.saved_reference(db, job)
        if not reference:
            WorkspaceService.conflict('SAMPLE_REFERENCE_MISSING', '网关未返回可确认的样片引用编号，请联系管理员核查')
        if datetime.fromisoformat(reference['expiresAt']) <= await JobLeaseDao.now(db):
            WorkspaceService.conflict('SAMPLE_EXPIRED', '样片引用已过期，请重新生成样片')
        return reference
