"""供应商核查只追加审计事实，不调度任务、不创建账务事件。"""
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from module_higgsfield.dao.generation_read_dao import GenerationReadDao
from module_higgsfield.dao.incident_read_dao import IncidentReadDao
from module_higgsfield.dao.price_source_dao import PriceSourceDao
from module_higgsfield.dao.provider_call_dao import ProviderCallDao
from module_higgsfield.service.admin_scope_service import AdminScopeService
from module_higgsfield.service.project_workspace_service import WorkspaceService
from module_higgsfield.service.write_service import WriteService


def supplier_summary(call):
    """独立白名单投影，绝不复制原始请求、响应、地址参数或核查备注。"""
    exchanges = (call.request_metadata or {}).get('exchanges') or {}
    rows = [v for v in exchanges.values() if isinstance(v, dict)] if isinstance(exchanges, dict) else []
    exchange = max(rows, key=lambda v: str(v.get('startedAt')), default={})
    request = exchange.get('request') or {}
    if not isinstance(request, dict):
        request = {}
    body = request.get('body')
    if not isinstance(body, dict):
        body = {}
    sent = call.started_time
    try:
        timestamp = datetime.fromisoformat(exchange['requestSentAt'])
        if timestamp.tzinfo:
            sent = timestamp
    except (KeyError, TypeError, ValueError):
        pass
    parts = ['请核查本次请求的受理情况、生成结果、用量、扣费及退款情况，并提供请求编号。']
    if sent:
        parts.append('北京时间 ' + sent.astimezone(timezone(timedelta(hours=8))).isoformat(' ', timespec='milliseconds'))
    parts.append('调用类型 ' + ('图片编辑' if body.get('images') else '图片生成' if call.operation == 'image' else '视频生成'))
    try:
        path = urlsplit(str(request.get('url', ''))).path
        if re.fullmatch(r'/(gw/)?v1/content/models/image/(edits|generations)', path):
            parts.append('接口 ' + path)
    except ValueError:
        pass
    if re.fullmatch(r'mm-[a-z0-9.-]{1,48}', str(body.get('model'))):
        parts.append('模型 ' + body['model'])
    if re.fullmatch(r'\d{2,5}x\d{2,5}', str(body.get('size'))):
        parts.append('尺寸 ' + body['size'])
    if isinstance(body.get('images'), list):
        parts.append(f"输入图片 {len(body['images'])} 张")
    if type(body.get('n')) is int:
        parts.append(f"生成数量 {body['n']} 张")
    if call.http_status:
        parts.append(f'HTTP {call.http_status}')
    digest = exchange.get('requestBodySha256')
    if isinstance(digest, str) and re.fullmatch('[a-f0-9]{64}', digest):
        parts.append('请求正文 SHA-256 前 16 位 ' + digest[:16])
    return '\n'.join(parts)


class IncidentSupplierService:
    @staticmethod
    async def describe(db, row, result):
        history = await IncidentReadDao.supplier_reviews(db, row.job_id)
        result['supplierReviews'] = [
            {'id': str(item.audit_id), 'operator': item.create_by, 'time': item.create_time.isoformat(),
             'reason': item.reason, **item.before_after} for item in history
        ]
        if row.orchestration_state == '3' and row.kind in ('image', 'video'):
            call = await ProviderCallDao.submission(db, row.job_id)
            if call:
                result['supplierSummary'] = supplier_summary(call)
                result['allowedActions'].append('supplier_review')

    @staticmethod
    async def record(db, user, identity, payload, key):
        prefix, path = '/api/admin/v1', f'/generation-incidents/{identity}/actions'
        data = payload.model_dump(by_alias=True, exclude_none=True)
        try:
            await WriteService.lock(db, user, path, key, api_prefix=prefix)
            job = await GenerationReadDao.job(db, identity, lock='write')
            if job is None:
                WorkspaceService.conflict('RESOURCE_NOT_FOUND', '任务不存在或不在管理范围内')
            for permission in ('operations:read', 'operations:recover'):
                await AdminScopeService.project(db, user, job.project_id, permission)
            replay = await WriteService.replay(db, user, path, key, data, api_prefix=prefix)
            if replay:
                await db.commit()
                return replay, True
            WorkspaceService.check_revision(job, payload.revision)
            call = await ProviderCallDao.submission(db, identity)
            if job.orchestration_state != '3' or job.kind not in ('image', 'video') or not call:
                WorkspaceService.conflict('REVIEW_UNAVAILABLE', '当前任务不再处于提交未知状态，请刷新详情')
            await PriceSourceDao.audit(db, dict(
                actor_id=user.user.user_id, actor_kind='user', project_id=job.project_id,
                object_type='creation_job', object_id=str(identity), action='supplier_review', reason=payload.reason,
                request_id=WriteService.digest({'prefix': prefix, 'path': path, 'key': key}),
                before_after={'review': data['review'], 'evidenceRef': payload.evidence_ref,
                              'callId': str(call.call_id), 'revision': payload.revision}, **WriteService.audit(user)))
            receipt = {'jobId': str(identity), 'revision': str(job.revision), 'action': 'supplier_review'}
            return await WriteService.finish(db, user, path, key, data, receipt, 'generation', identity, api_prefix=prefix)
        except Exception:
            await db.rollback()
            raise
