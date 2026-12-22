"""验证路径接口鉴权、固定版本以及 NAS 映射的一致性。"""

import json
import os
import tempfile
import unittest
from pathlib import Path, PureWindowsPath
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
from fastapi import FastAPI

from common.aspect.db_session import get_db_session_provider
from exceptions.exception import AuthException, PermissionException, ServiceWarning
from module_admin.service.login_service import LoginService
from module_higgsfield.controller.asset_controller import asset_controller
from module_higgsfield.dao.element_dao import ElementDao
from module_higgsfield.dao.nas_directory_dao import NasDirectoryDao
from module_higgsfield.entity.vo.asset_vo import AssetCreate, AssetVersionCreate
from module_higgsfield.entity.vo.element_vo import ElementCreate
from module_higgsfield.entity.vo.nas_path_vo import NasPathItem, NasPathQuery, NasPathResult
from module_higgsfield.service.asset_service import AssetService
from module_higgsfield.service.element_service import ElementService
from module_higgsfield.service.nas_path_service import NasPathService
from module_higgsfield.service.project_workspace_service import WorkspaceService
from module_higgsfield.service.storage_service import StorageService
from tests import test_higgsfield_elements as elements


class NasPathHttpTests(unittest.IsolatedAsyncioTestCase):
    async def test_auth_parameters_and_response(self) -> None:
        app = FastAPI()
        app.include_router(asset_controller)
        path = '/api/v1/nas-paths'
        operation = app.openapi()['paths'][path]['get']
        self.assertTrue(operation['security'])
        self.assertEqual(
            [p['name'] for p in operation['parameters']], ['assetId', 'elementId', 'elementAlias', 'projectId']
        )
        app.dependency_overrides[get_db_session_provider(None)] = object
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
            with self.assertRaises(AuthException):
                await client.get(path, params={'assetId': '1'})
            for dep in asset_controller.dependencies:
                app.dependency_overrides[dep.dependency] = object
            app.dependency_overrides[LoginService.get_current_user] = object
            result = NasPathResult(projectId='2', items=[], message='没有素材')
            with patch.object(NasPathService, 'lookup', AsyncMock(return_value=result)) as lookup:
                for query in (
                    '',
                    'assetId=1&elementId=2',
                    'projectId=2',
                    'elementAlias=@',
                    'elementAlias=hero',
                    'assetId=0',
                    'elementId=9223372036854775808',
                    'assetId=1&path=abc',
                ):
                    self.assertEqual((await client.get(path + '?' + query)).status_code, 422, query)
                lookup.assert_not_awaited()
                response = await client.get(path, params={'assetId': '9007199254740993'})
                self.assertEqual(response.json()['data']['projectId'], '2')
                self.assertEqual(response.headers['cache-control'], 'no-store')
                self.assertEqual(lookup.await_args.args[2].asset_id, '9007199254740993')

    async def test_scope_filter_and_deleted_or_foreign_sources(self) -> None:
        refs = [(v, False) for v in range(1, 6)]
        sources = []
        foreign, deleted = 3, 4
        for v in range(1, 6):
            asset = SimpleNamespace(
                asset_id=v,
                asset_name=str(v),
                create_user_id=v,
                current_version_id=v,
                space_id=99 if v == foreign else 10,
                del_flag='2' if v == deleted else '0',
            )
            sources.append((SimpleNamespace(version_id=v), asset, SimpleNamespace(state='1', storage_key='private')))
        user = SimpleNamespace(user=SimpleNamespace(user_id=1))

        async def allowed(*args, owner_id: int) -> tuple[None, None, set[str]]:
            return None, None, {'asset:read', 'asset:download'} if owner_id == 1 else {'asset:read'}

        with (
            patch.object(NasPathService, '_target', AsyncMock(return_value=(2, 10, 8, refs))),
            patch.object(ElementDao, 'media_sources', AsyncMock(return_value=sources)),
            patch.object(WorkspaceService, 'authorize', side_effect=allowed),
            patch.object(NasDirectoryDao, 'database_identity', AsyncMock(return_value=['db', 'test'])),
            patch.object(NasPathService, '_resolve') as resolve,
        ):
            result = await NasPathService.lookup(AsyncMock(), user, NasPathQuery(elementId='8'))
            self.assertEqual([i.asset_id for i in result.items], ['1'])
            self.assertEqual(len(resolve.call_args.args[2]), 1)
            self.assertNotIn('private', result.model_dump_json())
            with (
                patch.object(NasPathService, '_target', AsyncMock(return_value=(2, 10, None, [(2, None)]))),
                self.assertRaises(PermissionException),
            ):
                await NasPathService.lookup(AsyncMock(), user, NasPathQuery(assetId='2'))


