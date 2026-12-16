"""归档阶段并发、文件绑定及事件回滚。"""

import importlib.util
import asyncio
import os
from pathlib import Path
import unittest
from unittest.mock import patch, AsyncMock
from sqlalchemy import text
from exceptions.exception import ServiceWarning
from module_higgsfield.entity.do.asset_do import HfStoredFile
from module_higgsfield.dao.job_event_dao import JobEventDao
from module_higgsfield.service.output_archive_service import OutputArchiveService
from module_higgsfield.service.output_archive_worker import OutputArchiveWorker
from module_higgsfield.service.output_source_crypto_service import OutputSourceCryptoService
from module_higgsfield.service.credential_crypto_service import CredentialKeyring
from module_higgsfield.dao.generated_output_dao import GeneratedOutputDao
from module_higgsfield.service.write_service import WriteService
from tests import test_higgsfield_generated_outputs as outputs
from tests import test_higgsfield_job_storage as storage


@unittest.skipUnless(os.getenv('HF_RUN_DB_TESTS') == '1', '需要显式启用隔离数据库测试')
class OutputArchiveTests(unittest.IsolatedAsyncioTestCase):
    cleanup_schema = outputs.GeneratedOutputTests.cleanup_schema
    migrate = outputs.GeneratedOutputTests.migrate
    output = outputs.GeneratedOutputTests.output
    job = storage.JobStorageTests.job

    async def asyncSetUp(self):
        await outputs.GeneratedOutputTests.asyncSetUp(self)
        spec = importlib.util.spec_from_file_location(
            'archive_files', Path(__file__).resolve().parents[1] / 'alembic/versions/20261027_06_assets.py'
        )
        self.migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.migration)
        await self.migrate('upgrade')
        async with self.sessions() as db:
            job = self.job(orchestration_state='5', upstream_state='3', billing_state='0')
            db.add(job)
            await db.flush()
            output = self.output(job_id=job.job_id, source_url_ciphertext=b'encrypted-test-source')
            file = HfStoredFile(
                storage_key='test/archive',
                sha256='a' * 64,
                byte_size=64,
                mime_type='image/png',
                state='1',
                **WriteService.audit(self.owner),
            )
            db.add_all([output, file])
            await db.flush()
            self.identity, self.file_id = output.output_id, file.file_id
            await db.commit()

    async def change(self, revision, action, **kwargs):
        async with self.sessions() as db:
            db.autoflush = False
            return await OutputArchiveService.mutate(
                db, self.identity, revision=revision, action=action, worker='archiver', **kwargs
            )

    async def test_download_progress_preserves_lease_and_rejects_stale_writer(self):
        begun = await self.change(1, 'begin')
        revision = int(begun['revision'])
        facts = dict(stage='downloading', bytes=64, totalBytes=128, elapsedSeconds=1,
                     dnsSeconds=0.1, firstByteSeconds=0.2, requests=5, resumeCount=0,
                     receivedBytes=64, connections=4)
        async with self.sessions() as db:
            await OutputArchiveService.progress(db, self.identity, revision=revision, worker='archiver', facts=facts)
            output = await GeneratedOutputDao.get(db, self.identity)
            self.assertEqual(output.revision, revision)
            self.assertEqual(output.actual_metadata['archiveDownload'], facts)
            log = [{'startedAt': '2026-12-15T02:39:20Z', 'range': 'bytes=0-0', 'conditional': False, 'httpStatus': 206}]
            await OutputArchiveService.progress(db, self.identity, revision=revision, worker='archiver',
                                                facts={**facts, 'requestLog': log})
            output = await GeneratedOutputDao.get(db, self.identity)
            self.assertEqual(output.actual_metadata['downloadAttempts'][str(revision)], log)
            await db.rollback()
            with self.assertRaises(ServiceWarning):
                await OutputArchiveService.progress(db, self.identity, revision=revision-1, worker='old', facts=facts)
        renewed = await self.change(revision, 'renew')
        self.assertEqual(int(renewed['revision']), revision)

    async def test_backoff_pauses_after_five_failures_and_crashes_are_bounded(self):
        revision = 1
        for attempt in range(1, 6):
            started = await self.change(revision, 'begin')
            failed = await self.change(int(started['revision']), 'fail')
            revision = int(failed['revision'])
            async with self.sessions() as db:
                row = (await db.execute(text('SELECT actual_metadata,next_retry_time,update_time FROM hf_generated_output'))).one()
                self.assertEqual(row.actual_metadata['archiveRecovery']['attempts'], attempt)
                self.assertEqual(row.actual_metadata['archiveRecovery']['paused'], attempt == 5)
                if attempt < 5:
                    self.assertAlmostEqual((row.next_retry_time - row.update_time).total_seconds(), 60 * 2 ** (attempt - 1), delta=0.002)
                    await db.execute(text("UPDATE hf_generated_output SET next_retry_time=clock_timestamp()-interval '1 second'"))
                    await db.commit()
                else:
                    self.assertIsNone(row.next_retry_time)
                    self.assertEqual(await GeneratedOutputDao.archive_candidates(db, row.update_time, 10), [])
        with self.assertRaises(ServiceWarning):
            await self.change(revision, 'begin')
        async with self.sessions() as db:
            # 模拟第五次下载进程崩溃、没来得及写 fail 的历史。
            await db.execute(text("UPDATE hf_generated_output SET archive_state='1',actual_metadata=CAST(:metadata AS jsonb),next_retry_time=clock_timestamp()-interval '1 second'"),
                             {'metadata': '{"archiveRecovery":{"attempts":5,"paused":false}}'})
            await db.commit()
        self.assertEqual((await self.change(revision, 'begin'))['archiveState'], 'archive_failed')

    async def archive_worker(self):
        crypto = OutputSourceCryptoService(CredentialKeyring('v1', {'v1': b'x' * 32}, b'y' * 32))
        async with self.sessions() as db:
            output = await GeneratedOutputDao.get(db, self.identity)
            output.source_url_ciphertext = crypto.encrypt(
                'https://media.example/result.png', output.job_id, output.ordinal
            )
            await db.commit()
        downloader = AsyncMock()
        downloader.storage = None  # 本夹具模拟下载器，无真实 NAS 根目录。
        downloader.download.return_value = dict(
            storage_key='media/' + 'c' * 32,
            sha256='d' * 64,
            byte_size=72,
            mime_type='image/png',
            width=16,
            height=8,
        )
        return OutputArchiveWorker(self.sessions, 'archive-worker', downloader, crypto), downloader

    async def test_invalid_media_stops_but_probe_outage_retries(self):
        worker, downloader = await self.archive_worker()
        downloader.download.side_effect = ServiceWarning(data={'errorCode': 'MEDIA_VALIDATOR_UNAVAILABLE'})
        self.assertEqual((await worker.process(self.identity, 1))['status'], 'failed')
        async with self.sessions() as db:
            output = await GeneratedOutputDao.get(db, self.identity)
            self.assertIsNotNone(output.next_retry_time)
            self.assertFalse(output.actual_metadata['archiveRecovery']['paused'])
            revision = output.revision
            await db.execute(text("UPDATE hf_generated_output SET next_retry_time=clock_timestamp()-interval '1 second'"))
            await db.commit()
        downloader.download.side_effect = ServiceWarning(data={'errorCode': 'MEDIA_INVALID'})
        self.assertEqual((await worker.process(self.identity, revision))['status'], 'failed')
        async with self.sessions() as db:
            output = await GeneratedOutputDao.get(db, self.identity)
            self.assertIsNone(output.next_retry_time)
            self.assertEqual(output.actual_metadata['archiveRecovery']['reason'], 'invalid_metadata')
        self.assertEqual(await worker.run_once(), [])

    async def test_invalid_format_pauses_after_one_download(self):
        worker, downloader = await self.archive_worker()
        downloader.download.return_value['mime_type'] = 'image/unknown'
        result = await worker.process(self.identity, 1)
        self.assertEqual(result['status'], 'failed')
        async with self.sessions() as db:
            output = await GeneratedOutputDao.get(db, self.identity)
            self.assertEqual(output.archive_state, '3')
            self.assertIsNone(output.next_retry_time)
            self.assertEqual(output.actual_metadata['archiveRecovery'],
                             {'paused': True, 'attempts': 1, 'reason': 'unsupported_format'})
        self.assertEqual(await worker.run_once(), [])
        self.assertEqual(downloader.download.await_count, 1)

    async def test_worker_competition_downloads_once(self):
        worker, downloader = await self.archive_worker()
        results = await asyncio.gather(worker.process(self.identity, 1), worker.process(self.identity, 1))
        self.assertEqual(sorted(row['status'] for row in results), ['archived', 'skipped'])
        downloader.download.assert_awaited_once_with('https://media.example/result.png', kind='image')
        self.assertEqual(await worker.run_once(), [])
        async with self.sessions() as db:
            output = await GeneratedOutputDao.get(db, self.identity)
            self.assertEqual(output.archive_state, '2')
            self.assertIsNotNone(output.file_id)

    async def test_concurrent_users_keep_their_own_video_files(self):
        worker, downloader = await self.archive_worker()
        expected = {}
        async with self.sessions() as db:
            for index in range(12):
                job = self.job(kind='video', actor_id=index + 2, idempotency_key=f'video-{index}',
                               orchestration_state='5', upstream_state='3')
                db.add(job)
                await db.flush()
                url = f'https://media.example/{job.job_id}'
                output = self.output(job_id=job.job_id, kind='video',
                                     source_url_ciphertext=worker.crypto.encrypt(url, job.job_id, 0))
                db.add(output)
                await db.flush()
                expected[output.output_id] = f'media/{job.job_id:032x}'
            await db.commit()

        async def download(url, *, kind):
            self.assertEqual(kind, 'video')
            job_id = int(url.rsplit('/', 1)[1])
            return dict(storage_key=f'media/{job_id:032x}', sha256='d' * 64, byte_size=72,
                        mime_type='video/quicktime' if job_id % 2 else 'video/mp4', width=16, height=8, seconds=5)

        downloader.download.side_effect = download
        competitors = [OutputArchiveWorker(self.sessions, f'archive-{i}', downloader, worker.crypto)
                       for i in range(2)]
        results = await asyncio.gather(*(archiver.process(identity, 1)
                                         for identity in expected for archiver in competitors))
        self.assertEqual(sum(item['status'] == 'archived' for item in results), len(expected))
        self.assertEqual(downloader.download.await_count, len(expected))
        async with self.sessions() as db:
            rows = await db.execute(text("SELECT output_id,storage_key FROM hf_generated_output "
                                         "JOIN hf_stored_file USING(file_id) WHERE kind='video' AND archive_state='2'"))
            self.assertEqual(dict(rows.all()), expected)

    async def test_worker_failure_delays_retry_and_recovers_expired_lease(self):
        worker, downloader = await self.archive_worker()
        downloader.download.side_effect = ValueError('模拟无效媒体')
        self.assertEqual((await worker.run_once())[0]['status'], 'failed')
        self.assertEqual(await worker.run_once(), [])
        async with self.sessions() as db:
            self.assertEqual(await db.scalar(text('SELECT archive_state FROM hf_generated_output')), '3')
            await db.execute(
                text(
                    "UPDATE hf_generated_output SET archive_state='1', next_retry_time=clock_timestamp()-interval '1 second'"
                )
            )
            await db.commit()
        downloader.download.side_effect = None
        self.assertEqual((await worker.run_once())[0]['status'], 'archived')

    async def test_download_registration_is_atomic_and_replayable(self):
        await self.change(1, 'begin')
        facts = dict(
            storage_key='media/' + 'b' * 32, sha256='c' * 64, byte_size=72, mime_type='image/png', width=16, height=8
        )

        async def register(revision=2):
            async with self.sessions() as db:
                return await OutputArchiveService.register_download(
                    db, self.identity, revision=revision, worker='archiver', facts=facts
                )

        original = JobEventDao.output

        async def fail(*args):
            await original(*args)
            raise RuntimeError('模拟事件失败')

        with patch.object(JobEventDao, 'output', side_effect=fail), self.assertRaises(RuntimeError):
            await register()
        async with self.sessions() as db:
            self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_stored_file')), 1)
            self.assertEqual(await db.scalar(text('SELECT archive_state FROM hf_generated_output')), '1')
        result = await register()
        self.assertEqual(result['archiveState'], 'archived')
        self.assertEqual(await register(), result)
        facts['storage_key'] = 'media/' + 'd' * 32
        with self.assertRaises(ServiceWarning):
            await register()
        async with self.sessions() as db:
            self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_stored_file')), 2)
            self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_task_event')), 2)

    async def test_stale_download_registration_leaves_no_file_row(self):
        await self.change(1, 'begin')
        async with self.sessions() as db:
            with self.assertRaises(ServiceWarning):
                await OutputArchiveService.register_download(
                    db,
                    self.identity,
                    revision=1,
                    worker='archiver',
                    facts=dict(
                        storage_key='media/' + 'e' * 32,
                        sha256='f' * 64,
                        byte_size=72,
                        mime_type='image/png',
                        width=16,
                        height=8,
                    ),
                )
        async with self.sessions() as db:
            self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_stored_file')), 1)

    async def test_binding_replay_preserves_job_and_file_identity(self):
        await self.change(1, 'begin')
        renewed = await self.change(2, 'renew')
        self.assertEqual(renewed['revision'], '2')
        result = await self.change(2, 'complete', file_id=self.file_id)
        self.assertEqual(result['archiveState'], 'archived')
        replay = await self.change(2, 'complete', file_id=self.file_id)
        self.assertEqual(replay, result)
        with self.assertRaises(ServiceWarning):
            await self.change(3, 'complete', file_id=self.file_id + 1)
        async with self.sessions() as db:
            self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_task_event')), 2)
            self.assertEqual(
                (
                    await db.execute(
                        text('SELECT orchestration_state,upstream_state,billing_state FROM hf_creation_job')
                    )
                ).one(),
                ('5', '3', '0'),
            )

    async def test_expired_stage_reclaimed_and_old_writer_rejected(self):
        await self.change(1, 'begin')
        with self.assertRaises(ServiceWarning):
            await self.change(2, 'begin')
        async with self.sessions() as db:
            await db.execute(
                text("UPDATE hf_generated_output SET next_retry_time=clock_timestamp()-interval '1 second'")
            )
            await db.commit()
        with self.assertRaises(ServiceWarning):
            await self.change(2, 'complete', file_id=self.file_id)
        with self.assertRaises(ServiceWarning):
            await self.change(2, 'renew')
        await self.change(2, 'begin')
        with self.assertRaises(ServiceWarning):
            await self.change(2, 'complete', file_id=self.file_id)
        await self.change(3, 'complete', file_id=self.file_id)

    async def test_unready_file_and_event_failure_cannot_mark_archived(self):
        await self.change(1, 'begin')
        async with self.sessions() as db:
            await db.execute(text("UPDATE hf_stored_file SET state='2'"))
            await db.commit()
        with self.assertRaises(ServiceWarning):
            await self.change(2, 'complete', file_id=self.file_id)
        async with self.sessions() as db:
            await db.execute(text("UPDATE hf_stored_file SET state='1'"))
            await db.commit()
        original = JobEventDao.output

        async def fail(*args):
            await original(*args)
            raise RuntimeError('模拟事件写入后故障')

        with patch.object(JobEventDao, 'output', side_effect=fail), self.assertRaises(RuntimeError):
            await self.change(2, 'complete', file_id=self.file_id)
        async with self.sessions() as db:
            self.assertEqual(
                (await db.execute(text('SELECT archive_state,file_id,revision FROM hf_generated_output'))).one(),
                ('1', None, 2),
            )
            self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_outbox_event')), 1)

    async def test_source_expiry_and_retry_delay(self):
        await self.change(1, 'begin')
        await self.change(2, 'fail')
        with self.assertRaises(ServiceWarning):
            await self.change(3, 'begin')
        async with self.sessions() as db:
            await db.execute(
                text(
                    "UPDATE hf_generated_output SET source_expires_time=clock_timestamp()-interval '1 second',next_retry_time=clock_timestamp()-interval '1 second'"
                )
            )
            await db.commit()
        result = await self.change(3, 'begin')
        self.assertEqual(result['archiveState'], 'source_expired')
