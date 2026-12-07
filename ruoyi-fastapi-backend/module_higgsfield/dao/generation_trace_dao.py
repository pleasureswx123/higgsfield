"""读取已有执行事实，不触发任务调度或供应商请求。"""
from sqlalchemy import func, select
from module_higgsfield.entity.do.outbox_do import HfTaskEvent
from module_higgsfield.entity.do.provider_call_do import HfProviderCall
from module_higgsfield.entity.do.provider_upload_do import HfProviderUpload


class GenerationTraceDao:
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
        # 较长视频任务可能有很多轮查询，仍须保留最初的生成和素材上传证据。
        recent = select(HfProviderCall.call_id).where(
            HfProviderCall.job_id == job_id,
        ).order_by(HfProviderCall.call_id.desc()).limit(20)
        rows = await db.scalars(select(HfProviderCall).where(
            HfProviderCall.job_id == job_id,
            HfProviderCall.operation.in_(('image', 'video_submit', 'upload'))
            | ((HfProviderCall.operation == 'video_poll')
               & HfProviderCall.response_metadata['upstreamState'].astext.in_(('succeeded', 'failed')))
            | HfProviderCall.call_id.in_(recent),
        ).order_by(HfProviderCall.call_id))
        return rows.all()
