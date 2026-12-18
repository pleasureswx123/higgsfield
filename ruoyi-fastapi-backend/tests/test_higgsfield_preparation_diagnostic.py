"""准备异常分类不允许任意错误文本进入审计。"""
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from module_higgsfield.service.job_lease_service import JobLeaseService
from exceptions.exception import ServiceWarning
from module_higgsfield.service.preparation_diagnostic_service import PreparationDiagnosticService as Service


class PreparationDiagnosticTests(unittest.TestCase):
    def test_classification_is_closed_and_never_returns_exception_text(self):
        self.assertEqual(Service.classify(TimeoutError('secret-key')), 'PREPARATION_TIMEOUT')
        self.assertEqual(Service.classify(RuntimeError('secret-key')), 'PREPARATION_FAILED')
        self.assertEqual(Service.classify(ServiceWarning(message='secret-key', data={'errorCode': 'PROVIDER_BINDING_INVALID'})), 'PROVIDER_BINDING_INVALID')
        for code in ('secret-key', ['PROVIDER_BINDING_INVALID'], None):
            self.assertEqual(Service.classify(ServiceWarning(message='secret-key', data={'errorCode': code})), 'PREPARATION_FAILED')


class PreparationFailureTests(unittest.IsolatedAsyncioTestCase):
    async def test_explicit_rejection_ends_without_submission_even_at_retry_limit(self):
        now = datetime.now(timezone.utc)
        job = SimpleNamespace(kind='video', orchestration_state='1', upstream_state='0', upstream_task_id=None,
                              attempt_count=120, revision=3, event_sequence=7, cancel_state='0', job_id=119, project_id=11)
        db = AsyncMock()
        db.scalar.return_value = None
        with patch.object(JobLeaseService, 'guard', return_value=(job, now)), \
                patch('module_higgsfield.service.preparation_diagnostic_service.PreparationDiagnosticDao.add') as add, \
                patch('module_higgsfield.service.preparation_diagnostic_service.JobEventDao.state') as event:
            await JobLeaseService.release(db, SimpleNamespace(worker='test', revision=3), retry_after_seconds=5,
                                          diagnostic_code='ASSET_REGISTRATION_REJECTED')
            add.assert_awaited_once_with(db, job, now, 'test', 'ASSET_REGISTRATION_REJECTED')
            event.assert_awaited_once()
        self.assertEqual((job.orchestration_state, job.upstream_state, job.finished_time), ('5', '0', now))
        self.assertIsNone(job.next_action_time)
        self.assertIsNone(job.lease_until)
