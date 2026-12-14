"""永久请求去重及任务固定引用写入。"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from module_higgsfield.entity.do.job_do import HfCreationJob, HfJobReference


class GenerationAcceptDao:
    @staticmethod
    async def unresolved_inputs(db, actor_id, project_id, kind, version_id):
        # 只取当前用户、项目和版本的未决生成输入，不返回提示词给客户端。
        job = HfCreationJob
        return (await db.execute(
            select(job.job_id, job.input_snapshot).where(
                job.actor_id == actor_id, job.project_id == project_id, job.kind == kind,
                job.model_version_id == version_id, job.orchestration_state == '3',
            ).order_by(job.job_id.desc())
        )).all()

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
