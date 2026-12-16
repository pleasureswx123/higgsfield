"""素材回收不丢版本、文件与引用身份；使用隔离 PostgreSQL schema。"""

from tests.migration_fixture import migrate_connection
import os
import unittest
from uuid import uuid4
from sqlalchemy import text
from exceptions.exception import PermissionException, ServiceWarning
from module_higgsfield.entity.vo.asset_vo import AssetAction, AssetCreate, AssetPatch, LibraryQuery
from module_higgsfield.service.asset_lifecycle_service import AssetLifecycleService
from module_higgsfield.service.asset_service import AssetService
from module_higgsfield.entity.vo.folder_vo import TrashPurge
from module_higgsfield.service.trash_service import TrashService
from tests.test_higgsfield_assets import AssetDatabaseTests


@unittest.skipUnless(os.getenv('HF_RUN_DB_TESTS') == '1', '需要显式启用隔离数据库测试')
class AssetLifecycleTests(unittest.IsolatedAsyncioTestCase):
    cleanup_schema = AssetDatabaseTests.cleanup_schema
    create = AssetDatabaseTests.create
    new_upload = AssetDatabaseTests.new_upload
    send_part = AssetDatabaseTests.send_part
    ready_upload = AssetDatabaseTests.ready_upload

    async def asyncSetUp(self):
        await AssetDatabaseTests.asyncSetUp(self)
        async with self.engine.begin() as conn:
            await migrate_connection(
                conn, '20261027_10_asset_lifecycle.py', '20261028_68_comments.py', '20261029_80_comment_collaboration.py'
            )
        upload = await self.ready_upload()
        async with self.sessions() as db:
            result, _ = await AssetService.bind(
                db, self.owner, AssetCreate(projectId=self.project_id, uploadId=str(upload), name='原图'), str(uuid4())
            )
            self.asset = result['data']

    async def mutate(self, action, revision, key=None, **fields):
        payload = AssetPatch(revision=revision, **fields) if action == 'rename' else AssetAction(revision=revision)
        async with self.sessions() as db:
            return await AssetLifecycleService.mutate(
                db, self.owner, int(self.asset['id']), action, payload, key or str(uuid4())
            )

    async def test_rename_recycle_restore_and_replay(self):
        result, _ = await self.mutate('rename', '1', name='新名称')
        self.assertEqual(result['data']['name'], '新名称')
        with self.assertRaises(ServiceWarning):
            await self.mutate('delete', '1')
        key = str(uuid4())
        deleted, _ = await self.mutate('delete', '2', key)
        replay, repeated = await self.mutate('delete', '2', key)
        self.assertTrue(repeated)
        self.assertEqual(deleted, replay)
        async with self.sessions() as db:
            self.assertEqual(
                (await AssetService.library(db, self.owner, int(self.project_id), LibraryQuery())).total, 0
            )
            trash = await AssetLifecycleService.trash(db, self.owner, int(self.project_id), 1, 30)
            self.assertEqual(trash.total, 1)
            self.assertTrue(trash.rows[0]['canRestore'])
            for table in ('hf_stored_file', 'hf_asset_version', 'hf_folder_entry'):
                self.assertEqual(await db.scalar(text(f'SELECT count(*) FROM {table}')), 1)
        restore_key = str(uuid4())
        restored, _ = await self.mutate('restore', '3', restore_key)
        repeated_result, repeated = await self.mutate('restore', '3', restore_key)
        self.assertTrue(repeated)
        self.assertEqual(restored, repeated_result)
        self.assertEqual(restored['data']['currentVersionId'], self.asset['currentVersionId'])
        self.assertEqual(restored['data']['revision'], '4')
        async with self.sessions() as db:
            self.assertEqual(
                (await AssetService.library(db, self.owner, int(self.project_id), LibraryQuery())).total, 1
            )
            self.assertEqual(
                await db.scalar(text("SELECT state FROM hf_recycle_entry WHERE target_kind='asset'")), 'restored'
            )
            self.assertEqual(await db.scalar(text('SELECT revision FROM hf_asset')), 4)
            # 撤销平台访问授权，验证回放仍重新鉴权。
            self.owner.permissions = []
            await db.commit()
        # 已成功的幂等回放仍须重新鉴权，不因持有旧键绕过撤权。
        with self.assertRaises(PermissionException):
            await self.mutate('restore', '3', restore_key)

    async def test_batch_restore_counts_and_replay(self):
        from module_higgsfield.service.folder_service import FolderService

        assets = [self.asset]
        for index in range(2):
            upload = await self.ready_upload()
            async with self.sessions() as db:
                result, _ = await AssetService.bind(db, self.owner, AssetCreate(projectId=self.project_id, uploadId=str(upload), name=f'批量素材{index}'), str(uuid4()))
                assets.append(result['data'])
        for asset in assets:
            self.asset = asset
            await self.mutate('delete', '1')
        for index, asset in enumerate(assets, 1):
            self.asset = asset
            key = str(uuid4())
            result, _ = await self.mutate('restore', '2', key)
            replay, repeated = await self.mutate('restore', '2', key)
            self.assertTrue(repeated)
            self.assertEqual(result, replay)
            async with self.sessions() as db:
                self.assertEqual((await AssetService.library(db, self.owner, int(self.project_id), LibraryQuery())).total, index)
                self.assertEqual((await AssetLifecycleService.trash(db, self.owner, int(self.project_id), 1, 30)).total, 3-index)
                self.assertEqual((await FolderService.asset_counts(db, self.owner, int(self.project_id)))['total'], index)
                self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_asset_version')), 3)

    async def test_purge_snapshot_replay_and_evidence(self):
        await self.mutate('delete', '1')
        project = int(self.project_id)
        async with self.sessions() as db:
            row = (await AssetLifecycleService.trash(db, self.owner, project, 1, 30)).rows[0]
            self.assertFalse(row['generated'])
            self.assertEqual(row['width'], 16)
            detail = await TrashService.detail(db, self.owner, project, int(row['id']))
            self.assertEqual(detail['width'], 16)
            self.assertNotIn('storageKey', detail)
            stale = TrashPurge(entryIds=[row['id'], '9223372036854775807'])
            with self.assertRaises(ServiceWarning):
                await TrashService.purge(db, self.owner, project, stale, str(uuid4()))
            self.assertEqual((await AssetLifecycleService.trash(db, self.owner, project, 1, 30)).total, 1)
            payload, key = TrashPurge(entryIds=[row['id']]), str(uuid4())
            result, _ = await TrashService.purge(db, self.owner, project, payload, key)
            self.assertEqual(result['data']['count'], 1)
            self.assertEqual(await TrashService.purge(db, self.owner, project, payload, key), (result, True))
            self.assertEqual((await AssetLifecycleService.trash(db, self.owner, project, 1, 30)).total, 0)
            self.assertEqual(await db.scalar(text('SELECT state FROM hf_recycle_entry')), 'expired')
            self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_stored_file')), 1)
            with self.assertRaises(ServiceWarning):
                await TrashService.thumbnail(db, self.owner, project, int(row['id']))
            with self.assertRaises(ServiceWarning):
                await TrashService.preview(db, self.owner, project, int(row['id']))
        with self.assertRaises(ServiceWarning):
            await self.mutate('restore', '2')

    async def test_expiry_and_own_scope(self):
        await self.mutate('delete', '1')
        async with self.sessions() as db:
            await db.execute(
                text(
                    "UPDATE hf_recycle_entry SET deleted_time=now()-interval '32 days',restore_until=now()-interval '2 days' WHERE target_kind='asset'"
                )
            )
            await db.commit()
        with self.assertRaises(ServiceWarning):
            await self.mutate('restore', '2')
        async with self.sessions() as db:
            await db.execute(text('UPDATE hf_asset SET create_user_id=9999'))
            await db.execute(text("UPDATE hf_project_member SET role_id=(SELECT role_id FROM hf_project_role WHERE code='producer') WHERE user_id=1"))
            await db.execute(text("UPDATE hf_project_role_permission SET data_scope='own' WHERE permission_code='asset:remove'"))
            await db.commit()
        async with self.sessions() as db:
            self.assertEqual((await AssetLifecycleService.trash(db, self.owner, int(self.project_id), 1, 1)).total, 0)
            entry_id = await db.scalar(text('SELECT recycle_id FROM hf_recycle_entry'))
            with self.assertRaises(PermissionException):
                await TrashService.preview(db, self.owner, int(self.project_id), entry_id)
            with self.assertRaises(PermissionException):
                await TrashService.purge(db, self.owner, int(self.project_id), TrashPurge(entryIds=[str(entry_id)]), str(uuid4()))
        with self.assertRaises(PermissionException):
            await self.mutate('restore', '2')

    async def test_missing_original_folder_does_not_partially_restore(self):
        from module_higgsfield.service.folder_service import FolderService
        from module_higgsfield.entity.vo.folder_vo import FolderCreate

        async with self.sessions() as db:
            folder, _ = await FolderService.mutate(
                db,
                self.owner,
                'create',
                FolderCreate(name='原目录', folderKind='media').model_dump(by_alias=True),
                str(uuid4()),
                project_id=int(self.project_id),
            )
            folder_id = folder['data']['id']
        async with self.sessions() as db:
            await db.execute(text('UPDATE hf_folder_entry SET folder_id=:id'), {'id': int(folder_id)})
            await db.commit()
        await self.mutate('delete', '1')
        async with self.sessions() as db:
            await db.execute(text("UPDATE hf_folder SET del_flag='2' WHERE folder_id=:id"), {'id': int(folder_id)})
            await db.commit()
        with self.assertRaises(ServiceWarning):
            await self.mutate('restore', '2')
        async with self.sessions() as db:
            self.assertEqual(await db.scalar(text('SELECT del_flag FROM hf_asset')), '2')
            self.assertEqual(await db.scalar(text('SELECT state FROM hf_recycle_entry')), 'active')
