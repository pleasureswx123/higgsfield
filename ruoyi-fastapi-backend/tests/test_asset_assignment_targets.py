"""分配候选只展开已授权的当页修订，编辑权限保留本人范围。"""
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

from module_higgsfield.dao.element_dao import ElementDao
from module_higgsfield.entity.vo.element_vo import ElementQuery
from module_higgsfield.service.element_service import ElementService
from module_higgsfield.service.project_workspace_service import WorkspaceService


class AssignmentTargetsTests(unittest.IsolatedAsyncioTestCase):
    async def test_scope_and_page(self):
        user = NS(permissions={'project:read', 'element:read'}, user=NS(user_id=1))
        rows = [(NS(create_user_id=i, current_revision_id=i), 34, '项目', '', '', 1) for i in (1, 2)]
        link = NS(element_revision_id=1, asset_version_id=44, is_primary='Y', ordinal=0)
        project = NS(status='0')
        with patch.object(ElementDao, 'list_elements', AsyncMock(return_value=(rows, 20))), \
             patch.object(ElementDao, 'assignment_media', AsyncMock(return_value=[(link, 'video')])) as media, \
             patch.object(ElementService, 'result', return_value={}), \
             patch.object(WorkspaceService, 'authorize', AsyncMock(side_effect=[
                 (project, 'member', set()), (project, 'member', {'element:edit'}),
             ])):
            page = await ElementService.listing(None, user, ElementQuery(projectId='34', assignmentTargets=True))
        media.assert_awaited_once_with(None, [1, 2])
        self.assertEqual(page.rows[0]['allowedActions'], ['element:edit'])
        self.assertEqual(page.rows[0]['mediaType'], 'video')
        self.assertEqual(page.rows[0]['media'][0]['assetVersionId'], '44')
        self.assertEqual(page.rows[1]['allowedActions'], [])
        self.assertEqual(page.rows[1]['media'], [])


class AssignmentWriteTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from module_higgsfield.dao.asset_dao import AssetDao
        from module_higgsfield.dao.folder_dao import FolderDao
        from module_higgsfield.dao.project_workspace_dao import WorkspaceDao
        from module_higgsfield.entity.vo.element_vo import ElementAssignment
        from module_higgsfield.service.element_content_service import ElementContentService
        from module_higgsfield.service.element_copy_service import ElementCopyService
        from module_higgsfield.service.folder_content_service import FolderContentService
        from module_higgsfield.service.write_service import WriteService

        def stub(owner, name, result=None):
            mock = AsyncMock(return_value=result)
            self.enterContext(patch.object(owner, name, mock))
            return mock

        self.db = AsyncMock()
        self.user = NS(user=NS(user_id=9, user_name='测试'))
        self.payload = ElementAssignment(revision='3', sourceProjectId='34', assetVersionId='99', assetRevision='1')
        self.original = NS(asset_id=2, space_id=4, current_version_id=99, revision=1, create_user_id=9,
                           media_type='image', is_fictional_person=False, del_flag='0')
        self.item = NS(current_revision_id=10, revision=3, space_id=2)
        self.previous = dict(mediaType='image', media=[dict(assetVersionId='88', ordinal=3, isPrimary=True)],
                             propertyValues=[], label='vA')
        stub(WriteService, 'lock')
        stub(WriteService, 'replay')
        stub(WriteService, 'finish', ({}, False))
        self.enterContext(patch.object(WriteService, 'audit', return_value={}))
        stub(ElementDao, 'project_id', 12)
        self.locks = stub(WorkspaceDao, 'lock_project')
        stub(ElementService, 'authorized', (self.item, None, []))
        stub(WorkspaceService, 'authorize')
        stub(FolderDao, 'space').side_effect = [NS(space_id=2), NS(space_id=4)]
        stub(ElementDao, 'media_sources', [(None, self.original, None)])
        stub(ElementDao, 'revision', NS(revision_id=10, description='原描述', is_fictional_person=False, property_snapshot=[]))
        self.duplicates = stub(ElementDao, 'assigned_revisions', set())
        stub(ElementContentService, 'result', self.previous)
        stub(AssetDao, 'asset_entry', NS(space_id=4))
        self.copy = stub(FolderContentService, 'copy_asset', (None, NS(version_id=101)))
        stub(ElementCopyService, 'evidence')
        self.validate = stub(ElementContentService, 'validate')
        self.append = stub(ElementContentService, 'append')
        self.enterContext(patch.object(ElementService, 'result', return_value={}))

    async def assign(self):
        return await ElementService.assign(self.db, self.user, 1, self.payload, 'key')

    async def test_cross_project_preserves_primary_and_label(self):
        await self.assign()
        self.assertEqual([call.args[1] for call in self.locks.await_args_list], [12, 34])
        content = self.append.await_args.args[3]
        self.assertEqual([(m.asset_version_id, m.is_primary, m.ordinal) for m in content.media],
                         [('88', True, 3), ('101', False, 4)])
        self.assertEqual(self.append.await_args.args[-1], 'vA')
        self.assertEqual(self.item.revision, 4)

    async def test_empty_element_gets_primary(self):
        self.previous.update(media=[], mediaType=None)
        await self.assign()
        self.assertTrue(self.append.await_args.args[3].media[0].is_primary)

    async def test_duplicate_skips_copy(self):
        from exceptions.exception import ServiceWarning
        self.duplicates.return_value = {10}
        with self.assertRaises(ServiceWarning):
            await self.assign()
        self.copy.assert_not_awaited()
        self.db.rollback.assert_awaited_once()

    async def test_failure_after_copy_rolls_back(self):
        self.validate.side_effect = RuntimeError('校验失败')
        with self.assertRaises(RuntimeError):
            await self.assign()
        self.copy.assert_awaited_once()
        self.db.rollback.assert_awaited_once()
        self.append.assert_not_awaited()
