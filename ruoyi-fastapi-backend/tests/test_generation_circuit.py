"""在隔离 PostgreSQL 中验证故障通道不会占住领取名额或重复试发。"""
import asyncio
from datetime import timedelta
import os
from types import SimpleNamespace
import unittest

from sqlalchemy import text

from module_higgsfield.dao.generation_circuit_dao import GenerationCircuitDao as Circuit
from module_higgsfield.dao.job_lease_dao import JobLeaseDao
from module_higgsfield.entity.do.job_do import HfCreationJob
from module_higgsfield.service.job_lease_service import JobLeaseService
from tests import test_higgsfield_job_leases as leases


@unittest.skipUnless(os.getenv('HF_RUN_DB_TESTS') == '1', '需要隔离数据库')
class GenerationCircuitTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = leases.JobLeaseTests.asyncSetUp
    cleanup_schema = leases.JobLeaseTests.cleanup_schema
    migrate = leases.JobLeaseTests.migrate
    job = leases.JobLeaseTests.job

    async def claim(self, worker):
        async with self.sessions() as db:
            return await JobLeaseService.claim(db, worker, kinds=('image',), limit=100)

    async def test_150_jobs_outage_and_single_probe(self):
        scope = {'route': {'accountId': '7', 'connectionVersionId': '8'}}
        async with self.sessions() as db:
            due = await JobLeaseDao.now(db)
            db.add_all([self.job(next_action_time=due, idempotency_key=f'image-{i}', input_snapshot=scope) for i in range(150)])
            await db.commit()
        active = await self.claim('first')
        self.assertEqual(len(active), 100)
        async with self.sessions() as db:
            now = await JobLeaseDao.now(db)
            call = SimpleNamespace(started_time=now)
            for i, lease in enumerate(active):
                job = await db.get(HfCreationJob, lease.job_id)
                if i == 3:
                    # 前三笔故障落库后，已准备素材但尚未发送的请求也会被拦截。
                    self.assertFalse(await Circuit.allow(db, job, now, 'first'))
                await Circuit.observe(db, job, call, now, 'first', failure=True, accepted=False)
                job.lease_owner = job.lease_until = None
                job.orchestration_state = '5'
            await db.commit()
        self.assertEqual(await self.claim('second'), [])
        async with self.sessions() as db:
            self.assertEqual(await db.scalar(text("SELECT count(*) FROM hf_creation_job WHERE orchestration_state='0' AND lease_owner IS NULL")), 50)
            db.add(self.job(next_action_time=now, idempotency_key='other', input_snapshot={'route': {'accountId':'9','connectionVersionId':'8'}}))
            await db.commit()
        self.assertEqual(len(await self.claim('other')), 1)
        for index in range(4):
            async with self.sessions() as db:
                await db.execute(text("UPDATE hf_generation_circuit SET resume_time=clock_timestamp() - interval '1 second'"))
                await db.execute(text("UPDATE hf_creation_job SET next_action_time=clock_timestamp() WHERE orchestration_state='0' AND lease_owner IS NULL"))
                await db.commit()
            results = await asyncio.gather(self.claim('one'), self.claim('two'))
            probes = [lease for batch in results for lease in batch]
            self.assertEqual(len(probes), 1)
            self.assertEqual(await self.claim('three'), [])
            async with self.sessions() as db:
                job = await db.get(HfCreationJob, probes[0].job_id)
                now = await JobLeaseDao.now(db)
                self.assertTrue(await Circuit.allow(db, job, now, 'probe'))
                await Circuit.observe(db, job, SimpleNamespace(started_time=now-timedelta(seconds=1)), now,
                                      'probe', failure=index == 0, accepted=index > 0)
                job.orchestration_state = '5'
                job.lease_owner = job.lease_until = None
                await db.commit()
            if index == 0:
                self.assertEqual(await self.claim('retry'), [])
        async with self.sessions() as db:
            await db.execute(text("UPDATE hf_creation_job SET next_action_time=clock_timestamp() WHERE lease_owner IS NULL"))
            await db.commit()
        self.assertEqual(len(await self.claim('resumed')), 46)
