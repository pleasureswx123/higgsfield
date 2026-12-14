"""验证停用制作端财务入口及旧授权隔离。"""
import unittest
from types import SimpleNamespace
from exceptions.exception import PermissionException
from module_higgsfield.service.usage_summary_service import UsageSummaryService
from module_higgsfield.service.task_billing_read_service import TaskBillingReadService
from module_higgsfield.service.admin_scope_service import AdminScopeService

class FinanceBoundaryTests(unittest.IsolatedAsyncioTestCase):
    async def test_h3_history_reads_only_matching_usage_without_repricing(self):
        from decimal import Decimal
        from unittest.mock import AsyncMock, patch
        from module_higgsfield.dao.billing_dao import BillingDao
        from module_higgsfield.dao.budget_reservation_dao import BudgetReservationDao

        job = SimpleNamespace(job_id=46, upstream_task_id='h3', actor_id=1, billing_state='1', input_snapshot={})
        user = SimpleNamespace(permissions=['project:usage:read'], user=SimpleNamespace(user_id=1))
        event = SimpleNamespace(event_id=2, currency='USD', amount=Decimal('1.04'), state='1', usage_record_id=48)
        usage = SimpleNamespace(subject_id=40, call_id=255, output_seconds=Decimal(8),
                                parser_version='videoplus-h3-usage-v1', raw_usage={'total_seconds': 8})
        counts = dict(total_seconds=8, input_seconds=4, output_seconds=4,
                      total_tokens=416624, prompt_tokens=208312, completion_tokens=208312)
        task = dict(id='h3', status='succeeded', usage=counts)
        exchanges = {'poll': {'httpStatus': 200, 'response': {'task': task}}}
        with (
            patch.object(BudgetReservationDao, 'billing_facts', AsyncMock(return_value=[(40, event)])),
            patch.object(BillingDao, 'adopted_usage', AsyncMock(return_value=usage)),
            patch.object(BillingDao, 'adjustment_total', AsyncMock(return_value=Decimal(0))),
            patch.object(BillingDao, 'lines', AsyncMock(return_value=[])),
            patch.object(BillingDao, 'video_poll_exchanges', AsyncMock(return_value=exchanges)) as read,
        ):
            result = (await TaskBillingReadService.detail(None, job, user, 'member'))['billing']
            read.assert_awaited_once_with(None, 46, 255)
            self.assertEqual(result['totalTokens'], '416624')
            self.assertEqual(result['platform']['amount'], '1.04')
            item = result['usage']['subjects'][0]
            self.assertEqual((item['inputTokens'], item['outputTokens']), ('208312', '208312'))
            self.assertEqual((item['inputSeconds'], item['generatedSeconds'], item['outputSeconds']), ('4', '4', '8'))
            self.assertEqual(usage.raw_usage, {'total_seconds': 8})
            for change in ({'id': 'other'}, {'status': 'running'}, {'usage': {**counts, 'total_seconds': 9}},
                           {'usage': {'total_seconds': 8, 'total_tokens': True, 'input_seconds': -1}}):
                exchanges['poll']['response']['task'] = {**task, **change}
                self.assertEqual(await TaskBillingReadService.h3_counts(None, job, usage), {'total_seconds': '8'})
            usage.raw_usage = {**counts, 'input_seconds': 0, 'prompt_tokens': 0, 'total_tokens': 208312}
            read.reset_mock()
            result = (await TaskBillingReadService.detail(None, job, user, 'member'))['billing']
            self.assertEqual(result['usage']['subjects'][0]['inputSeconds'], '0')
            self.assertEqual(result['totalTokens'], '208312')
            read.assert_not_awaited()

    async def test_legacy_summaries_denied(self):
        with self.assertRaises(PermissionException):
            await UsageSummaryService.personal_summary(None, None, None)
        with self.assertRaises(PermissionException):
            await UsageSummaryService.project_summary(None, None, 1, None)

    async def test_task_amount_hidden_even_with_old_permission(self):
        self.assertEqual(await TaskBillingReadService.read(None, None, {'project:usage:read'}), {'billingVisibility': 'hidden'})

    async def test_project_permissions_do_not_grant_finance(self):
        with self.assertRaises(PermissionException):
            await AdminScopeService.context(None, SimpleNamespace(permissions=['project:read', 'project:usage:read']), 'billing:read')

    async def test_detail_only_matches_locked_platform_tiers(self):
        from decimal import Decimal
        from unittest.mock import AsyncMock, patch
        from module_higgsfield.dao.billing_dao import BillingDao
        from module_higgsfield.dao.budget_reservation_dao import BudgetReservationDao

        rule = dict(id='7', itemCode='input_images', formulaTemplate='tiered',
                    quantityFrom='5', quantityTo=None, freeReason='内部备注')
        prices = {'platform': {'priceVersionId': '54', 'items': [rule]},
                  'procurement': {'items': [{**rule, 'quantityFrom': '99'}]}}
        job = SimpleNamespace(job_id=46, actor_id=1, billing_state='1', input_snapshot={'prices': prices})
        user = SimpleNamespace(permissions=['project:usage:read'], user=SimpleNamespace(user_id=1))
        event = SimpleNamespace(event_id=2, price_version_id=54, currency='USD',
                                amount=Decimal('0.04'), state='1', usage_record_id=None)
        line = SimpleNamespace(line_item_id=3, calculation_snapshot={'itemCode': 'input_images'},
                               rule_item_id=7, quantity=Decimal(1), unit_quantity=Decimal(1),
                               unit_price=Decimal('0.04'), amount=event.amount)
        with (
            patch.object(BudgetReservationDao, 'billing_facts', AsyncMock(return_value=[(40, event)])),
            patch.object(BillingDao, 'evidence', AsyncMock(return_value=[])),
            patch.object(BillingDao, 'adjustment_total', AsyncMock(return_value=Decimal(0))),
            patch.object(BillingDao, 'lines', AsyncMock(return_value=[line])),
        ):
            result = await TaskBillingReadService.detail(None, job, user, 'member')
            detail = result['billing']['lines'][0]
            self.assertEqual(detail['quantityFrom'], '5')
            self.assertIsNone(detail['quantityTo'])
            self.assertNotIn('freeReason', detail)
            event.price_version_id = 55
            result = await TaskBillingReadService.detail(None, job, user, 'member')
            self.assertNotIn('quantityFrom', result['billing']['lines'][0])
            user.permissions = ['project:read', 'generation:read']
            own = await TaskBillingReadService.detail(None, job, user, 'member')
            self.assertEqual(own['billing'], result['billing'])
            user.user.user_id = 2
            self.assertEqual(await TaskBillingReadService.detail(None, job, user, 'owner'),
                             {'billingVisibility': 'hidden'})
            user.permissions.append('project:usage:read')
            self.assertEqual(await TaskBillingReadService.detail(None, job, user, 'member'),
                             {'billingVisibility': 'hidden'})
            self.assertEqual((await TaskBillingReadService.detail(None, job, user, 'owner'))['billing'], result['billing'])
