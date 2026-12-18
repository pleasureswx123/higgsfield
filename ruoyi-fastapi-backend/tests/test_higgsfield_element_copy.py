"""跨项目复制双向授权与固定来源证据。"""

import asyncio
import os
from itertools import permutations
import unittest
from uuid import uuid4
from unittest.mock import AsyncMock, patch
from tests.migration_fixture import apply_migrations
from module_higgsfield.service.folder_service import FolderService
from module_higgsfield.entity.vo.folder_vo import FolderCreate
from sqlalchemy import text
from exceptions.exception import PermissionException, ServiceWarning
from module_higgsfield.dao.asset_dao import AssetDao
from module_higgsfield.dao.element_dao import ElementDao
from module_higgsfield.dao.folder_dao import FolderDao
from module_higgsfield.entity.vo.element_vo import ElementCreate, ElementCopy, ElementSave, PropertyDefinitionCreate
from module_higgsfield.entity.vo.asset_vo import AssetCreate, AssetVersionCreate, LibraryMove
from module_higgsfield.service.asset_service import AssetService
from module_higgsfield.service.element_service import ElementService
from module_higgsfield.service.element_copy_service import ElementCopyService
from tests import test_higgsfield_element_service as service_tests
from tests import test_higgsfield_assets as asset_tests


