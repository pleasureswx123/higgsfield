"""删除元素后，仅保留仍有权限、来源有效的固定媒体版本。"""
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

from exceptions.exception import ServiceWarning
from module_higgsfield.service.asset_service import AssetService
from module_higgsfield.service.reference_compile_service import (
    AssetDao, ElementDao, FolderDao, ReferenceCompileService, WorkspaceService,
)
from tests.test_higgsfield_reference_compile import payload, ref


class ReferenceSnapshotTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.asset = NS(asset_id=4, space_id=1, create_user_id=2, media_type='image', is_fictional_person=False, del_flag='0')
        self.element = NS(space_id=1, create_user_id=2, element_id=3, del_flag='2')
        self.file = NS(state='1', file_id=5, mime_type='image/png', byte_size=100, width=100,
                       height=100, seconds=None, sha256='a' * 64)
        self.value = payload([ref(elementRevisionId='20')])
        self.user = NS()
        for dao, method, value in [
            (WorkspaceService, 'authorize', None),
            (FolderDao, 'space', NS(space_id=1)),
            (AssetDao, 'version', NS(asset_id=4, file_id=5)),
            (AssetDao, 'asset', self.asset),
            (AssetDao, 'file', self.file),
            (ElementDao, 'revision', NS(element_id=3, revision_id=20, is_fictional_person=True)),
            (ElementDao, 'element', self.element),
            (ElementDao, 'revision_media', [NS(asset_version_id=10)]),
            (ElementDao, 'deleted_snapshot', {'alias': 'char_original'}),
        ]:
            self.enterContext(patch.object(dao, method, AsyncMock(return_value=value)))

    async def resolve(self):
        return await ReferenceCompileService.resolve(None, self.user, 7, self.value,
            {'reference_image': ('image',), 'reference_person': ('image',)})

    async def preview(self):
        await AssetService.check_media_source(None, self.user, 7, self.asset, 10, 20)

    async def test_fixed_version_and_portrait_survive_alias_release(self):
        self.element.alias = 'purged_random'
        await self.preview()
        compiled = await self.resolve()
        self.assertEqual(compiled['media'][0]['assetVersionId'], '10')
        self.assertEqual(compiled['media'][0]['mediaRole'], 'reference_person')
        self.assertEqual(compiled['sources'][0]['elementRevisionId'], '20')
        self.assertIn('element:read', [call.args[3] for call in WorkspaceService.authorize.await_args_list])

    async def test_snapshot_cannot_bypass_media_checks(self):
        for change in ('removed', 'cross_project', 'unlinked', 'missing_snapshot'):
            with self.subTest(change=change):
                self.asset.del_flag = '2' if change == 'removed' else '0'
                self.element.space_id = 2 if change == 'cross_project' else 1
                ElementDao.revision_media.return_value = [] if change == 'unlinked' else [NS(asset_version_id=10)]
                ElementDao.deleted_snapshot.return_value = None if change == 'missing_snapshot' else {'alias': 'old'}
                for action in (self.preview, self.resolve):
                    with self.assertRaises(ServiceWarning):
                        await action()

    async def test_missing_file_is_not_compilable(self):
        self.file.state = '2'
        with self.assertRaises(ServiceWarning):
            await self.resolve()
