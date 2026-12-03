"""调用结束且不再自动核查时回收本地名额并留下不可删除审计，不改写供应商事实。"""
from sqlalchemy import select, or_
from module_higgsfield.entity.do.job_do import HfCreationJob
from module_higgsfield.entity.do.provider_call_do import HfProviderCall
from module_higgsfield.entity.do.audit_do import HfAuditLog
from module_higgsfield.dao.job_event_dao import JobEventDao


class UnknownCapacityDao:
    @staticmethod
    async def release_finished(db, now, worker):
        # 先锁任务再锁调用，与执行结果落库顺序一致；仍在自动核查的任务不回收。
        jobs = (await db.scalars(select(HfCreationJob).where(
            HfCreationJob.orchestration_state == '3', HfCreationJob.upstream_state == '6',
            HfCreationJob.next_action_time.is_(None),
            or_(HfCreationJob.lease_until.is_(None), HfCreationJob.lease_until <= now),
            select(HfProviderCall.call_id).where(
                HfProviderCall.job_id == HfCreationJob.job_id,
                HfProviderCall.operation.in_(('image', 'video_submit', 'chat')),
                HfProviderCall.state.in_(('2', '3')), HfProviderCall.acceptance == 'unknown',
                HfProviderCall.finished_time <= now,
                HfProviderCall.request_metadata['capacityReleasedAt'].astext.is_(None),
            ).exists(),
        ).order_by(HfCreationJob.job_id).limit(100).with_for_update(skip_locked=True))).all()
        released = 0
        for job in jobs:
            calls = (await db.scalars(select(HfProviderCall).where(
                HfProviderCall.job_id == job.job_id,
                HfProviderCall.operation.in_(('image', 'video_submit', 'chat')),
            ).with_for_update(skip_locked=True))).all()
            for call in calls:
                if await UnknownCapacityDao.release_call(db, call, now, worker, job.project_id):
                    released += 1
                    job.event_sequence += 1
                    job.revision += 1
                    job.update_by, job.update_time = worker, now
                    await JobEventDao.state(db, job, now, worker, stage='unknown_capacity_released')
        tests = (await db.scalars(select(HfProviderCall).where(
            HfProviderCall.operation == 'test', HfProviderCall.state.in_(('2', '3')),
            HfProviderCall.acceptance == 'unknown',
            HfProviderCall.finished_time <= now,
            HfProviderCall.request_metadata['capacityReleasedAt'].astext.is_(None),
        ).order_by(HfProviderCall.call_id).limit(100).with_for_update(skip_locked=True))).all()
        for call in tests:
            released += int(await UnknownCapacityDao.release_call(db, call, now, worker, None))
        await db.flush()
        return released

    @staticmethod
    async def release_call(db, call, now, worker, project_id):
        if (call.state not in ('2', '3') or call.acceptance != 'unknown' or not call.finished_time
                or call.finished_time > now or call.request_metadata.get('capacityReleasedAt')):
            return False
        call.request_metadata = {**call.request_metadata, 'capacityReleasedAt': now.isoformat(),
            'capacityReleaseEvidence': '本地调用已结束，释放调度名额；上游结果与费用仍待核实',
            'capacityReleasePolicy': {'finishedAt': call.finished_time.isoformat()}}
        call.update_by, call.update_time = worker, now
        db.add(HfAuditLog(actor_kind='system', project_id=project_id, object_type='provider_call',
            object_id=str(call.call_id), action='release_unknown_capacity',
            request_id=f'unknown-capacity-{call.call_id}',
            before_after={'capacityReserved': False, 'acceptance': 'unknown',
                          'finishedAt': call.finished_time.isoformat()},
            reason='本地调用结束，自动恢复队列；不重发请求、不确认成功失败或费用',
            create_by=worker, update_by=worker, create_time=now, update_time=now))
        return True
