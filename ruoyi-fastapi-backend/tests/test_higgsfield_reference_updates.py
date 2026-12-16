"""固定引用更新检查的真实数据库权限与只读边界。"""
import os
import unittest
from uuid import uuid4
from sqlalchemy import text
from module_higgsfield.entity.vo.reference_vo import ReferenceUpdatesQuery
from module_higgsfield.entity.vo.asset_vo import AssetCreate
from module_higgsfield.entity.vo.element_vo import ElementCreate, ElementRevisionCreate
from module_higgsfield.service.asset_service import AssetService
from module_higgsfield.service.element_service import ElementService
from module_higgsfield.service.reference_update_service import ReferenceUpdateService
from tests import test_higgsfield_references as fixtures


@unittest.skipUnless(os.getenv('HF_RUN_DB_TESTS') == '1', '需要显式启用隔离数据库测试')
class ReferenceUpdateTests(unittest.IsolatedAsyncioTestCase):
    cleanup_schema = fixtures.ReferenceTests.cleanup_schema
    create = fixtures.ReferenceTests.create
    new_upload = fixtures.ReferenceTests.new_upload
    send_part = fixtures.ReferenceTests.send_part
    ready_upload = fixtures.ReferenceTests.ready_upload
    asyncSetUp = fixtures.ReferenceTests.asyncSetUp

    async def check(self, project_id=None):
        async with self.sessions() as db:
            return await ReferenceUpdateService.check(db, self.owner, ReferenceUpdatesQuery(
                projectId=project_id or self.project_id,
                elementRevisionIds=[self.source['currentRevision']['id']],
            ))

    async def test_current_cross_project_and_deleted(self):
        current = (await self.check())['items'][0]
        self.assertEqual(current['state'], 'current')
        self.assertTrue(current['displayName'])
        hidden = (await self.check(self.target_id))['items'][0]
        self.assertEqual(hidden['state'], 'unavailable')
        self.assertNotIn('candidate', hidden)
        self.assertNotIn('displayName', hidden)
        async with self.sessions() as db:
            await db.execute(text("UPDATE hf_element SET del_flag='2' WHERE element_id=:id"),
                             {'id': int(self.source['element']['id'])})
            await db.commit()
        self.assertEqual((await self.check())['items'][0]['state'], 'unavailable')

    async def test_video_then_image_across_transaction_release(self):
        # 让首个元素走视频检查的事务释放路径，后续图片仍应正确关联。
        upload = await self.ready_upload()
        async with self.sessions() as db:
            asset, _ = await AssetService.bind(db, self.owner, AssetCreate(
                projectId=self.project_id, uploadId=str(upload), name='场景图'), str(uuid4()))
            image, _ = await ElementService.create(db, self.owner, ElementCreate(
                projectId=self.project_id, name='房间', alias='room', category='scene',
                media=[{'assetVersionId': asset['data']['currentVersionId'], 'ordinal': 0, 'isPrimary': True}],
            ), str(uuid4()))
            await db.execute(text("UPDATE hf_asset SET media_type='video' WHERE asset_id=:id"),
                             {'id': int(self.asset['id'])})
            await db.execute(text("UPDATE hf_stored_file SET mime_type='video/mp4' WHERE file_id="
                                  "(SELECT file_id FROM hf_asset_version WHERE version_id=:id)"),
                             {'id': int(self.asset['currentVersionId'])})
            await db.commit()
        elements = [self.source, image['data']]
        async with self.sessions() as db:
            result = await ReferenceUpdateService.check(db, self.owner, ReferenceUpdatesQuery(
                projectId=self.project_id, elementRevisionIds=[e['currentRevision']['id'] for e in elements]))
        self.assertEqual([(i['elementId'], i['state']) for i in result['items']],
                         [(e['element']['id'], 'current') for e in elements])

    async def test_new_revision_is_suggestion_only(self):
        old = self.source['currentRevision']['id']
        async with self.sessions() as db:
            await ElementService.mutate(db, self.owner, int(self.source['element']['id']), 'revisions',
                ElementRevisionCreate(revision=self.source['element']['revision'], description='新修订',
                    media=[{'assetVersionId': self.asset['currentVersionId'], 'ordinal': 0, 'isPrimary': True}]), str(uuid4()))
        result = (await self.check())['items'][0]
        self.assertEqual(result['state'], 'updated')
        self.assertEqual(result['elementRevisionId'], old)
        self.assertNotEqual(result['candidate']['elementRevisionId'], old)
        self.assertEqual(result['candidate']['assetVersionIds'], [self.asset['currentVersionId']])
        self.assertEqual(await self.check(), {'items': [result]})
