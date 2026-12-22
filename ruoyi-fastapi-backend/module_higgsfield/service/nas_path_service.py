"""按授权对象查询 NAS 上已同步的可见文件，不提供任意路径探测。"""

import json

from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from exceptions.exception import PermissionException, ServiceWarning
from module_admin.entity.vo.user_vo import CurrentUserModel
from module_higgsfield.dao.asset_dao import AssetDao
from module_higgsfield.dao.element_dao import ElementDao
from module_higgsfield.dao.nas_directory_dao import NasDirectoryDao
from module_higgsfield.entity.vo.nas_path_vo import NasPathItem, NasPathQuery, NasPathResult
from module_higgsfield.service.element_service import ElementService
from module_higgsfield.service.nas_directory_service import NasDirectoryService, child
from module_higgsfield.service.project_workspace_service import WorkspaceService
from module_higgsfield.service.storage_service import StorageService


class NasPathService:
    @staticmethod
    async def _target(
        db: AsyncSession, user: CurrentUserModel, query: NasPathQuery
    ) -> tuple[int, int, int | None, list[tuple[int | None, bool | None]]]:
        if query.asset_id:
            asset_id = int(query.asset_id)
            project_id = await AssetDao.project_id(db, asset_id)
            asset = await AssetDao.asset(db, asset_id)
            if not project_id or not asset or asset.del_flag != '0':
                WorkspaceService.conflict('RESOURCE_NOT_FOUND', '素材不存在或无权访问')
            return project_id, asset.space_id, None, [(asset.current_version_id, None)]

        if query.element_alias:
            project_id = int(query.project_id)
            await WorkspaceService.authorize(db, user, project_id, 'project:read')
            element_id = await ElementDao.id_by_alias(db, project_id, query.element_alias)
            if not element_id:
                WorkspaceService.conflict('RESOURCE_NOT_FOUND', '该项目下没有可访问的同名元素')
        else:
            element_id = int(query.element_id)
        element, project, _ = await ElementService.authorized(db, user, element_id, 'element:read')
        revision = await ElementDao.revision(db, element.current_revision_id) if element.current_revision_id else None
        if not revision or revision.element_id != element_id:
            WorkspaceService.conflict('REFERENCE_UNAVAILABLE', '元素当前版本不可用')
        media = await ElementDao.revision_media(db, revision.revision_id)
        refs = [(row.asset_version_id, row.is_primary == 'Y') for row in media]
        return project.project_id, element.space_id, element_id, refs

    @classmethod
    async def lookup(cls, db: AsyncSession, user: CurrentUserModel, query: NasPathQuery) -> NasPathResult:
        project_id, space_id, element_id, refs = await cls._target(db, user, query)
        result = NasPathResult(
            project_id=str(project_id),
            element_id=str(element_id) if element_id else None,
            items=[],
            message='该元素尚未关联素材' if not refs else '查询完成',
        )
        sources = await ElementDao.media_sources(db, [vid for vid, _ in refs if vid])
        by_version = {v.version_id: (a, f) for v, a, f in sources}
        checks = []
        # 项目授权范围仅区分项目全体与本人；分别核验，避免逐图重复查权限。
        access = {}
        for version_id, primary in refs:
            asset, file = by_version.get(version_id, (None, None))
            if (
                not asset
                or asset.del_flag != '0'
                or asset.space_id != space_id
                or (query.asset_id and asset.asset_id != int(query.asset_id))
            ):
                if query.asset_id:
                    WorkspaceService.conflict('RESOURCE_NOT_FOUND', '素材版本不存在或无权访问')
                result.message = '部分素材已删除、不可用或无权访问'
                continue
            own = asset.create_user_id == user.user.user_id
            if own not in access:
                _, _, allowed = await WorkspaceService.authorize(
                    db, user, project_id, 'project:read', owner_id=asset.create_user_id
                )
                access[own] = {'asset:read', 'asset:download'}.issubset(allowed)
            if not access[own]:
                if query.asset_id:
                    raise PermissionException(message='查询 NAS 路径需要素材读取和下载权限')
                result.message = '部分素材已删除、不可用或无权访问'
                continue
            item = NasPathItem(
                asset_id=str(asset.asset_id),
                asset_name=asset.asset_name,
                asset_version_id=str(version_id),
                is_primary=primary,
                status='unavailable',
                message='素材文件不可用',
            )
            result.items.append(item)
            if file.state != '1':
                continue
            item.download_url = f'/api/v1/asset-versions/{version_id}/download'
            if asset.current_version_id != version_id:
                item.status, item.message = 'historical', '元素引用历史版本，请用下载接口获取该版本'
                continue
            checks.append((item, file.storage_key))

        if checks:
            database = await NasDirectoryDao.database_identity(db)
            await db.rollback()
            await run_in_threadpool(cls._resolve, project_id, database, checks)
        return result

    @staticmethod
    def _resolve(project_id: int, database: list[str], checks: list[tuple[NasPathItem, str]]) -> None:
        """一次读取与当前库绑定的映射，核对项目、素材、文件键及硬链接。"""
        try:
            nas = NasDirectoryService(StorageService())
            manifest = json.loads(child(nas.objects, 'directory.json').read_text('utf-8'))
            if not isinstance(manifest, dict) or manifest.get('database') != database:
                raise ValueError
            entries = manifest['entries']
            if not isinstance(entries, dict):
                raise ValueError
            project = entries.get(f'project-{project_id}', {})
            prefix = project.get('path') if isinstance(project, dict) else None
            root = nas.storage.unc_directory(nas.root)
        except (OSError, ValueError, KeyError, ServiceWarning):
            WorkspaceService.conflict('NAS_UNAVAILABLE', 'NAS 目录映射不可用，请联系管理员检查挂载与目录同步')

        for item, key in checks:
            item.status, item.message = 'unmapped', '未找到匹配的 NAS 文件，请稍后重试或联系管理员'
            entry = entries.get(f'asset-{item.asset_id}')
            if not isinstance(entry, dict) or entry.get('key') != key:
                continue
            path = entry.get('path')
            if not prefix or not isinstance(path, str) or not path.startswith(f'{prefix}/'):
                continue
            if any(part.startswith('.') or part.endswith((' ', '.')) for part in path.split('/')):
                continue
            try:
                target = child(nas.root, path)
                if not target.is_file() or not target.samefile(nas.source(key)):
                    continue
            except (OSError, ValueError):
                continue
            full = root / path
            item.nas_path, item.directory_path = str(full), str(full.parent)
            item.status, item.message = 'ready', '已核对 NAS 文件'
