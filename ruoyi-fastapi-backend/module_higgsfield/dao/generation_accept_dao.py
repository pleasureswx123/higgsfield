"""永久请求去重及任务固定引用写入。"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from module_higgsfield.entity.do.job_do import HfCreationJob, HfJobReference


class GenerationAcceptDao:
    @staticmethod
    async def unresolved_image(db, actor_id, project_id, request_hash):
        """查找当前用户在本项目提交过的相同未决图片任务。"""
        return await db.scalar(
            select(HfCreationJob.job_id).where(
                HfCreationJob.actor_id == actor_id, HfCreationJob.project_id == project_id,
                HfCreationJob.kind == 'image', HfCreationJob.orchestration_state == '3',
                HfCreationJob.request_hash == request_hash,
            ).order_by(HfCreationJob.job_id.desc()).limit(1)
        )

    @staticmethod
    async def existing(db: AsyncSession, actor_id: int, project_id: int, key: str) -> HfCreationJob | None:
        return await db.scalar(
            select(HfCreationJob).where(
                HfCreationJob.actor_id == actor_id,
                HfCreationJob.project_id == project_id,
                HfCreationJob.idempotency_key == key,
            )
        )

    @staticmethod
    async def create(db: AsyncSession, values: dict, compiled: dict, audit: dict) -> HfCreationJob:
        job = HfCreationJob(**values, **audit)
        db.add(job)
        await db.flush()
        for media in compiled['media']:
            sources = [source for source in compiled['sources'] if source['compiledOrdinal'] == media['ordinal']]
            db.add(
                HfJobReference(
                    job_id=job.job_id,
                    asset_version_id=int(media['assetVersionId']),
                    element_revision_id=None,
                    media_role=media['mediaRole'],
                    ordinal=media['ordinal'],
                    reference_snapshot={**media, 'sources': sources},
                    **audit,
                )
            )
        await db.flush()
        return job
