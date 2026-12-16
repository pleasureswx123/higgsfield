"""读取已有执行事实，不触发任务调度或供应商请求。"""
from sqlalchemy import func, select
from module_higgsfield.entity.do.asset_do import HfAsset, HfAssetVersion
from module_higgsfield.entity.do.outbox_do import HfTaskEvent
from module_higgsfield.entity.do.provider_call_do import HfProviderCall
from module_higgsfield.entity.do.provider_upload_do import HfProviderUpload


class GenerationTraceDao:
    @staticmethod
    async def reference_name(db, version_id):
        return await db.scalar(select(HfAsset.asset_name).join(
            HfAssetVersion, HfAssetVersion.asset_id == HfAsset.asset_id,
        ).where(HfAssetVersion.version_id == version_id, HfAsset.del_flag == '0'))

    @staticmethod
    async def media_uploads(db, job, media, sent):
        account = (job.input_snapshot.get('route') or {}).get('accountId')
        if not account or not media:
            return []
        u = HfProviderUpload
        return (await db.scalars(select(u).where(
            u.asset_version_id.in_([int(item['assetVersionId']) for item in media]),
            u.account_id == int(account), u.credential_version_id == job.credential_version_id,
            u.create_time <= sent, u.expires_time > sent, u.url_ciphertext.is_not(None),
        ))).all()

    @staticmethod
    async def latest_stage(db, job_id):
        return await db.scalar(select(HfTaskEvent.payload['stage'].astext).where(
            HfTaskEvent.job_id == job_id, HfTaskEvent.payload.has_key('stage'),
        ).order_by(HfTaskEvent.sequence.desc()).limit(1))

    @staticmethod
    async def events(db, job_id):
        rows = await db.scalars(select(HfTaskEvent).where(
            HfTaskEvent.job_id == job_id,
            HfTaskEvent.event_type.in_(('task.state', 'output.state', 'task.problem', 'usage.updated')),
            ~HfTaskEvent.payload.has_key('downloadProgress'),
        ).order_by(HfTaskEvent.sequence.desc()).limit(200))
        return list(reversed(rows.all()))

    @staticmethod
    async def reused_ordinals(db, job_id):
        value = HfTaskEvent.payload['reusedOrdinal'].as_integer()
        return set(await db.scalars(select(value).distinct().where(
            HfTaskEvent.job_id == job_id, HfTaskEvent.payload.has_key('reusedOrdinal'),
        )))

    @staticmethod
    async def poll_summary(db, job_id):
        """统计整次任务的状态查询，累计时长仅计入已结束的调用。"""
        call = HfProviderCall
        count, finished, spent, first_query, result_query = (await db.execute(select(
            func.count(), func.count(call.finished_time), func.sum(call.finished_time - call.started_time),
            func.min(call.started_time),
            func.min(call.finished_time).filter(call.response_metadata['upstreamState'].astext == 'succeeded'),
        ).where(call.job_id == job_id, call.operation == 'video_poll'))).one()
        return {'count': count, 'finishedCount': finished,
                'firstQueryAt': first_query, 'resultAt': result_query,
                'resultWaitMs': round((result_query - first_query).total_seconds() * 1000) if result_query and first_query else None,
                'requestMs': round(spent.total_seconds() * 1000) if spent is not None else None}

    @staticmethod
    async def calls(db, job_id):
        # 保留全部轮询与素材请求，前端折叠展示，避免较早的失败调用消失。
        return list(await db.scalars(select(HfProviderCall).where(
            HfProviderCall.job_id == job_id,
        ).order_by(HfProviderCall.call_id)))

    @staticmethod
    async def preparation(db, job, media, calls):
        """只查当前项目、创建人、供应商账号、凭据与固定素材版本对应的准备证据。"""
        account = (job.input_snapshot.get('route') or {}).get('accountId')
        versions = {str(item['assetVersionId']) for item in media if item.get('assetVersionId')}
        if not account or not versions:
            return [], {}
        c, u, event = HfProviderCall, HfProviderUpload, HfTaskEvent
        links = set(await db.scalars(select(event.payload['providerUploadId'].astext).where(
            event.job_id == job.job_id, event.payload.has_key('providerUploadId')).distinct()))
        links.update(str(call.request_metadata['providerUploadId']) for call in calls
                     if call.request_metadata.get('providerUploadId'))
        scope = (c.preparation_project_id == job.project_id, c.actor_id == job.actor_id,
                 c.account_id == int(account), c.credential_version_id == job.credential_version_id,
                 c.request_metadata['assetVersionId'].astext.in_(versions))
        # 旧记录缺少复用事件编号时，每个版本只追溯提交前最后一次预上传。
        earlier = select(func.max(c.call_id)).where(
            *scope, c.operation == 'upload', c.started_time <= job.create_time,
        ).group_by(c.request_metadata['assetVersionId'].astext)
        ids = [int(value) for value in links if value.isdecimal()]
        uploads = list(await db.scalars(select(u).where(
            u.account_id == int(account), u.credential_version_id == job.credential_version_id,
            u.asset_version_id.in_([int(value) for value in versions]),
            u.provider_upload_id.in_(ids) | u.provider_call_id.in_(earlier)
            | u.provider_call_id.in_([call.call_id for call in calls if call.operation == 'upload']),
        )))
        by_id = {str(upload.provider_upload_id): upload for upload in uploads}
        rows = list(await db.scalars(select(c).where(
            *scope, c.operation.in_(('upload', 'register', 'asset_get')),
            c.call_id.in_([upload.provider_call_id for upload in uploads])
            | c.request_metadata['providerUploadId'].astext.in_(list(by_id)),
            c.started_time <= (job.finished_time or job.update_time if job.orchestration_state in {'5', '6'}
                               else func.clock_timestamp()),
        ).order_by(c.call_id)))
        return rows, by_id
