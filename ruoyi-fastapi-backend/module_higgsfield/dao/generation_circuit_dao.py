"""共享生成通道状态；行锁仅覆盖短事务，不跨供应商请求。"""
from datetime import timedelta
from sqlalchemy import String, cast, or_, select, tuple_
from sqlalchemy.orm import aliased
from sqlalchemy.dialects.postgresql import insert

from module_higgsfield.entity.do.generation_circuit_do import HfGenerationCircuit as Circuit
from module_higgsfield.entity.do.job_do import HfCreationJob


class GenerationCircuitDao:
    WINDOW = timedelta(seconds=60)
    COOLDOWN = timedelta(seconds=30)
    FAILURE_LIMIT = 3
    RECOVERY_SUCCESSES = 3

    @staticmethod
    def key(job):
        route = (job.input_snapshot or {}).get('route') or {}
        if job.kind in ('image', 'video') and route.get('connectionVersionId') and route.get('accountId'):
            return int(route['connectionVersionId']), int(route['accountId']), job.kind

    @staticmethod
    def eligible(job, now):
        """先滤掉暂停通道再分页，故障队列不挤掉其他通道的候选任务。"""
        probe = aliased(HfCreationJob)
        route = job.input_snapshot['route']
        live = select(probe.job_id).where(probe.job_id == Circuit.probe_job_id,
            probe.lease_until > now).correlate(Circuit).exists()
        blocked = select(Circuit.circuit_id).where(
            cast(Circuit.connection_version_id, String) == route['connectionVersionId'].astext,
            cast(Circuit.account_id, String) == route['accountId'].astext,
            Circuit.kind == job.kind, Circuit.resume_time.is_not(None),
            or_(Circuit.resume_time > now, live)).correlate(job).exists()
        return or_(job.orchestration_state.not_in(('0', '1')), ~blocked)

    @staticmethod
    async def paused(db, jobs):
        keys = {key for job in jobs if (key := GenerationCircuitDao.key(job))}
        if not keys:
            return {}
        rows = await db.scalars(select(Circuit).where(
            tuple_(Circuit.connection_version_id, Circuit.account_id, Circuit.kind).in_(keys),
            Circuit.resume_time.is_not(None)))
        return {(r.connection_version_id, r.account_id, r.kind): r for r in rows}

    @classmethod
    async def locked(cls, db, job, worker):
        key = cls.key(job)
        if not key:
            return None
        scope = dict(zip(('connection_version_id', 'account_id', 'kind'), key))
        await db.execute(insert(Circuit).values(**scope, create_by=worker, update_by=worker)
                         .on_conflict_do_nothing(constraint='uq_hf_generation_circuit'))
        return await db.scalar(select(Circuit).filter_by(**scope).with_for_update().execution_options(populate_existing=True))

    @classmethod
    async def allow(cls, db, job, now, worker):
        row = await cls.locked(db, job, worker)
        if row is None or row.resume_time is None:
            return True
        if now < row.resume_time:
            return False
        if row.probe_job_id and row.probe_job_id != job.job_id:
            live = await db.scalar(select(HfCreationJob.job_id).where(
                HfCreationJob.job_id == row.probe_job_id, HfCreationJob.lease_until > now))
            if live:
                return False
        row.probe_job_id = job.job_id
        row.update_by, row.update_time = worker, now
        return True

    @classmethod
    async def observe(cls, db, job, call, now, worker, *, failure, accepted):
        row = await cls.locked(db, job, worker)
        if row is None or (row.recovered_time and call.started_time < row.recovered_time):
            return
        if row.resume_time is not None:
            if row.probe_job_id != job.job_id:
                return
            row.probe_job_id = None
            if accepted:
                row.successes += 1
                if row.successes >= cls.RECOVERY_SUCCESSES:
                    row.resume_time, row.recovered_time, row.failures = None, now, []
            else:
                row.successes = 0
                if failure:
                    row.resume_time = now + cls.COOLDOWN
        elif failure:
            row.failures = [t for t in row.failures if t >= now - cls.WINDOW] + [now]
            if len(row.failures) >= cls.FAILURE_LIMIT:
                row.resume_time, row.successes = now + cls.COOLDOWN, 0
        else:
            return
        row.update_by, row.update_time = worker, now
