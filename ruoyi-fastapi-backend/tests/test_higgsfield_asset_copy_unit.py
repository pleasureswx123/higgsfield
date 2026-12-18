"""单素材复制复用目录复制规则，校验独立身份、来源及权限。"""
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch
from module_higgsfield.service.folder_content_service import FolderContentService
from module_higgsfield.dao.asset_dao import AssetDao
from module_higgsfield.service.project_workspace_service import WorkspaceService
from module_higgsfield.service.write_service import WriteService

class AssetCopyTests(unittest.IsolatedAsyncioTestCase):
    async def test_copy_keeps_original_and_references_archived_version(self):
        entry = NS(entry_id=7, asset_id=8, folder_id=2, order_num=0)
        source = NS(asset_id=8, space_id=1, del_flag='0', create_user_id=4,
                    current_version_id=9, asset_name='图片', media_type='image', is_fictional_person=True)
        version = NS(asset_id=8, file_id=10, version_id=9, media_metadata={'width': 100})
        created = []
        user = NS(user=NS(user_id=4))
        # 各实体只补充自己的主键。
        async def insert(db, model, **fields):
            created.append((model.__name__, fields))
            key = {'HfAsset': 'asset_id', 'HfAssetVersion': 'version_id', 'HfFolderEntry': 'entry_id'}[model.__name__]
            return NS(**{key: 20}, **fields)
        with patch.object(AssetDao, 'entry', AsyncMock(return_value=entry)), \
             patch.object(AssetDao, 'asset', AsyncMock(return_value=source)), \
             patch.object(AssetDao, 'version', AsyncMock(return_value=version)), \
             patch.object(AssetDao, 'file', AsyncMock(return_value=NS(file_id=10, state='1'))), \
             patch.object(AssetDao, 'add', side_effect=insert), \
             patch.object(WorkspaceService, 'authorize', AsyncMock()) as authorize, \
             patch.object(WriteService, 'audit', return_value={}):
            await FolderContentService.authorize_asset(None, user, 3, 3, source, False)
            result, _ = await FolderContentService.copy_asset(None, user, source, entry, 1, 5, {})
        self.assertEqual(entry.folder_id, 2)
        self.assertEqual(source.current_version_id, 9)
        self.assertTrue(created[0][1]['is_fictional_person'])
        self.assertEqual(created[1][1]['source_asset_version_id'], 9)
        self.assertEqual(created[1][1]['file_id'], 10)
        self.assertEqual(created[2][1]['folder_id'], 5)
        self.assertEqual(result.entry_id, 20)
        self.assertEqual([c.args[3] for c in authorize.await_args_list], ['asset:create', 'asset:read', 'asset:reference'])

    async def test_denied_copy_never_creates_records(self):
        with patch.object(AssetDao, 'entry', AsyncMock(return_value=NS(asset_id=8))), \
             patch.object(WorkspaceService, 'authorize', AsyncMock(side_effect=RuntimeError('无权限'))), \
             patch.object(AssetDao, 'add', AsyncMock()) as add:
            with self.assertRaises(RuntimeError):
                await FolderContentService.authorize_asset(None, NS(user=NS(user_id=4)), 3, 3, NS(create_user_id=4), False)
            add.assert_not_awaited()


class CrossProjectAssetTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from module_higgsfield.dao.folder_dao import FolderDao
        from module_higgsfield.dao.project_workspace_dao import WorkspaceDao
        from module_higgsfield.entity.vo.asset_vo import LibraryMove
        from module_higgsfield.service.asset_service import AssetService
        from module_higgsfield.service.element_copy_service import ElementCopyService
        from module_higgsfield.service.folder_service import FolderService
        self.db = AsyncMock()
        self.asset = NS(space_id=40, asset_name='素材', asset_id=9, create_user_id=3, del_flag='0', revision=5, current_version_id=15)
        self.payload = LibraryMove(entryId='11', revision='3', targetProjectId='2', assetRevision='5', folderId='16')
        self.move = lambda copy=False: AssetService.move(
            self.db, NS(user=NS(user_id=3, user_name='test')), 4, self.payload, 'test', copy=copy
        )
        def mock(cls, method, value=None):
            return self.enterContext(patch.object(cls, method, AsyncMock(return_value=value)))
        self.locks = mock(WorkspaceDao, 'lock_project')
        from module_higgsfield.dao.project_permission_dao import ProjectPermissionDao
        mock(ProjectPermissionDao, 'get')
        self.auth = mock(WorkspaceService, 'authorize', (NS(status='0'), 'owner', set()))
        mock(FolderDao, 'space').side_effect = lambda db, pid, lock: NS(space_id=pid * 10)
        mock(AssetDao, 'entry', NS(asset_id=9, folder_id=1, revision=3))
        mock(AssetDao, 'asset', self.asset)
        self.match = mock(AssetDao, 'matching_version')
        self.add = mock(AssetDao, 'add')
        mock(AssetDao, 'flush')
        self.target = mock(FolderService, 'check_target')
        mock(WriteService, 'lock')
        self.replay = mock(WriteService, 'replay')
        self.finish = mock(WriteService, 'finish')
        self.copy = mock(FolderContentService, 'copy_asset', (NS(entry_id=20, revision=1), NS(version_id=29)))
        self.evidence = mock(ElementCopyService, 'evidence')

    async def test_reuse_requires_target_edit_only_when_relocating(self):
        entry = NS(entry_id=22, folder_id=12, revision=3)
        self.match.return_value = (NS(version_id=26), NS(create_user_id=99), entry)

        async def authorize(db, user, pid, permission, **kwargs):
            if pid == 2 and permission == 'asset:edit' and kwargs['owner_id'] == 99:
                raise PermissionError()
            return NS(status='0'), 'producer', set()

        self.auth.side_effect = authorize
        with self.assertRaises(PermissionError):
            await self.move()
        self.assertEqual(entry.folder_id, 12)
        self.assertEqual(self.asset.del_flag, '0')
        self.payload.folder_id = '12'
        await self.move()
        self.assertEqual(self.asset.del_flag, '2')
        self.copy.assert_not_awaited()
        self.evidence.assert_not_awaited()

    async def test_copy_preserves_existing_folder_and_checks_owner(self):
        entry = NS(entry_id=22, folder_id=12, revision=3)
        self.match.return_value = (NS(version_id=26), NS(create_user_id=99), entry)
        await self.move(copy=True)
        self.match.assert_awaited_once_with(self.db, 20, 15, current_only=True)
        self.assertEqual(self.finish.await_args.args[5], {
            'entryId': '22', 'folderId': '12', 'revision': '3', 'reused': True,
        })
        self.assertEqual((entry.folder_id, entry.revision, self.asset.del_flag), (12, 3, '0'))
        self.assertEqual([c.args[3] for c in self.auth.await_args_list if c.kwargs.get('owner_id') == 99],
                         ['asset:read', 'asset:reference'])
        self.copy.assert_not_awaited()
        self.evidence.assert_not_awaited()

    async def test_replay_denied_after_target_reference_revoked(self):
        self.replay.return_value = {'entryId': '20'}

        async def authorize(db, user, pid, permission, **kwargs):
            if pid == 2 and permission == 'asset:reference':
                raise PermissionError()
            return NS(status='0'), 'producer', set()

        self.auth.side_effect = authorize
        with self.assertRaises(PermissionError):
            await self.move()
        with self.assertRaises(PermissionError):
            await self.move(copy=True)
        self.replay.assert_not_awaited()

    async def test_move(self):
        await self.move()
        self.assertEqual([call.args[1] for call in self.locks.await_args_list], [2, 4])
        self.target.assert_awaited_once_with(self.db, 20, 16, 'media')
        self.assertEqual(self.evidence.await_args.args[2:], ('asset', 4, 15, 2, 29))
        self.assertEqual(self.asset.del_flag, '2')
        self.assertEqual(self.add.await_args.kwargs['original_parent_id'], 1)
        self.assertEqual(self.asset.revision, 6)

    async def test_copy_and_replay(self):
        await self.move(True)
        self.assertEqual(self.asset.del_flag, '0')
        self.replay.return_value = {'entryId': '20'}
        await self.move(True)
        self.copy.assert_awaited_once()
        self.add.assert_not_awaited()

    async def test_denied_target(self):
        self.auth.side_effect = PermissionError()
        with self.assertRaises(PermissionError):
            await self.move()
        self.copy.assert_not_awaited()
        self.db.rollback.assert_awaited_once()

    async def test_failed_recycle_rolls_back_target(self):
        self.add.side_effect = RuntimeError()
        with self.assertRaises(RuntimeError):
            await self.move()
        self.db.rollback.assert_awaited_once()
        self.db.commit.assert_not_awaited()

    async def test_wrong_folder_or_stale_asset_rejected_before_copy(self):
        self.target.side_effect = RuntimeError('目录不属于目标项目')
        with self.assertRaises(RuntimeError):
            await self.move()
        self.target.side_effect = None
        self.asset.revision += 1
        with patch.object(WorkspaceService, 'check_revision', side_effect=[None, ValueError('修订冲突')]) as check:
            with self.assertRaises(ValueError):
                await self.move()
            check.assert_called_with(self.asset, '5')
        self.copy.assert_not_awaited()
        self.assertEqual(self.asset.del_flag, '0')

    async def test_local_replay_rechecks_read_and_reference(self):
        self.payload.target_project_id = None
        self.replay.return_value = {'entryId': '20'}
        for copying, denied in ((False, 'asset:read'), (True, 'asset:reference'), (True, 'asset:create')):
            async def authorize(db, user, pid, permission, **kwargs):
                if permission == denied:
                    raise PermissionError()
            self.auth.side_effect = authorize
            with self.assertRaises(PermissionError):
                await self.move(copy=copying)
        self.replay.assert_not_awaited()
        self.copy.assert_not_awaited()

    async def test_replay_rechecks_source_removal_right(self):
        self.replay.return_value = {'entryId': '20'}
        async def authorize(db, user, pid, permission, **kwargs):
            if pid == 4 and permission == 'asset:remove':
                raise PermissionError()
            return NS(status='0'), 'owner', set()
        self.auth.side_effect = authorize
        with self.assertRaises(PermissionError):
            await self.move()
        self.replay.assert_not_awaited()
        self.copy.assert_not_awaited()
