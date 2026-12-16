"""受理事务使用受控准备结果，验证真实任务、预算及消息原子性。"""

import os
import unittest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from sqlalchemy import text

from exceptions.exception import ServiceWarning
from module_higgsfield.dao.job_event_dao import JobEventDao
from module_higgsfield.entity.vo.generation_input_vo import GenerationInput
from module_higgsfield.entity.vo.generation_policy_vo import GenerationPolicy
from module_higgsfield.service.estimate_token_service import EstimateTokenService
from module_higgsfield.service.generation_accept_service import GenerationAcceptService
from module_higgsfield.service.generation_preparation_service import GenerationPreparationService
from module_higgsfield.service.generation_validation_service import GenerationValidationService
from tests import test_higgsfield_generation_cancel as cancel


@unittest.skipUnless(os.getenv('HF_RUN_DB_TESTS') == '1', '需要显式启用隔离数据库测试')
class GenerationAcceptTests(unittest.IsolatedAsyncioTestCase):
    cleanup_schema = cancel.GenerationCancelTests.cleanup_schema
    migrate = cancel.GenerationCancelTests.migrate
    job = cancel.GenerationCancelTests.job
    output = cancel.GenerationCancelTests.output
    create = cancel.GenerationCancelTests.create

    async def asyncSetUp(self) -> None:
        await cancel.GenerationCancelTests.asyncSetUp(self)
        self.owner.user.dept = None
        self.owner.user.dept_id = None
        async with self.sessions() as db:
            self.project_id = await db.scalar(text('SELECT project_id FROM hf_creation_job LIMIT 1'))
            await db.execute(
                text(
                    "INSERT INTO hf_project_role_permission(role_id,permission_code,data_scope,create_time,update_time) SELECT role_id,'generation:create','project',NOW(),NOW() FROM hf_project_role WHERE code='owner' ON CONFLICT DO NOTHING"
                )
            )
            await db.execute(
                text(
                    "INSERT INTO hf_budget(project_id,purpose,currency,cycle_kind,business_timezone,create_time,update_time) VALUES(:p,'platform','CNY','total','Asia/Shanghai',NOW(),NOW())"
                ),
                {'p': self.project_id},
            )
            await db.commit()
        self.payload = GenerationInput(
            projectId=str(self.project_id),
            kind='image',
            modelVersionId='1',
            prompt={'content': []},
            parameters={},
            references=[],
        )
        self.prepared = {
            'modelVersionId': '1',
            'modelVariantId': '1',
            'acceptedAt': datetime.now(timezone.utc),
            'route': {'credentialVersionId': '1'},
            'prices': {'platform': {'priceVersionId': '1'}, 'procurement': {'priceVersionId': '2'}},
            'estimate': {
                'estimates': {
                    'platform': {'currency': 'CNY', 'total': '20'},
                    'procurement': {'currency': 'USD', 'total': '5'},
                }
            },
            'inputSnapshot': {
                'prompt': {'content': []},
                'parameters': {},
                'references': [],
                'compiled': {'media': [], 'sources': []},
            },
        }

    async def accept(self, key: str) -> tuple:
        async with self.sessions() as db:
            db.autoflush = False
            with patch.object(GenerationPreparationService, 'prepare', AsyncMock(return_value=self.prepared)):
                return await GenerationAcceptService.accept(
                    db,
                    self.owner,
                    self.payload,
                    key,
                    currencies={'platform': 'CNY', 'procurement': 'USD'},
                    missing_budget_policy='reject',
                )

    async def test_reference_rejection_before_accept_and_replay(self):
        from module_higgsfield.service.reference_preparation_service import ReferencePreparationService
        from module_higgsfield.entity.vo.reference_vo import Reference

        self.payload.references = [Reference(referenceKey='1', assetVersionId='12', mediaRole='reference_image', ordinal=0)]
        key = str(uuid4())
        with patch.object(ReferencePreparationService, 'prepare') as check:
            check.return_value = [dict(ordinal=0, assetVersionId='12', state='failed')]
            with self.assertRaises(ServiceWarning):
                await self.accept(key)
            check.return_value = [dict(ordinal=0, assetVersionId='12', state='ready')]
            receipt, replay = await self.accept(key)
            self.assertFalse(replay)
            check.return_value = []
            again, replay = await self.accept(key)
            self.assertTrue(replay)
            self.assertEqual(again['data']['id'], receipt['data']['id'])
            self.assertEqual(check.await_count, 2)

    async def test_duplicate_unknown_needs_specific_confirmation(self):
        self.prepared['inputSnapshot']['compiled']['promptParagraphs'] = [[{'type': 'text', 'text': '重复核查'}]]
        first, _ = await self.accept(str(uuid4()))
        job_id = first['data']['id']
        async with self.sessions() as db:
            await db.execute(text("UPDATE hf_creation_job SET orchestration_state='3' WHERE job_id=:job"),
                             {'job': int(job_id)})
            await db.commit()
        self.payload = self.payload.model_copy(update={'folder_id': '99'})
        with self.assertRaises(ServiceWarning) as caught:
            await self.accept(str(uuid4()))
        self.assertEqual(caught.exception.data['errorCode'], 'GENERATION_DUPLICATE_UNKNOWN')
        self.payload = self.payload.model_copy(update={'confirmed_unknown_job_id': str(job_id)})
        key = str(uuid4())
        second, _ = await self.accept(key)
        self.assertNotEqual(second['data']['id'], job_id)
        self.assertTrue((await self.accept(key))[1])

    async def test_permanent_replay_without_estimate_reservation(self) -> None:
        key = str(uuid4())
        first = await self.accept(key)
        again = await self.accept(key)
        self.assertTrue(again[1])
        self.assertEqual(first[0]['data'], again[0]['data'])
        async with self.sessions() as db:
            snapshot = await db.scalar(text('SELECT input_snapshot FROM hf_creation_job WHERE job_id=:id'),
                {'id': int(first[0]['data']['id'])})
            self.assertEqual(snapshot['billingMode'], 'actual_usage')
            self.assertEqual(snapshot['budgetReservations'], [])
            await db.execute(text("DELETE FROM hf_api_idempotency_record WHERE normalized_path='/generations'"))
            await db.commit()
        replay = await self.accept(key)
        self.assertEqual(first[0]['data'], replay[0]['data'])
        async with self.sessions() as db:
            self.assertEqual(
                await db.scalar(text('SELECT reserved_amount FROM hf_budget_period WHERE period_id=1')), 60
            )
            self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_task_event')), 1)
            self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_outbox_event')), 1)

    async def test_target_snapshot_persists_and_key_cannot_change_target(self) -> None:
        self.payload = self.payload.model_copy(update={'target_element_id': '9007199254740993'})
        self.prepared['inputSnapshot']['targetElementId'] = '9007199254740993'
        key = str(uuid4())
        first = await self.accept(key)
        async with self.sessions() as db:
            snapshot = await db.scalar(text('SELECT input_snapshot FROM hf_creation_job WHERE job_id=:id'),
                {'id': int(first[0]['data']['id'])})
            self.assertEqual(snapshot['targetElementId'], '9007199254740993')
            self.assertNotIn('targetElementId', snapshot['compiled'])
        self.payload = self.payload.model_copy(update={'target_element_id': '2'})
        with self.assertRaises(ServiceWarning):
            await self.accept(key)

    async def test_event_failure_rolls_back_without_budget_writes(self) -> None:
        with (
            patch.object(JobEventDao, 'state', AsyncMock(side_effect=RuntimeError('事件故障'))),
            self.assertRaises(RuntimeError),
        ):
            await self.accept(str(uuid4()))
        async with self.sessions() as db:
            self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_creation_job')), 1)
            self.assertEqual(
                await db.scalar(text('SELECT reserved_amount FROM hf_budget_period WHERE period_id=1')), 60
            )
            self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_budget_ledger_entry')), 0)
            self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_task_event')), 0)

    async def test_preflight_does_not_reserve_and_hides_prices(self) -> None:
        policy = GenerationPolicy(platformCurrency='CNY', procurementCurrency='USD', missingBudgetPolicy='reject')
        tokens = EstimateTokenService(b'test-only-estimate-key-32-bytes!!!')
        async with self.sessions() as db:
            with patch.object(GenerationPreparationService, 'prepare', AsyncMock(return_value=self.prepared)):
                result = await GenerationValidationService.validate(db, self.owner, self.payload, policy, tokens)
            self.assertTrue(result['valid'])
            self.assertEqual(result['estimateVisibility'], 'hidden')
            self.assertNotIn('estimate', result)
            self.assertNotIn('priceVersionId', result)
            self.assertFalse(db.in_transaction())

            self.assertEqual(
                await db.scalar(text('SELECT reserved_amount FROM hf_budget_period WHERE period_id=1')), 60
            )
            self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_creation_job')), 1)
            await db.rollback()
            issue = ServiceWarning(message='路由未就绪', data={'errorCode': 'ROUTE_UNAVAILABLE'})
            with patch.object(GenerationPreparationService, 'prepare', AsyncMock(side_effect=issue)):
                rejected = await GenerationValidationService.validate(db, self.owner, self.payload, policy, tokens)
            self.assertFalse(rejected['valid'])
            self.assertEqual(rejected['issues'][0]['code'], 'ROUTE_UNAVAILABLE')
            self.assertNotIn('estimateToken', rejected)
            self.assertFalse(db.in_transaction())

    async def test_preflight_keeps_estimate_hidden_with_and_without_usage_permissions(self):
        policy = GenerationPolicy(platformCurrency='CNY', procurementCurrency='USD', missingBudgetPolicy='reject')
        tokens = EstimateTokenService(b'test-only-estimate-key-32-bytes!!!')
        self.prepared['estimate']['estimates']['platform']['priceVersionId'] = '1'
        async with self.sessions() as db:
            await db.execute(
                text(
                    "INSERT INTO hf_project_role_permission(role_id,permission_code,data_scope) SELECT role_id,'project:usage:read','project' FROM hf_project_role WHERE code='owner' ON CONFLICT DO NOTHING"
                )
            )
            await db.commit()
            with patch.object(GenerationPreparationService, 'prepare', AsyncMock(return_value=self.prepared)):
                with_usage_permission = await GenerationValidationService.validate(db, self.owner, self.payload, policy, tokens)
            self.assertEqual(with_usage_permission['estimateVisibility'], 'hidden')
            self.assertNotIn('estimate', with_usage_permission)
            self.assertNotIn('procurement', str(with_usage_permission))
            self.owner.permissions = ['project:read', 'generation:create', 'billing:read']
            with patch.object(GenerationPreparationService, 'prepare', AsyncMock(return_value=self.prepared)):
                hidden = await GenerationValidationService.validate(db, self.owner, self.payload, policy, tokens)
            self.assertEqual(hidden['estimateVisibility'], 'hidden')
            self.assertNotIn('estimate', hidden)
            self.owner.permissions = ['project:read', 'generation:create', 'project:usage:read']
            await db.execute(text("DELETE FROM hf_project_role_permission WHERE permission_code='project:usage:read'"))
            await db.commit()
            with patch.object(GenerationPreparationService, 'prepare', AsyncMock(return_value=self.prepared)):
                revoked = await GenerationValidationService.validate(db, self.owner, self.payload, policy, tokens)
            self.assertEqual(revoked['estimateVisibility'], 'hidden')
            self.assertNotIn('estimate', revoked)
