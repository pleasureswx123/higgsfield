"""调用身份写入和任务提交意图查询。"""

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from module_higgsfield.entity.do.provider_call_do import HfProviderCall


class ProviderCallDao:
    @staticmethod
    async def asset_invalidations(db, job_id, asset_version_id, project):
        return await db.scalar(select(func.count()).select_from(HfProviderCall).where(
            HfProviderCall.job_id == job_id, HfProviderCall.operation == 'asset_get',
            HfProviderCall.business_code == 'ASSET_ID_INVALID',
            HfProviderCall.request_metadata['assetVersionId'].astext == str(asset_version_id),
            HfProviderCall.request_metadata['project'].astext == project,
        ))

    @staticmethod
    async def sample_parameters(db, job_id):
        call = HfProviderCall
        return await db.scalar(select(call.response_metadata['actualParameters']).where(
            call.job_id == job_id, call.operation == 'video_poll', call.http_status.between(200, 299),
            call.response_metadata['upstreamState'].astext == 'succeeded',
        ).order_by(call.call_id.desc()).limit(1))

    @staticmethod
    async def sample_reference(db, job_id):
        return await db.scalar(select(HfProviderCall.response_metadata['sampleReference']).where(
            HfProviderCall.job_id == job_id, HfProviderCall.operation == 'video_poll',
            HfProviderCall.response_metadata.has_key('sampleReference'),
        ).order_by(HfProviderCall.call_id.desc()).limit(1))

    @staticmethod
    async def successful_sample_poll(db, job):
        call = HfProviderCall
        return await db.scalar(select(call.request_metadata['exchanges']).where(
            call.job_id == job.job_id, call.operation == 'video_poll', call.http_status.between(200, 299),
            call.request_metadata['nativeVideo'].as_boolean().is_(True),
            call.request_metadata['upstreamTaskId'].astext == job.upstream_task_id,
            call.response_metadata['upstreamState'].astext == 'succeeded',
        ).order_by(call.call_id.desc()).limit(1))

    @staticmethod
    async def get(db: AsyncSession, call_id: int):
        return await db.scalar(select(HfProviderCall).where(HfProviderCall.call_id == call_id))

    @staticmethod
    async def sending_polls(db: AsyncSession, job_id: int) -> list[HfProviderCall]:
        return list(
            await db.scalars(
                select(HfProviderCall)
                .where(
                    HfProviderCall.job_id == job_id,
                    HfProviderCall.state == '1',
                    HfProviderCall.operation == 'video_poll',
                )
                .order_by(HfProviderCall.call_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        )

    @staticmethod
    async def sending_submissions(db: AsyncSession, job_id: int) -> list[HfProviderCall]:
        return list(
            await db.scalars(
                select(HfProviderCall)
                .where(
                    HfProviderCall.job_id == job_id,
                    HfProviderCall.state == '1',
                    HfProviderCall.operation.in_(('image', 'video_submit', 'chat')),
                )
                .order_by(HfProviderCall.call_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        )

    @staticmethod
    async def locked(db: AsyncSession, call_id: int) -> HfProviderCall | None:
        return await db.scalar(
            select(HfProviderCall)
            .where(HfProviderCall.call_id == call_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    @staticmethod
    async def submission(db: AsyncSession, job_id: int) -> HfProviderCall | None:
        return await db.scalar(
            select(HfProviderCall)
            .where(HfProviderCall.job_id == job_id, HfProviderCall.operation.in_(('image', 'video_submit', 'chat')))
            .order_by(HfProviderCall.call_id)
            .limit(1)
        )

    @staticmethod
    async def add(db: AsyncSession, values: dict) -> HfProviderCall:
        row = HfProviderCall(**values)
        db.add(row)
        await db.flush()
        return row