class NasMappingTests(unittest.TestCase):
    def test_container_mount_path(self) -> None:
        storage = StorageService(SimpleNamespace(mode='nas', source='//nas/share'))
        with (
            patch.object(storage, '_linux_mount', return_value=('cifs', '/项目组/prod', Path('.'))),
            patch('os.name', 'posix'),
        ):
            self.assertEqual(storage.unc_directory('root'), PureWindowsPath('//nas/share/项目组/prod'))
            storage.policy.mode = 'local-test'
            with self.assertRaises(ServiceWarning):
                storage.unc_directory('root')

    def test_only_verified_project_link_is_returned(self) -> None:
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, APP_ENV='dev'))
        root = Path(temp) / 'dev'
        objects = root / '.platform'
        (objects / 'media').mkdir(parents=True)
        key = 'media/' + 'a' * 32
        source = objects / key
        source.write_bytes(b'1')
        path = '作者/项目/场景/图（2）.png'
        target = root / path
        target.parent.mkdir(parents=True)
        target.hardlink_to(source)
        storage = SimpleNamespace(
            policy=SimpleNamespace(mode='nas'),
            verify_root=lambda: objects,
            unc_directory=lambda _: PureWindowsPath('//nas/share/平台/dev'),
        )
        self.enterContext(patch('module_higgsfield.service.nas_path_service.StorageService', return_value=storage))

        def lookup(
            relative: str = path, mapping_key: str = key, project: str = '作者/项目', database: str = 'test'
        ) -> NasPathItem:
            entries = {'asset-2': {'path': relative, 'key': mapping_key}, 'project-1': {'path': project}}
            (objects / 'directory.json').write_text(json.dumps({'database': ['db', database], 'entries': entries}))
            item = NasPathItem(
                assetId='2', assetName='图', assetVersionId='3', isPrimary=True, status='unavailable', message=''
            )
            NasPathService._resolve(1, ['db', 'test'], [(item, key)])
            return item

        match = lookup()
        self.assertEqual(match.nas_path, r'\\nas\share\平台\dev\作者\项目\场景\图（2）.png')
        self.assertEqual(match.directory_path, str(PureWindowsPath(match.nas_path).parent))
        with self.assertRaises(ServiceWarning):
            lookup(database='other')
        self.assertIsNone(lookup(mapping_key='other').nas_path)
        self.assertIsNone(lookup(project='作者/别的项目').nas_path)
        self.assertIsNone(lookup('作者/项目/../../.platform/' + key).nas_path)
        target.unlink()
        self.assertIsNone(lookup().nas_path)
        target.write_bytes(b'1')
        self.assertIsNone(lookup().nas_path)


@unittest.skipUnless(os.getenv('HF_RUN_DB_TESTS') == '1', '需要独立 PostgreSQL 测试 schema')
class NasLookupDatabaseTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = elements.ElementDatabaseTests.asyncSetUp
    cleanup_schema = elements.ElementDatabaseTests.cleanup_schema
    create = elements.ElementDatabaseTests.create
    new_upload = elements.ElementDatabaseTests.new_upload
    send_part = elements.ElementDatabaseTests.send_part
    ready_upload = elements.ElementDatabaseTests.ready_upload

    async def test_lookup_by_id_and_alias_preserves_version_order_and_member_scope(self) -> None:
        async with self.sessions() as db:
            assets = []
            for name in ['背景', '正面']:
                payload = AssetCreate(projectId=self.project_id, uploadId=str(await self.ready_upload()), name=name)
                body, _ = await AssetService.bind(db, self.owner, payload, str(uuid4()))
                assets.append(body['data'])
            media = [
                {'assetVersionId': a['currentVersionId'], 'ordinal': 1 - i, 'isPrimary': i == 1}
                for i, a in enumerate(assets)
            ]
            element = ElementCreate(
                projectId=self.project_id, name='角色', alias='hero', category='character', media=media
            )
            body, _ = await ElementService.create(db, self.owner, element, str(uuid4()))
            element_id = body['data']['element']['id']
            version = AssetVersionCreate(revision=assets[0]['revision'], uploadId=str(await self.ready_upload()))
            await AssetService.bind(db, self.owner, version, str(uuid4()), asset_id=int(assets[0]['id']))

        async def lookup(user: SimpleNamespace, **query) -> NasPathResult:
            async with self.sessions() as db:
                return await NasPathService.lookup(db, user, NasPathQuery(**query))

        with patch.object(NasPathService, '_resolve') as resolve:
            result = await lookup(self.owner, elementId=element_id)
            self.assertEqual(result, await lookup(self.owner, elementAlias='@hero', projectId=self.project_id))
            self.assertEqual([i.asset_name for i in result.items], ['正面', '背景'])
            self.assertTrue(result.items[0].is_primary)
            self.assertEqual(result.items[1].status, 'historical')
            self.assertIsNone(result.items[1].nas_path)
            self.assertEqual(len(resolve.call_args.args[2]), 1)
            current = await lookup(self.owner, assetId=assets[0]['id'])
            self.assertNotEqual(current.items[0].asset_version_id, result.items[1].asset_version_id)
            resolve.reset_mock()
            for query in (
                {'assetId': assets[0]['id']},
                {'elementId': element_id},
                {'elementAlias': 'hero', 'projectId': self.project_id},
            ):
                with self.assertRaises(ServiceWarning):
                    await lookup(self.other, **query)
            resolve.assert_not_called()