@unittest.skipUnless(os.getenv('HF_RUN_DB_TESTS') == '1', '需要显式启用独立 schema 数据库测试')
class ElementCopyTests(unittest.IsolatedAsyncioTestCase):
    cleanup_schema = service_tests.ElementServiceTests.cleanup_schema
    create = service_tests.ElementServiceTests.create
    new_upload = asset_tests.AssetDatabaseTests.new_upload
    send_part = asset_tests.AssetDatabaseTests.send_part
    ready_upload = asset_tests.AssetDatabaseTests.ready_upload

    async def asyncSetUp(self):
        await service_tests.ElementServiceTests.asyncSetUp(self)
        await apply_migrations(self.engine, '20261027_09_content_copy.py', '20261027_16_audit.py')
        target, _ = await self.create(name='目标项目')
        self.target_id = target['data']['id']
        upload_id = await self.ready_upload()
        async with self.sessions() as db:
            asset, _ = await AssetService.bind(
                db,
                self.owner,
                AssetCreate(projectId=self.project_id, uploadId=str(upload_id), name='原图'),
                str(uuid4()),
            )
            self.asset = asset['data']
        async with self.sessions() as db:
            element, _ = await ElementService.create(
                db,
                self.owner,
                ElementCreate(
                    projectId=self.project_id,
                    name='原角色',
                    isFictionalPerson=True,
                    alias='hero',
                    category='character',
                    media=[{'assetVersionId': self.asset['currentVersionId'], 'ordinal': 0, 'isPrimary': True}],
                ),
                str(uuid4()),
            )
            self.source = element['data']
            self.asset.update(self.source['primaryAssetPortrait'])

    async def prepare_tree(self, db):
        parent = None
        for name in ('素材树', '子目录'):
            result, _ = await FolderService.mutate(
                db, self.owner, 'create', FolderCreate(name=name, parentId=parent, folderKind='media').model_dump(by_alias=True),
                str(uuid4()), project_id=int(self.project_id))
            if not parent:
                self.root = int(result['data']['id'])
            parent = result['data']['id']
        entry = await AssetDao.asset_entry(db, int(self.asset['id']))
        await AssetService.move(db, self.owner, int(self.project_id), LibraryMove(
            entryId=str(entry.entry_id), revision=str(entry.revision), folderId=parent), str(uuid4()))

    async def copy_tree(self, db):
        return await FolderService.mutate(db, self.owner, 'copy', {
            'targetProjectId': self.target_id, 'revision': '1', 'targetParentId': None,
        }, str(uuid4()), folder_id=self.root)

    async def copy_character(self, db):
        result, _ = await ElementCopyService.copy(
            db, self.owner, int(self.source['element']['id']), self.payload(), str(uuid4()))
        media = await ElementDao.revision_media(db, int(result['data']['currentRevisionId']))
        version = await AssetDao.version(db, media[0].asset_version_id)
        return version.asset_id

    async def test_element_first_files_automatic_media_into_nested_copy(self):
        upload = await self.ready_upload()
        async with self.sessions() as db:
            await self.prepare_tree(db)
            asset_id = await self.copy_character(db)
            # 同名、同文件但没有复制来源关系的另一条素材仍应独立复制。
            source_entry = await AssetDao.asset_entry(db, int(self.asset['id']))
            await AssetService.bind(db, self.owner, AssetCreate(
                projectId=self.project_id, uploadId=str(upload), name='原图', folderId=str(source_entry.folder_id)
            ), str(uuid4()))
            preview = await FolderService.check_transfer(db, self.owner, self.root, int(self.target_id), False)
            self.assertEqual(preview['relocateCount'], 1)
            self.assertIsNone((await AssetDao.asset_entry(db, asset_id)).folder_id)
            result, _ = await self.copy_tree(db)
            entry = await AssetDao.asset_entry(db, asset_id)
            self.assertEqual((await FolderDao.get(db, entry.folder_id)).parent_id, int(result['data']['id']))
            self.assertEqual(entry.revision, 2)
            self.assertEqual(await db.scalar(text(
                'SELECT count(*) FROM hf_folder_entry WHERE folder_id=:id'
            ), {'id': entry.folder_id}), 2)
            await self.assert_linked(db, 2)

    async def test_folder_first_keeps_asset_when_copying_element_and_folder_again(self):
        async with self.sessions() as db:
            await self.prepare_tree(db)
            await self.copy_tree(db)
            asset_id = await self.copy_character(db)
            original = (await AssetDao.asset_entry(db, asset_id)).folder_id
            self.assertIsNotNone(original)
            await self.copy_tree(db)
            self.assertEqual((await AssetDao.asset_entry(db, asset_id)).folder_id, original)
            await self.assert_linked(db)

    async def test_folder_reuse_rechecks_target_permissions_and_rolls_back(self):
        from module_higgsfield.service.project_workspace_service import WorkspaceService
        authorize = WorkspaceService.authorize
        target = int(self.target_id)
        async with self.sessions() as db:
            await self.prepare_tree(db)
            asset_id = await self.copy_character(db)
            await FolderService.check_transfer(db, self.owner, self.root, target, False)
            for denied in ('asset:read', 'asset:reference', 'asset:edit'):
                async def restricted(db, user, project, permission, **kwargs):
                    if project == target and permission == denied:
                        raise PermissionException(message='目标权限已撤回')
                    return await authorize(db, user, project, permission, **kwargs)

                with patch.object(WorkspaceService, 'authorize', side_effect=restricted):
                    with self.assertRaises(PermissionException):
                        await FolderService.check_transfer(db, self.owner, self.root, target, False)
                    with self.assertRaises(PermissionException):
                        await self.copy_tree(db)
                self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_folder')), 2)
                self.assertIsNone((await AssetDao.asset_entry(db, asset_id)).folder_id)
                await self.assert_linked(db)

    async def test_explicit_root_copy_is_not_automatic(self):
        async with self.sessions() as db:
            await self.prepare_tree(db)
            await self.move_source_asset(db, copy=True)
            asset_id = await self.copy_character(db)
            await self.copy_tree(db)
            self.assertIsNone((await AssetDao.asset_entry(db, asset_id)).folder_id)
            await self.assert_linked(db)

    async def test_return_to_root_preserves_user_placement(self):
        async with self.sessions() as db:
            await self.prepare_tree(db)
            asset_id = await self.copy_character(db)
            result, _ = await FolderService.mutate(db, self.owner, 'create',
                FolderCreate(name='用户目录', folderKind='media').model_dump(by_alias=True),
                str(uuid4()), project_id=int(self.target_id))
            for dest in (result['data']['id'], None):
                entry = await AssetDao.asset_entry(db, asset_id)
                await AssetService.move(db, self.owner, int(self.target_id), LibraryMove(
                    entryId=str(entry.entry_id), revision=str(entry.revision), folderId=dest), str(uuid4()))
                preview = await FolderService.check_transfer(db, self.owner, self.root, int(self.target_id), False)
                self.assertEqual(preview['keepCount'], 1)
                await self.copy_tree(db)
                self.assertEqual((await AssetDao.asset_entry(db, asset_id)).folder_id, int(dest) if dest else None)
                await self.assert_linked(db)

    async def test_tree_cross_project_permissions_and_rollback(self):
        from module_higgsfield.entity.vo.project_workspace_vo import ProjectPermissionUpdate
        from module_higgsfield.entity.vo.project_vo import ProjectQuery
        from module_higgsfield.service.project_permission_service import ProjectPermissionService
        from module_higgsfield.service.project_service import ProjectService

        await apply_migrations(self.engine, '20261218_111_element_copy.py')
        project, target = int(self.project_id), int(self.target_id)
        async with self.sessions() as db:
            async def folder(name, parent=None, kind='media'):
                item, _ = await FolderService.mutate(
                    db, self.owner, 'create', FolderCreate(name=name, parentId=parent, folderKind=kind).model_dump(by_alias=True),
                    str(uuid4()), project_id=project)
                return item['data']['id']

            async def transfer(source, action, dest=target, key=None):
                payload = {'targetProjectId': str(dest), 'revision': '1',
                           'parentId' if action == 'move' else 'targetParentId': None}
                return await FolderService.mutate(db, self.owner, action, payload, key or str(uuid4()), folder_id=int(source))

            async def switches(pid, rev, copy, move):
                await ProjectPermissionService.save(db, self.owner, pid, ProjectPermissionUpdate(
                    revision=str(rev), overrides={}, allowCrossCopy=copy, allowCrossMove=move), str(uuid4()))

            root = await folder('素材树')
            child = await folder('子目录', root)
            element_folder = await folder('角色', kind='element')
            await db.execute(text('UPDATE hf_folder_entry SET folder_id=:id'), {'id': int(child)})
            await db.execute(text('UPDATE hf_element SET folder_id=:id'), {'id': int(element_folder)})
            await db.commit()
            await FolderService.check_transfer(db, self.owner, int(element_folder), target, False)
            self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_content_copy')), 0)
            await switches(project, 0, False, True)
            with self.assertRaises(PermissionException):
                await transfer(root, 'copy')
            with self.assertRaises(PermissionException):
                await ElementCopyService.copy(db, self.owner, int(self.source['element']['id']), self.payload(), str(uuid4()))
            local, _ = await transfer(root, 'copy', project)
            self.assertEqual(local['data']['name'], '素材树_2')
            await switches(project, 1, True, True)
            await switches(target, 0, True, False)
            query = ProjectQuery(transferAction='move', transferSource=str(project), transferKind='media')
            options = await ProjectService.list_projects(db, self.owner, query)
            self.assertNotIn(str(target), [item.id for item in options.rows])
            copy_query = ProjectQuery(transferAction='copy', transferSource=str(project), transferKind='media')
            copy_options = await ProjectService.list_projects(db, self.owner, copy_query)
            self.assertIn(str(target), [item.id for item in copy_options.rows])
            with self.assertRaises(PermissionException):
                await transfer(root, 'move')
            key = str(uuid4())
            copied, _ = await transfer(element_folder, 'copy', key=key)
            self.assertEqual(copied['data']['projectId'], str(target))
            _, replay = await transfer(element_folder, 'copy', key=key)
            self.assertTrue(replay)
            self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_content_copy')), 2)
            await switches(target, 1, True, True)
            await db.execute(text("UPDATE hf_project_member SET role_id=(SELECT role_id FROM hf_project_role WHERE code='producer') WHERE project_id=:pid"), {'pid': project})
            await db.execute(text("UPDATE hf_asset SET create_user_id=2 WHERE asset_id=:id"), {'id': int(self.asset['id'])})
            await db.execute(text("""INSERT INTO hf_project_role_permission(role_id,permission_code,data_scope)
                SELECT role_id, perm, 'project' FROM hf_project_role
                CROSS JOIN unnest(ARRAY['asset:edit','asset:read','asset:remove','asset:reference','folder:write']) AS perm
                WHERE code='producer' ON CONFLICT DO NOTHING"""))
            await db.commit()
            count = await db.scalar(text('SELECT count(*) FROM hf_folder'))
            for dest in (project, target):
                with self.assertRaises(PermissionException):
                    await FolderService.check_transfer(db, self.owner, int(root), dest, True)
                with self.assertRaises(PermissionException):
                    await transfer(root, 'move', dest)
                self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_folder')), count)
            await transfer(root, 'copy')
            await db.execute(text("UPDATE hf_asset SET create_user_id=1 WHERE asset_id=:id"), {'id': int(self.asset['id'])})
            await db.commit()
            moved, _ = await transfer(root, 'move')
            self.assertEqual(moved['data']['name'], '素材树_2')
            self.assertEqual(await db.scalar(text("SELECT count(*) FROM hf_recycle_entry WHERE project_id=:id"), {'id': project}), 3)

    async def test_element_move_and_copy_require_folder_write(self):
        from module_higgsfield.entity.vo.element_vo import ElementMove
        from module_higgsfield.service.project_workspace_service import WorkspaceService

        element = self.source['element']
        element_id = int(element['id'])
        async with self.sessions() as db:
            await db.execute(text("""UPDATE hf_project_member SET role_id=(
                SELECT role_id FROM hf_project_role WHERE code='producer') WHERE project_id IN (:src, :dst)"""),
                {'src': int(self.project_id), 'dst': int(self.target_id)})
            await db.execute(text("""INSERT INTO hf_project_permission_config
                (project_id, revision, overrides, create_by, update_by, create_time, update_time)
                VALUES (:pid, 1, '{"producer":{"folder:write":"none","element:read":"project",
                "element:edit":"own","element:create":"project","element:copy":"project"}}', 'test', 'test', now(), now())"""),
                [{'pid': int(pid)} for pid in (self.project_id, self.target_id)])
            await db.commit()
            await WorkspaceService.authorize(db, self.owner, int(self.project_id), 'element:edit',
                                             owner_id=self.owner.user.user_id)
            await WorkspaceService.authorize(db, self.owner, int(self.target_id), 'element:create')
            with self.assertRaises(PermissionException):
                await ElementService.mutate(db, self.owner, element_id, 'move',
                                            ElementMove(revision=element['revision'], folderId=None), str(uuid4()))
            with self.assertRaises(PermissionException):
                await ElementCopyService.copy(db, self.owner, element_id, self.payload(), str(uuid4()))
            self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_element')), 1)

    async def move_source_asset(self, db, *, copy=False):
        asset = await AssetDao.asset(db, int(self.asset['id']))
        entry = await AssetDao.asset_entry(db, asset.asset_id)
        payload = LibraryMove(entryId=str(entry.entry_id), revision=str(entry.revision),
                              assetRevision=str(asset.revision), folderId=None, targetProjectId=self.target_id)
        return await AssetService.move(db, self.owner, int(self.project_id), payload, str(uuid4()), copy=copy)

    async def move_source_element(self, db):
        payload = self.payload()
        payload.move_revision = self.source['element']['revision']
        return await ElementCopyService.copy(db, self.owner, int(self.source['element']['id']), payload, str(uuid4()))

    async def assert_linked(self, db, count=1):
        versions = (await db.execute(text("""
            SELECT v.source_asset_version_id, m.asset_version_id FROM hf_asset a
            JOIN hf_asset_space s USING (space_id)
            JOIN hf_asset_version v ON v.asset_id=a.asset_id
            LEFT JOIN hf_element_revision_media m ON m.asset_version_id=v.version_id
            WHERE s.project_id=:pid AND a.del_flag='0'
        """), {'pid': int(self.target_id)})).all()
        self.assertEqual(len(versions), count)
        self.assertEqual([src for src, used in versions if used], [int(self.asset['currentVersionId'])])

    async def test_copy_element_reuses_previously_copied_asset(self):
        async with self.sessions() as db:
            await self.move_source_asset(db, copy=True)
            await ElementCopyService.copy(db, self.owner, int(self.source['element']['id']), self.payload(), str(uuid4()))
            await self.assert_linked(db)
            self.assertEqual(await db.scalar(text("SELECT count(*) FROM hf_asset WHERE del_flag='0'")), 2)
            self.assertEqual(await db.scalar(text("SELECT count(*) FROM hf_element WHERE del_flag='0'")), 2)

    async def test_copy_asset_after_element_preserves_reference_and_entry(self):
        async with self.sessions() as db:
            await ElementCopyService.copy(db, self.owner, int(self.source['element']['id']), self.payload(), str(uuid4()))
            first, _ = await self.move_source_asset(db, copy=True)
            second, _ = await self.move_source_asset(db, copy=True)
            self.assertTrue(first['data']['reused'])
            self.assertEqual(first['data'], second['data'])
            await self.assert_linked(db)
            self.assertEqual(await db.scalar(text("SELECT count(*) FROM hf_asset WHERE del_flag='0'")), 2)
            self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_content_copy')), 2)

    async def test_local_asset_copy_always_creates_independent_entries(self):
        async with self.sessions() as db:
            entry = await AssetDao.asset_entry(db, int(self.asset['id']))
            payload = LibraryMove(entryId=str(entry.entry_id), revision=str(entry.revision), folderId=None)
            ids = {str(entry.entry_id)}
            for _ in range(2):
                result, _ = await AssetService.move(
                    db, self.owner, int(self.project_id), payload, str(uuid4()), copy=True
                )
                self.assertFalse(result['data']['reused'])
                ids.add(result['data']['entryId'])
            self.assertEqual(len(ids), 3)

    async def transfer_asset(self, db, source, target, asset_id, *, copy=True):
        asset = await AssetDao.asset(db, int(asset_id))
        entry = await AssetDao.asset_entry(db, asset.asset_id)
        payload = LibraryMove(entryId=str(entry.entry_id), revision=str(entry.revision),
                              assetRevision=str(asset.revision), folderId=None, targetProjectId=str(target))
        result, _ = await AssetService.move(db, self.owner, int(source), payload, str(uuid4()), copy=copy)
        space = await FolderDao.space(db, int(target))
        copied = await AssetDao.entry(db, space.space_id, int(result['data']['entryId']))
        return copied.asset_id

    async def test_indirect_copy_and_sibling_routes_preserve_local_identity(self):
        middle = (await self.create(name='中间项目'))[0]['data']['id']
        a, b, c = self.project_id, middle, self.target_id
        async with self.sessions() as db:
            original = int(self.asset['id'])
            via_b = await self.transfer_asset(db, a, b, original)
            in_c = await self.transfer_asset(db, b, c, via_b)
            self.assertEqual(await self.copy_character(db), in_c)
            self.assertEqual(await self.transfer_asset(db, a, c, original), in_c)
            self.assertEqual(await self.transfer_asset(db, c, a, in_c), original)
            local = await self.transfer_asset(db, a, a, original)
            other_c = await self.transfer_asset(db, a, c, local)
            self.assertNotEqual(other_c, in_c)
            other_b = await self.transfer_asset(db, a, b, local)
            self.assertEqual(await self.transfer_asset(db, b, c, other_b), other_c)
            self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_asset')), 6)

    async def test_all_six_copy_orders_and_repeated_requests(self):
        """主动复制到根目录的保留位置，只有元素自动带入的素材随整夹归位。"""
        async with self.sessions() as db:
            await self.prepare_tree(db)
            for order in permutations(('asset', 'element', 'folder')):
                with self.subTest(order=order):
                    self.target_id = (await self.create(name='顺序' + '-'.join(order)))[0]['data']['id']
                    space = await FolderDao.space(db, int(self.target_id))
                    for operation in order:
                        if operation == 'asset':
                            await self.move_source_asset(db, copy=True)
                        elif operation == 'folder':
                            await self.copy_tree(db)
                        else:
                            asset_id = await self.copy_character(db)
                        self.assertEqual(await db.scalar(text(
                            "SELECT count(*) FROM hf_asset WHERE space_id=:space AND del_flag='0'"
                        ), {'space': space.space_id}), 1)
                    entry = await AssetDao.asset_entry(db, asset_id)
                    location = entry.folder_id
                    self.assertEqual(location is None, order[0] == 'asset')
                    await self.copy_tree(db)
                    await self.move_source_asset(db, copy=True)
                    await self.assert_linked(db)
                    self.assertEqual((await AssetDao.asset_entry(db, asset_id)).folder_id, location)

    async def test_concurrent_element_asset_and_folder_copy(self):
        async with self.sessions() as db:
            await self.prepare_tree(db)

        async def transfer(operation):
            async with self.sessions() as db:
                return await operation(db)

        await asyncio.wait_for(asyncio.gather(
            transfer(self.copy_tree), transfer(self.copy_character),
            transfer(lambda db: self.move_source_asset(db, copy=True)),
        ), timeout=30)
        async with self.sessions() as db:
            await self.assert_linked(db)

    async def test_deleted_target_is_not_reused_or_restored(self):
        from module_higgsfield.entity.vo.asset_vo import AssetAction
        from module_higgsfield.service.asset_lifecycle_service import AssetLifecycleService

        async with self.sessions() as db:
            original = int(self.asset['id'])
            old = await self.transfer_asset(db, self.project_id, self.target_id, original)
            await AssetLifecycleService.mutate(db, self.owner, old, 'delete', AssetAction(revision='1'), str(uuid4()))
            active = await self.copy_character(db)
            self.assertNotEqual(old, active)
            self.assertEqual(await self.transfer_asset(db, self.project_id, self.target_id, original), active)
            self.assertEqual((await AssetDao.asset(db, old)).del_flag, '2')
            await self.assert_linked(db)

    async def test_target_role_and_ownership_checked_for_folder_relocation(self):
        from module_higgsfield.service.project_workspace_service import WorkspaceService
        await apply_migrations(self.engine, '20261218_111_element_copy.py')
        a, b = int(self.project_id), int(self.target_id)
        async with self.sessions() as db:
            await self.prepare_tree(db)
            asset_id = await self.copy_character(db)
            for project, role in ((a, 'admin'), (b, 'viewer')):
                role_id = await db.scalar(text('SELECT role_id FROM hf_project_role WHERE code=:role'), {'role': role})
                await WorkspaceService.mutate(db, self.owner, project, 'add',
                    {'userId': '2', 'roleId': str(role_id)}, str(uuid4()), None)
            for role in ('viewer', 'producer', 'admin'):
                await db.execute(text("""UPDATE hf_project_member
                    SET role_id=(SELECT role_id FROM hf_project_role WHERE code=:role)
                    WHERE project_id=:project AND user_id=2"""), {'role': role, 'project': b})
                await db.commit()
                if role == 'admin':
                    result = await FolderService.check_transfer(db, self.other, self.root, b, False)
                    self.assertEqual(result['relocateCount'], 1)
                else:
                    with self.assertRaises(PermissionException):
                        await FolderService.check_transfer(db, self.other, self.root, b, False)
                    with self.assertRaises(PermissionException):
                        await FolderService.mutate(db, self.other, 'copy', {
                            'targetProjectId': str(b), 'revision': '1', 'targetParentId': None,
                        }, str(uuid4()), folder_id=self.root)
                    self.assertIsNone((await AssetDao.asset_entry(db, asset_id)).folder_id)

    async def test_folder_move_first_then_move_element(self):
        async with self.sessions() as db:
            await self.prepare_tree(db)
            await FolderService.mutate(db, self.owner, 'move', {
                'targetProjectId': self.target_id, 'revision': '1', 'parentId': None,
            }, str(uuid4()), folder_id=self.root)
            await self.move_source_element(db)
            await self.assert_linked(db)

    async def test_element_move_first_then_move_folder(self):
        async with self.sessions() as db:
            await self.prepare_tree(db)
            await self.move_source_element(db)
            await FolderService.mutate(db, self.owner, 'move', {
                'targetProjectId': self.target_id, 'revision': '1', 'parentId': None,
            }, str(uuid4()), folder_id=self.root)
            await self.assert_linked(db)

    async def test_asset_first_reuses_exact_version(self):
        async with self.sessions() as db:
            await self.move_source_asset(db)
            await self.move_source_element(db)
            await self.assert_linked(db)

    async def test_shared_and_missing_media_are_resolved_individually(self):
        upload = await self.ready_upload()
        async with self.sessions() as db:
            other, _ = await AssetService.bind(db, self.owner, AssetCreate(
                projectId=self.project_id, uploadId=str(upload), name='原图'), str(uuid4()))
            second, _ = await ElementService.create(db, self.owner, ElementCreate(
                projectId=self.project_id, name='第二个角色', alias='hero2', category='character',
                media=[{'assetVersionId': row['currentVersionId'], 'ordinal': index, 'isPrimary': index == 0}
                       for index, row in enumerate([self.asset, other['data']])]), str(uuid4()))
            await self.move_source_element(db)
            payload = self.payload()
            payload.alias = 'hero2_copy'
            payload.move_revision = second['data']['element']['revision']
            payload.source_revision_id = second['data']['currentRevision']['id']
            moved, _ = await ElementCopyService.copy(
                db, self.owner, int(second['data']['element']['id']), payload, str(uuid4()))
            rows = await ElementDao.revision_media(db, int(moved['data']['currentRevisionId']))
            self.assertEqual([(row.ordinal, row.is_primary) for row in rows], [(0, 'Y'), (1, 'N')])
            self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_asset')), 4)
            self.assertEqual(await db.scalar(text(
                'SELECT count(*) FROM hf_element_revision_media WHERE asset_version_id=:id'
            ), {'id': rows[0].asset_version_id}), 2)

    async def test_reuse_refuses_revoked_target_reference(self):
        from module_higgsfield.service.project_workspace_service import WorkspaceService
        authorize = WorkspaceService.authorize

        async def restricted(db, user, project, permission, **kwargs):
            if project == int(self.target_id) and permission == 'asset:reference':
                raise PermissionException(message='目标项目禁止引用')
            return await authorize(db, user, project, permission, **kwargs)

        async with self.sessions() as db:
            await self.move_source_asset(db, copy=True)
            with patch.object(WorkspaceService, 'authorize', side_effect=restricted):
                with self.assertRaises(PermissionException):
                    await ElementCopyService.copy(
                        db, self.owner, int(self.source['element']['id']), self.payload(), str(uuid4())
                    )
                with self.assertRaises(PermissionException):
                    await self.move_source_element(db)
            self.assertEqual(await db.scalar(text("SELECT count(*) FROM hf_element WHERE del_flag='0'")), 1)
            self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_asset')), 2)

    async def test_element_first_preserves_source_then_reuses_asset(self):
        async with self.sessions() as db:
            await self.move_source_element(db)
            self.assertEqual((await AssetDao.asset(db, int(self.asset['id']))).del_flag, '0')
            await self.move_source_asset(db)
            self.assertEqual((await AssetDao.asset(db, int(self.asset['id']))).del_flag, '2')
            await self.assert_linked(db)

    async def test_copy_does_not_substitute_newer_version_for_pinned_media(self):
        upload = await self.ready_upload()
        async with self.sessions() as db:
            asset = await AssetDao.asset(db, int(self.asset['id']))
            await AssetService.bind(db, self.owner, AssetVersionCreate(
                revision=str(asset.revision), uploadId=str(upload)), str(uuid4()), asset.asset_id)
            await self.move_source_asset(db, copy=True)
            await ElementCopyService.copy(db, self.owner, int(self.source['element']['id']), self.payload(), str(uuid4()))
            await self.assert_linked(db, 2)

    async def test_move_preserves_pinned_older_version(self):
        upload = await self.ready_upload()
        async with self.sessions() as db:
            asset = await AssetDao.asset(db, int(self.asset['id']))
            await AssetService.bind(db, self.owner, AssetVersionCreate(
                revision=str(asset.revision), uploadId=str(upload)), str(uuid4()), asset.asset_id)
            await self.move_source_asset(db)
            await self.move_source_element(db)
            await self.assert_linked(db, 2)

    async def test_move_cannot_revive_deleted_source(self):
        async with self.sessions() as db:
            await db.execute(text("UPDATE hf_asset SET del_flag='2'"))
            await db.commit()
            with self.assertRaises(ServiceWarning) as failure:
                await self.move_source_element(db)
            self.assertEqual(failure.exception.data['errorCode'], 'REFERENCE_UNAVAILABLE')
            self.assertEqual(await db.scalar(text("SELECT count(*) FROM hf_element WHERE del_flag='0'")), 1)

    async def test_move_with_media_and_replay(self):
        from module_higgsfield.entity.vo.folder_vo import FolderCreate
        from module_higgsfield.service.folder_service import FolderService

        source = self.source['element']
        element_id = int(source['id'])
        key, payload = str(uuid4()), self.payload()
        async with self.sessions() as db:
            folder, _ = await FolderService.mutate(
                db, self.owner, 'create', FolderCreate(name='人物', folderKind='element').model_dump(by_alias=True),
                str(uuid4()), project_id=int(self.target_id),
            )
            payload.target_folder_id = folder['data']['id']
            await ElementCopyService.copy(db, self.owner, element_id, payload, str(uuid4()))
            payload.auto_alias = True
            payload.move_revision = source['revision']
            result, _ = await ElementCopyService.copy(db, self.owner, element_id, payload, key)
            self.assertEqual(result['data']['alias'], 'hero_copy_2')
            self.assertEqual(result['data']['folderId'], payload.target_folder_id)
            self.assertIsNotNone(await ElementDao.recycle(db, element_id))
            replay, repeated = await ElementCopyService.copy(db, self.owner, element_id, payload, key)
            self.assertTrue(repeated)
            self.assertEqual(result, replay)
            self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_element')), 3)

    async def test_move_failure_preserves_source(self):
        payload = self.payload()
        payload.move_revision = self.source['element']['revision']
        element_id = int(self.source['element']['id'])
        async with self.sessions() as db:
            with patch.object(ElementService, 'recycle_in_transaction', AsyncMock(side_effect=RuntimeError('模拟失败'))):
                with self.assertRaises(RuntimeError):
                    await ElementCopyService.copy(db, self.owner, element_id, payload, str(uuid4()))
            self.assertEqual((await ElementDao.element(db, element_id)).del_flag, '0')
            self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_element')), 1)
            self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_asset')), 1)

    async def test_primary_asset_tracks_element_save(self):
        source = self.source
        self.assertTrue(source['primaryAssetPortrait']['isFictionalPerson'])
        async with self.sessions() as db:
            saved, _ = await ElementService.mutate(db, self.owner, int(source['element']['id']), 'save',
                ElementSave(name='原角色', alias='hero', category='character', revision=source['element']['revision'],
                            isFictionalPerson=False, media=source['currentRevision']['media']), str(uuid4()))
            portrait = saved['data']['primaryAssetPortrait']
            self.assertEqual(portrait['id'], self.asset['id'])
            self.assertFalse(portrait['isFictionalPerson'])
            self.assertFalse(await db.scalar(text('SELECT is_fictional_person FROM hf_asset WHERE asset_id=:id'),
                                            {'id': int(portrait['id'])}))
            old = await ElementDao.revision(db, int(source['currentRevision']['id']))
            self.assertTrue(old.is_fictional_person)

    def payload(self):
        return ElementCopy(
            targetProjectId=self.target_id, sourceRevisionId=self.source['currentRevision']['id'], alias='hero_copy'
        )

    async def test_copy_new_identity_same_file_provenance_and_replay(self):
        key, payload = str(uuid4()), self.payload()
        async with self.sessions() as db:
            result, _ = await ElementCopyService.copy(db, self.owner, int(self.source['element']['id']), payload, key)
        async with self.sessions() as db:
            replay, repeated = await ElementCopyService.copy(
                db, self.owner, int(self.source['element']['id']), payload, key
            )
            self.assertTrue(repeated)
            self.assertEqual(result, replay)
            self.assertNotEqual(result['data']['id'], self.source['element']['id'])
            detail = await ElementService.detail(db, self.owner, int(result['data']['id']))
            copied_version = detail['currentRevision']['media'][0]['assetVersionId']
            self.assertNotEqual(copied_version, self.asset['currentVersionId'])
            self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_stored_file')), 1)
            self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_asset')), 2)
            self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_content_copy')), 2)
            self.assertEqual(
                await db.scalar(
                    text('SELECT source_asset_version_id FROM hf_asset_version WHERE version_id=:id'),
                    {'id': int(copied_version)},
                ),
                int(self.asset['currentVersionId']),
            )

    async def test_missing_source_use_rolls_back_without_target_rows(self):
        async with self.sessions() as db:
            from tests.test_higgsfield_projects import add_producer
            await add_producer(db, self.owner, self.project_id)
            await add_producer(db, self.owner, self.target_id)
            self.owner = self.other
            await db.execute(text("DELETE FROM hf_project_role_permission WHERE permission_code='asset:reference'"))
            await db.commit()
        async with self.sessions() as db:
            with self.assertRaises(PermissionException):
                await ElementCopyService.copy(
                    db, self.owner, int(self.source['element']['id']), self.payload(), str(uuid4())
                )
        async with self.sessions() as db:
            self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_element')), 1)
            self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_asset')), 1)
            self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_content_copy')), 0)

    async def test_property_collision_does_not_overwrite_target_definition(self):
        for project_id, options in ((self.project_id, ['红']), (self.target_id, ['蓝'])):
            async with self.sessions() as db:
                result, _ = await ElementService.write_definition(
                    db,
                    self.owner,
                    PropertyDefinitionCreate(
                        propertyKey='color', name='颜色', valueType='multi_select', options=options
                    ),
                    str(uuid4()),
                    project_id=int(project_id),
                )
                if project_id == self.project_id:
                    source_definition = result['data']['id']
        async with self.sessions() as db:
            element, _ = await ElementService.create(
                db,
                self.owner,
                ElementCreate(
                    projectId=self.project_id,
                    name='带属性角色',
                    alias='properties',
                    category='character',
                    propertyValues=[{'definitionId': source_definition, 'definitionVersion': 1, 'value': ['红']}],
                ),
                str(uuid4()),
            )
        async with self.sessions() as db:
            result, _ = await ElementCopyService.copy(
                db,
                self.owner,
                int(element['data']['element']['id']),
                ElementCopy(
                    targetProjectId=self.target_id,
                    sourceRevisionId=element['data']['currentRevision']['id'],
                    alias='properties_copy',
                ),
                str(uuid4()),
            )
            detail = await ElementService.detail(db, self.owner, int(result['data']['id']))
            snapshot = detail['currentRevision']['propertySnapshot'][0]
            self.assertEqual(snapshot['value'], ['红'])
            self.assertTrue(snapshot['propertyKey'].startswith('copy_'))
            space = await FolderDao.space(db, int(self.target_id))
            unchanged = await ElementDao.latest_definition(db, space.space_id, 'color')
            self.assertEqual(unchanged.options, ['蓝'])

    async def test_partial_copy_failure_rolls_back_all_new_records(self):
        with patch.object(ElementCopyService, 'evidence', AsyncMock(side_effect=RuntimeError('模拟复制证据写入失败'))):
            async with self.sessions() as db:
                with self.assertRaises(RuntimeError):
                    await ElementCopyService.copy(
                        db, self.owner, int(self.source['element']['id']), self.payload(), str(uuid4())
                    )
        async with self.sessions() as db:
            self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_asset')), 1)
            self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_asset_version')), 1)
            self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_folder_entry')), 1)
            self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_element')), 1)
            self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_content_copy')), 0)
