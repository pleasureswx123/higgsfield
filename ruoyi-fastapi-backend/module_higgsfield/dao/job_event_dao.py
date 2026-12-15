"""任务可见状态及通知在同一事务中持久化。"""

from datetime import datetime
from sqlalchemy import text
from module_higgsfield.dao.project_activity_notification_dao import ProjectActivityNotificationDao

from sqlalchemy.ext.asyncio import AsyncSession

from module_higgsfield.entity.do.job_do import HfCreationJob
from module_higgsfield.entity.do.outbox_do import HfOutboxEvent, HfTaskEvent


class JobEventDao:
    ORCHESTRATION = ('accepted', 'preparing', 'submitting', 'submission_unknown', 'running', 'finished', 'blocked')
    UPSTREAM = ('not_submitted', 'queued', 'running', 'succeeded', 'failed', 'cancelled', 'unknown')

    @staticmethod
    async def usage(db, job, now, worker, usage_state):
        audit = dict(create_by=worker, update_by=worker, create_time=now, update_time=now)
        db.add(
            HfTaskEvent(
                job_id=job.job_id,
                sequence=job.event_sequence,
                event_type='usage.updated',
                schema_version=1,
                payload={'usageState': usage_state, 'billingVisibility': 'unavailable'},
                occurred_time=now,
                **audit,
            )
        )
        db.add(
            HfOutboxEvent(
                event_type='task.changed',
                aggregate_type='creation_job',
                aggregate_id=job.job_id,
                payload={'jobId': str(job.job_id), 'sequence': str(job.event_sequence)},
                next_attempt_time=now,
                **audit,
            )
        )
        await db.flush()
        await ProjectActivityNotificationDao.publish(db, job)

    @staticmethod
    async def output(db, job, output, now, worker, *, progress=False):
        audit = dict(create_by=worker, update_by=worker, create_time=now, update_time=now)
        db.add(
            HfTaskEvent(
                job_id=job.job_id,
                sequence=job.event_sequence,
                event_type='output.state',
                schema_version=1,
                payload={
                    **({'downloadProgress': True} if progress else {}),
                    'outputId': str(output.output_id),
                    'revision': str(output.revision),
                    'archiveState': (
                        'not_started',
                        'archiving',
                        'archived',
                        'archive_failed',
                        'source_expired',
                        'not_applicable',
                    )[int(output.archive_state)],
                },
                occurred_time=now,
                **audit,
            )
        )
        db.add(
            HfOutboxEvent(
                event_type='task.changed',
                aggregate_type='creation_job',
                aggregate_id=job.job_id,
                payload={'jobId': str(job.job_id), 'sequence': str(job.event_sequence)},
                next_attempt_time=now,
                **audit,
            )
        )
        await db.flush()
        await ProjectActivityNotificationDao.publish(db, job)

    @classmethod
    async def state(cls, db: AsyncSession, row: HfCreationJob, now: datetime, worker: str, *, stage=None, reused_ordinal=None, upload_id=None) -> None:
        # 与任务写入同事务提交，回滚不会误唤醒；通知不携带提示词或凭据。
        if stage is None and reused_ordinal is None:
            await db.execute(text("SELECT pg_notify('hf_generation_ready_' || md5(current_schema()), '')"))
        audit = {'create_by': worker, 'update_by': worker, 'create_time': now, 'update_time': now}
        db.add(
            HfTaskEvent(
                job_id=row.job_id,
                sequence=row.event_sequence,
                event_type='task.state',
                schema_version=1,
                payload={
                    'revision': str(row.revision),
                    **({'stage': stage} if stage else {}),
                    **({'providerUploadId': str(upload_id)} if upload_id is not None else {}),
                    **({'reusedOrdinal': reused_ordinal} if reused_ordinal is not None else {}),
                    'orchestrationState': cls.ORCHESTRATION[int(row.orchestration_state)],
                    'upstreamState': cls.UPSTREAM[int(row.upstream_state)],
                    'cancelState': ('none', 'requested', 'confirmed', 'rejected', 'unsupported')[int(row.cancel_state)],
                },
                occurred_time=now,
                **audit,
            )
        )
        db.add(
            HfOutboxEvent(
                event_type='task.changed',
                aggregate_type='creation_job',
                aggregate_id=row.job_id,
                payload={'jobId': str(row.job_id), 'sequence': str(row.event_sequence)},
                next_attempt_time=now,
                **audit,
            )
        )
        await db.flush()
        await ProjectActivityNotificationDao.publish(db, row, own_only=stage is not None or reused_ordinal is not None)
