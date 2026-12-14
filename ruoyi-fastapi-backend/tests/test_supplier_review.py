"""仅使用隔离测试数据验证未知提交的人工核查与重复提醒。"""
import os
import unittest
from copy import deepcopy
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

from pydantic import ValidationError
from sqlalchemy import text

from exceptions.exception import ServiceWarning
from module_higgsfield.entity.vo.incident_action_vo import IncidentAction
from module_higgsfield.service.generation_duplicate_service import generation_content
from module_higgsfield.service.incident_read_service import IncidentReadService
from module_higgsfield.service.incident_supplier_service import IncidentSupplierService, supplier_summary
from tests import test_higgsfield_incident_requery as fixtures


def review(**values):
    return IncidentAction(revision='1', action='supplier_review', reason='供应商核查中', evidenceRef='ticket:100',
                          review={'acceptance': 'unknown', 'charge': 'unknown', 'outcome': 'unknown', **values})


class ReviewRules(unittest.TestCase):
    def test_copy_whitelist(self):
        request = {'url': 'https://secret/gw/v1/content/models/image/edits?secret', 'headers': {'Authorization': 'secret'},
                   'body': {'model': 'mm-imagen2', 'prompt': 'secret', 'size': '2048x1152', 'images': ['secret']}}
        call = SimpleNamespace(operation='image', started_time=datetime.now(timezone.utc), http_status=504,
                               request_metadata={'exchanges': {'one': {'request': request, 'response': 'secret',
                               'requestSentAt': '2026-12-02T08:24:47.551918+00:00', 'requestBodySha256': 'f' * 64}}})
        summary = supplier_summary(call)
        self.assertNotIn('secret', summary)
        self.assertNotIn('f' * 17, summary)
        for fact in ('16:24:47.551', 'mm-imagen2', '2048x1152', 'HTTP 504', '输入图片 1 张', '/image/edits'):
            self.assertIn(fact, summary)

    def test_validation(self):
        review(charge='refunded', amount='0.000123', refund='0.0001')
        for bad in [dict(charge='free', amount='3'), dict(charge='charged'), dict(acceptance='rejected', outcome='lost'),
                    dict(charge='refunded', amount='0.01', refund='0.02'), dict(supplierRequestId='sk-12345678901234')]:
            with self.assertRaises(ValidationError):
                review(**bad)

    def test_effective_input(self):
        snapshot = {'parameters': {'duration': 5}, 'compiled': {'promptParagraphs': [[{'text': '示例'}]],
                    'media': [{'mediaRole': 'reference_image', 'assetVersionId': '5'},
                              {'mediaRole': 'reference_image', 'assetVersionId': '6'}]}}
        other = deepcopy(snapshot)
        other.update(folderId='74', draftRevision='8', sourceJobId='9')
        self.assertEqual(generation_content(snapshot), generation_content(other))
        other['compiled']['media'].reverse()
        self.assertNotEqual(generation_content(snapshot), generation_content(other))
        self.assertNotEqual(generation_content(snapshot), generation_content(dict(snapshot, parameters={'duration': 6})))
        self.assertNotEqual(generation_content(snapshot), generation_content(dict(snapshot, videoStage='sample')))


@unittest.skipUnless(os.getenv('HF_RUN_DB_TESTS') == '1', '需要隔离数据库')
class ReviewDatabase(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixtures.IncidentRequeryTests.asyncSetUp
    cleanup_schema = fixtures.IncidentRequeryTests.cleanup_schema
    create = fixtures.IncidentRequeryTests.create
    scope = fixtures.IncidentRequeryTests.scope
    job = fixtures.IncidentRequeryTests.job
    call = fixtures.IncidentRequeryTests.call

    async def test_scope_replay_append(self):
        async with self.engine.begin() as conn:
            await conn.execute(text("UPDATE hf_provider_call SET operation='image' WHERE job_id=:id"), {'id': self.job_id})
        key = str(uuid4())
        async with self.sessions() as db:
            with self.assertRaises(ServiceWarning):
                await IncidentSupplierService.record(db, self.actor, self.job_id, review(), key)
        await self.scope('4')
        async with self.sessions() as db:
            statement = text('SELECT to_jsonb(j) FROM hf_creation_job j WHERE job_id=:id')
            before = await db.scalar(statement, {'id': self.job_id})
            for request_id, expected in [(key, False), (key, True), (str(uuid4()), False)]:
                _, replay = await IncidentSupplierService.record(db, self.actor, self.job_id, review(), request_id)
                self.assertEqual(replay, expected)
            detail = await IncidentReadService.detail(db, self.actor, self.job_id)
            self.assertEqual(len(detail['supplierReviews']), 2)
            self.assertNotIn('secret', detail['supplierSummary'])
            self.assertEqual(before, await db.scalar(statement, {'id': self.job_id}))
            self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_provider_call')), 2)
            self.actor.permissions.remove('operations:recover')
            limited = await IncidentReadService.detail(db, self.actor, self.job_id)
            self.assertNotIn('supplierReviews', limited)
