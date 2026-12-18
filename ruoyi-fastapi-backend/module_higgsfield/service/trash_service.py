"""项目回收站缩略图与不可逆的恢复资格终止。"""

from uuid import uuid4

from exceptions.exception import PermissionException
from module_higgsfield.project_permissions import TRASH_MANAGERS
from module_higgsfield.service.folder_service import FolderService

from module_higgsfield.dao.folder_dao import FolderDao
from module_higgsfield.dao.project_workspace_dao import WorkspaceDao
from module_higgsfield.entity.vo.asset_formats import asset_media_type
from module_higgsfield.service.stored_media_service import StoredMediaService
from module_higgsfield.dao.trash_dao import TrashDao
from module_higgsfield.service.project_workspace_service import WorkspaceService
from module_higgsfield.service.thumbnail_read_service import ThumbnailReadService
from module_higgsfield.service.write_service import WriteService
from utils.time_util import TimezoneUtil


class TrashService:
    @staticmethod
    async def _read(db, user, project_id, entry_id):
        await WorkspaceService.authorize(db, user, project_id, 'project:read')
        entries = await TrashDao.entries(db, project_id, [entry_id])
        if not entries:
            WorkspaceService.conflict('RESOURCE_NOT_FOUND', '回收内容不可用')
        entry = entries[0]
        space = await FolderDao.space(db, project_id)
        kind = entry.target_kind
        targets = await TrashDao.targets(db, space.space_id, kind, [entry.target_id]) if space else []
        if not targets:
            WorkspaceService.conflict('RESOURCE_NOT_FOUND', '回收内容不可用')
        target = targets[0]
        if kind == 'folder':
            _, role, _ = await WorkspaceService.authorize(db, user, project_id, 'folder:write')
            if not FolderService.can_manage(role, user, target):
                raise PermissionException(message='无权查看此回收目录')
            return entry, target, None
        for action in ('remove', 'read'):
            await WorkspaceService.authorize(db, user, project_id, f'{kind}:{action}', owner_id=target.create_user_id)
        cover = await TrashDao.cover(db, kind, target)
        if not cover:
            return entry, target, None
        file, asset_owner = cover
        if kind == 'element':
            await WorkspaceService.authorize(db, user, project_id, 'asset:read', owner_id=asset_owner)
        return entry, target, file

    @classmethod
    async def detail(cls, db, user, project_id, entry_id):
        entry, target, file = await cls._read(db, user, project_id, entry_id)
        result = {'createdTime': target.create_time.isoformat()}
        if entry.target_kind != 'folder':
            author = await WorkspaceDao.user(db, target.create_user_id)
            result['author'] = (author['nick_name'] or author['user_name']) if author and author['del_flag'] == '0' else '已删除用户'
        if entry.target_kind != 'element':
            parent = await FolderDao.get(db, entry.original_parent_id) if entry.original_parent_id else None
            result['folder'] = parent.folder_name if parent and parent.space_id == target.space_id else (
                '原文件夹不可用' if entry.original_parent_id else '根目录'
            )
        if entry.target_kind == 'element':
            result.update(alias=target.alias, category=target.category)
        if file:
            result.update(mimeType=file.mime_type, byteSize=str(file.byte_size), width=file.width, height=file.height,
                          seconds=float(file.seconds) if file.seconds else None)
        return result

    @classmethod
    async def preview(cls, db, user, project_id, entry_id, range_header=None):
        entry, target, file = await cls._read(db, user, project_id, entry_id)
        if (entry.target_kind not in ('asset', 'element') or not file or file.state != '1'
                or asset_media_type(file.mime_type) not in ('image', 'video', 'audio')):
            WorkspaceService.conflict('FILE_NOT_READY', '该内容暂不支持预览')
        return await StoredMediaService.stream(db, file.storage_key, file.byte_size, file.mime_type,
                                               target.asset_name if entry.target_kind == 'asset' else target.element_name, range_header)

    @classmethod
    async def thumbnail(cls, db, user, project_id, entry_id):
        _, _, file = await cls._read(db, user, project_id, entry_id)
        if not file:
            WorkspaceService.conflict('THUMBNAIL_NOT_READY', '暂无可用缩略图')
        return await ThumbnailReadService.stream(db, file)

    @staticmethod
    async def purge(db, user, project_id, payload, key):
        path = f'/projects/{project_id}/trash/purge'
        data = payload.model_dump(by_alias=True)
        ids = {int(value) for value in payload.entry_ids}
        try:
            await WriteService.lock(db, user, path, key)
            _, role, _ = await WorkspaceService.authorize(db, user, project_id, 'project:read', write=True)
            if role not in TRASH_MANAGERS:
                raise PermissionException(message='仅项目所有者和负责人可以永久删除或清空回收站')
            replay = await WriteService.replay(db, user, path, key, data)
            if replay:
                await db.commit()
                return replay, True
            space = await FolderDao.space(db, project_id, lock=True)
            entries = await TrashDao.entries(db, project_id, ids, lock=True)
            if not space or len(entries) != len(ids):
                WorkspaceService.conflict('TRASH_CHANGED', '回收站内容已变化，请刷新后重新选择')
            for kind, permission in [('asset', 'asset:remove'), ('element', 'element:remove'), ('folder', 'folder:write')]:
                targets = {entry.target_id for entry in entries if entry.target_kind == kind}
                if not targets:
                    continue
                rows = await TrashDao.targets(db, space.space_id, kind, targets)
                if len(rows) != len(targets):
                    WorkspaceService.conflict('TRASH_CHANGED', '回收对象已变化，请刷新后重试')
                # 只有整组都属于本人时才允许使用本人范围权限。
                own = all(row.create_user_id == user.user.user_id for row in rows)
                await WorkspaceService.authorize(
                    db, user, project_id, permission, owner_id=user.user.user_id if own else None
                )
                if kind == 'element':
                    # 回收快照保留原别名，释放空间唯一键；历史修订仍由固定 ID 定位。
                    for row in rows:
                        row.alias = f'purged_{uuid4().hex}'
                        row.update_time, row.update_by = TimezoneUtil.utc_now(), user.user.user_name
                        row.revision += 1
            now = TimezoneUtil.utc_now()
            for entry in entries:
                # 保留原始删除快照、引用版本和归档文件，不再允许通过回收站恢复。
                entry.state = 'expired'
                entry.revision += 1
                entry.update_time, entry.update_by = now, user.user.user_name
            return await WriteService.finish(db, user, path, key, data, {'count': len(entries)}, 'project', project_id)
        except Exception:
            await db.rollback()
            raise
