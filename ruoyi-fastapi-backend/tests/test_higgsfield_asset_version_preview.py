"""元素固定素材版本预览的授权与版本选择测试。"""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from module_higgsfield.service.asset_service import AssetService
from module_higgsfield.dao.project_workspace_dao import WorkspaceDao
from module_higgsfield.service.element_service import ElementService
from module_higgsfield.service.element_content_service import ElementContentService
from module_higgsfield.dao.asset_dao import AssetDao
from exceptions.exception import ServiceWarning
from module_higgsfield.dao.element_dao import ElementDao
from module_higgsfield.dao.folder_dao import FolderDao
from module_higgsfield.dao.generation_actor_dao import GenerationActorDao
from module_higgsfield.dao.project_governance_dao import ProjectGovernanceDao
from module_higgsfield.entity.vo.reference_vo import ReferenceInput
from module_higgsfield.service.reference_compile_service import ReferenceCompileService
from module_higgsfield.service.generation_access_service import GenerationAccessService
from module_higgsfield.service.project_workspace_service import WorkspaceService


class AssetVersionPreviewTests(unittest.IsolatedAsyncioTestCase):
    async def test_version_keeps_asset_authorization_and_fixed_version(self):
        db, user = object(), object()
        version = SimpleNamespace(version_id=13, asset_id=42)
        asset = SimpleNamespace(asset_id=42, current_version_id=99)
        with patch.object(AssetDao, 'version', AsyncMock(return_value=version)), \
             patch.object(AssetDao, 'asset', AsyncMock(return_value=asset)), \
             patch.object(AssetService, 'get', AsyncMock(return_value={'author': {'displayName': '制作人'}})) as authorize, \
             patch.object(AssetService, 'result', AsyncMock(return_value={'currentVersionId': '13', 'file': {'mimeType': 'image/png'}})) as serialize:
            result = await AssetService.get_version(db, user, 13)
            authorize.assert_awaited_once_with(db, user, 42)
            serialize.assert_awaited_once_with(db, asset, version, user=user)
            self.assertEqual(result['currentVersionId'], '13')
            self.assertEqual(result['author']['displayName'], '制作人')

    async def test_denied_asset_cannot_preview_version(self):
        with patch.object(AssetDao, 'version', AsyncMock(return_value=SimpleNamespace(asset_id=42))), \
             patch.object(AssetService, 'get', AsyncMock(side_effect=RuntimeError('无权访问'))), \
             patch.object(AssetService, 'result', AsyncMock()) as serialize:
            with self.assertRaises(RuntimeError):
                await AssetService.get_version(object(), object(), 13)
            serialize.assert_not_awaited()


class ElementMediaAccessTests(unittest.IsolatedAsyncioTestCase):
    async def test_deleted_source_requires_active_matching_element(self):
        asset = SimpleNamespace(space_id=9, del_flag='2')
        element = SimpleNamespace(space_id=9, del_flag='0', create_user_id=11)
        with (
            patch.object(ElementDao, 'revision', AsyncMock(return_value=SimpleNamespace(element_id=3))),
            patch.object(ElementDao, 'element', AsyncMock(return_value=element)),
            patch.object(ElementDao, 'revision_media', AsyncMock(return_value=[SimpleNamespace(asset_version_id=42)])),
            patch.object(WorkspaceService, 'authorize', AsyncMock()) as authorize,
        ):
            async def check(version=42, revision=8):
                await AssetService.check_media_source('db', 'user', 2, asset, version, revision)

            with self.assertRaises(ServiceWarning) as error:
                await check(revision=None)
            self.assertEqual(error.exception.data['errorCode'], 'FILE_NOT_READY')
            await check()
            authorize.assert_awaited_once_with('db', 'user', 2, 'element:read', owner_id=11)
            with self.assertRaises(ServiceWarning) as error:
                await check(version=43)
            self.assertEqual(error.exception.data['errorCode'], 'REFERENCE_REVISION_MISMATCH')
            for element.space_id, element.del_flag in [(1, '0'), (9, '2')]:
                with self.assertRaises(ServiceWarning):
                    await check()

    async def test_fixed_reference_stays_available_without_authorizing_direct_reference(self):
        source = dict(referenceKey='1', assetVersionId='42', elementRevisionId='8', mediaRole='reference_image', ordinal=0)
        direct = dict(source, elementRevisionId=None, referenceKey='2', ordinal=1)
        roles = {'reference_image': ['image']}
        asset = SimpleNamespace(asset_id=4, del_flag='2', space_id=9, media_type='image',
                                create_user_id=1, is_fictional_person=False)
        file = SimpleNamespace(file_id=5, state='1', mime_type='image/png', byte_size=100,
                               sha256='a' * 64, width=20, height=20, seconds=None)
        element = SimpleNamespace(element_id=3, space_id=9, del_flag='0', create_user_id=11)
        revision = SimpleNamespace(element_id=3, revision_id=8, is_fictional_person=False)
        with (
            patch.object(WorkspaceService, 'authorize', AsyncMock()),
            patch.object(FolderDao, 'space', AsyncMock(return_value=SimpleNamespace(space_id=9))),
            patch.object(AssetDao, 'version', AsyncMock(return_value=SimpleNamespace(asset_id=4, file_id=5))),
            patch.object(AssetDao, 'asset', AsyncMock(return_value=asset)),
            patch.object(AssetDao, 'file', AsyncMock(return_value=file)),
            patch.object(ElementDao, 'revision', AsyncMock(return_value=revision)),
            patch.object(ElementDao, 'element', AsyncMock(return_value=element)),
            patch.object(ElementDao, 'deleted_snapshot', AsyncMock(return_value={'alias': 'char_original'})),
            patch.object(ElementDao, 'revision_media', AsyncMock(return_value=[SimpleNamespace(asset_version_id=42)])),
            patch.object(ProjectGovernanceDao, 'locked', AsyncMock(return_value=SimpleNamespace(del_flag='0', status='0'))),
            patch.object(GenerationActorDao, 'project_access', AsyncMock(return_value=True)),
            patch.object(GenerationActorDao, 'system_access', AsyncMock(return_value=True)),
            patch.object(GenerationActorDao, 'is_project_owner', AsyncMock(return_value=False)),
        ):
            async def resolve(*items):
                payload = ReferenceInput.model_validate({'prompt': {}, 'references': list(items)})
                return await ReferenceCompileService.resolve(None, None, 2, payload, roles)

            compiled = await resolve(source)
            self.assertEqual(compiled['media'][0]['fileId'], '5')
            for items in [(source, direct), (direct, source)]:
                with self.assertRaises(ServiceWarning):
                    await resolve(*items)
            element.del_flag = '2'
            with self.assertRaises(ServiceWarning):
                await resolve(source)
            job = SimpleNamespace(project_id=2, actor_id=11, input_snapshot={'compiled': compiled})
            await GenerationAccessService.require(None, job)
            file.sha256 = 'b' * 64
            with self.assertRaises(ServiceWarning):
                await GenerationAccessService.require(None, job)


class LinkedPreviewTests(unittest.IsolatedAsyncioTestCase):
    async def test_source_links_follow_asset_owner_and_visibility(self):
        user = SimpleNamespace(user=SimpleNamespace(user_id=7), permissions={'asset:read'})
        project = SimpleNamespace(project_id=5, project_name='测试', status='0')
        element = SimpleNamespace(create_user_id=7, current_revision_id=8, space_id=3)
        sources = [
            (SimpleNamespace(version_id=i), SimpleNamespace(asset_id=i, asset_name='图片', space_id=space,
                                                           del_flag=flag, create_user_id=owner), None)
            for i, space, flag, owner in [(1, 3, '0', 7), (2, 3, '2', 7), (3, 3, '0', 8), (4, 4, '0', 7)]
        ]
        with (
            patch.object(ElementService, 'authorized', AsyncMock(return_value=(element, project, set()))),
            patch.object(ElementService, 'result', return_value={}),
            patch.object(WorkspaceDao, 'user', AsyncMock(return_value=None)),
            patch.object(ElementDao, 'revision', AsyncMock()),
            patch.object(ElementDao, 'media_sources', AsyncMock(return_value=sources)),
            patch.object(ElementContentService, 'result', AsyncMock(side_effect=lambda *_: {
                'media': [{'assetVersionId': str(i)} for i in range(1, 5)]
            })),
            patch.object(WorkspaceService, 'authorize', AsyncMock(return_value=(project, 'member', set()))),
            patch.object(WorkspaceDao, 'permission_scopes', AsyncMock(return_value={'asset:read': 'own'})) as scopes,
        ):
            async def links():
                data = await ElementService.detail(None, user, 8)
                return set(data['currentRevision'].get('sourceAssets', {}))

            self.assertEqual(await links(), {'1'})
            scopes.return_value = {'asset:read': 'project'}
            self.assertEqual(await links(), {'1', '3'})
            user.permissions.clear()
            self.assertEqual(await links(), set())
