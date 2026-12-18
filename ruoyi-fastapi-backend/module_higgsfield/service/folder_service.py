import json
from datetime import timedelta
from hashlib import sha256

from exceptions.exception import PermissionException
from module_higgsfield.project_permissions import TRASH_MANAGERS
from common.vo import PageModel
from module_higgsfield.dao.folder_dao import FolderDao
from module_higgsfield.dao.project_dao import ProjectDao
from module_higgsfield.dao.project_workspace_dao import WorkspaceDao
from module_higgsfield.entity.do.folder_do import HfFolder, HfRecycleEntry
from module_higgsfield.entity.vo.folder_vo import FolderCreate, normalized_name
from module_higgsfield.service.project_workspace_service import WorkspaceService
from module_higgsfield.service.folder_content_service import FolderContentService
from utils.response_util import ResponseUtil
from utils.time_util import TimezoneUtil


class FolderService:
    """项目授权、目录层级、修订及幂等在同一事务中校验。"""

    fail = WorkspaceService.conflict

    @staticmethod
    def can_manage(role, user, folder):
        return role in TRASH_MANAGERS or (role == 'producer' and folder.create_user_id == user.user.user_id)

    @classmethod
    def result(cls, folder, project_id, role, user, has_children=False):
        return {
            'id': str(folder.folder_id),
            'projectId': str(project_id),
            'parentId': str(folder.parent_id) if folder.parent_id else None,
            'name': folder.folder_name,
            'description': folder.description,
            'color': folder.color,
            'folderKind': folder.folder_kind,
            'orderNum': folder.order_num,
            'revision': str(folder.revision),
            'hasChildren': has_children,
            'canManage': cls.can_manage(role, user, folder),
        }

    @classmethod
    async def asset_counts(cls, db, user, project_id):
        await WorkspaceService.authorize(db, user, project_id, 'asset:read')
        space = await FolderDao.space(db, project_id)
        return await FolderDao.asset_counts(db, space.space_id)

    @classmethod
    async def list(cls, db, user, project_id, query):
        project, role, actions = await WorkspaceService.authorize(db, user, project_id, 'asset:read')
        if project.status != '0' or 'folder:write' not in actions:
            role = None
        space = await FolderDao.space(db, project_id)
        rows, total = await FolderDao.list(db, space.space_id, query)
        return PageModel(
            rows=[cls.result(row, project_id, role, user, children) for row, children in rows],
            pageNum=query.page_num,
            pageSize=query.page_size,
            total=total,
            hasNext=query.page_num * query.page_size < total,
        )

    @classmethod
    async def detail(cls, db, user, folder_id):
        project_id = await FolderDao.project_id(db, folder_id)
        if project_id is None:
            cls.fail('RESOURCE_NOT_FOUND', '目录不存在或无权访问')
        project, role, actions = await WorkspaceService.authorize(db, user, project_id, 'asset:read')
        if project.status != '0' or 'folder:write' not in actions:
            role = None
        space = await FolderDao.space(db, project_id)
        path, seen = [], set()
        current = folder_id
        while current is not None:
            if current in seen:
                cls.fail('FOLDER_CYCLE', '目录层级异常，请联系管理员')
            seen.add(current)
            folder = await FolderDao.get(db, current)
            if folder is None or folder.space_id != space.space_id or folder.del_flag != '0':
                cls.fail('RESOURCE_NOT_FOUND', '目录不存在或已删除')
            path.append(cls.result(folder, project_id, role, user))
            current = folder.parent_id
        return {'folder': path[0], 'ancestors': list(reversed(path[1:]))}

    @classmethod
    async def trash(cls, db, user, project_id, page_num, page_size):
        project, role, _ = await WorkspaceService.authorize(db, user, project_id, 'folder:write')
        creator_id = None if role in TRASH_MANAGERS else user.user.user_id
        rows, total = await FolderDao.trash(db, project_id, page_num, page_size, creator_id)
        now = TimezoneUtil.utc_now()
        result = []
        for row in rows:
            folder = await FolderDao.get(db, row.target_id)
            result.append(
                {
                    'id': str(row.recycle_id),
                    'targetId': str(row.target_id),
                    'kind': 'folder',
                    'name': row.snapshot['name'],
                    'revision': str(folder.revision),
                    'deletedTime': row.deleted_time,
                    'restoreUntil': row.restore_until,
                    'canRestore': project.status == '0' and row.restore_until > now,
                }
            )
        return PageModel(
            rows=result, pageNum=page_num, pageSize=page_size, total=total, hasNext=page_num * page_size < total
        )

    @classmethod
    async def check_target(cls, db, space_id, parent_id, kind, source_id=None):
        seen = set()
        current = parent_id
        while current is not None:
            if current == source_id or current in seen:
                cls.fail('FOLDER_CYCLE', '不能移动或复制到自身及其子目录')
            seen.add(current)
            parent = await FolderDao.get(db, current)
            if parent is None or parent.space_id != space_id or parent.del_flag != '0' or parent.folder_kind != kind:
                cls.fail('INVALID_PARENT', '目标目录不存在、已删除或类型不同')
            current = parent.parent_id

    @classmethod
    async def check_name(cls, db, space_id, parent_id, name, exclude=None):
        normalized = normalized_name(name)
        if any(
            item.normalized_name == normalized and item.folder_id != exclude
            for item in await FolderDao.siblings(db, space_id, parent_id)
        ):
            cls.fail('FOLDER_NAME_EXISTS', '目标位置已有同名目录，请修改名称或目标位置')

    @classmethod
    async def check_transfer(cls, db, user, folder_id, target, moving):
        """弹窗只检查权限，正式写入时重新逐项校验。"""
        project = await FolderDao.project_id(db, folder_id)
        if project is None:
            cls.fail('RESOURCE_NOT_FOUND', '来源目录不存在')
        for pid in sorted({project, target}):
            await WorkspaceDao.lock_project(db, pid)
        await WorkspaceService.require_transfer(db, user, project, target, moving)
        _, role, _ = await WorkspaceService.authorize(db, user, project, 'folder:write', write=True)
        if project != target:
            await WorkspaceService.authorize(db, user, target, 'folder:write', write=True)
        root = await FolderDao.get(db, folder_id)
        space = await FolderDao.space(db, target)
        if not root or root.del_flag != '0' or not space:
            cls.fail('RESOURCE_NOT_FOUND', '来源目录或目标空间不可用')
        preview = {'relocateCount': 0, 'keepCount': 0}
        await cls.transfer_tree(db, user, project, target, space.space_id, role, root, None, moving,
                                None, None, check_only=True, preview=preview)
        return {'allowed': True, **preview}

    @classmethod
    async def transfer_tree(cls, db, user, project, target, target_space, role, root, parent, moving, name, audit, *,
                            check_only=False, preview=None):
        """在已锁定的项目和空间内逐层核验，任何失败均由外层事务回滚。"""
        await cls.check_target(db, target_space, parent, root.folder_kind, root.folder_id)
        local_move = moving and project == target
        if local_move and not check_only:
            await cls.check_name(db, target_space, parent, root.folder_name, root.folder_id)
        elif not check_only:
            occupied = {item.normalized_name for item in await FolderDao.siblings(db, target_space, parent)}
            base = FolderCreate.valid_name(name or root.folder_name)
            name = base
            number = 2
            while normalized_name(name) in occupied:
                suffix = f'_{number}'
                prefix = base[:200 - len(suffix)]
                while len(normalized_name(prefix + suffix)) > 200:
                    prefix = prefix[:-1]
                name = prefix + suffix
                number += 1
        queue = [(root, parent)]
        seen = set()
        result = root
        for source, destination in queue:
            if source.folder_id in seen or source.folder_kind != root.folder_kind:
                cls.fail('FOLDER_CYCLE', '文件夹层级或类型异常')
            seen.add(source.folder_id)
            if moving and not cls.can_manage(role, user, source):
                raise PermissionException(message='包含他人创建的子文件夹，无法整体移动')
            children = await FolderDao.siblings(db, source.space_id, source.folder_id)
            if not local_move and not check_only:
                copied = await FolderDao.add(
                    db, HfFolder, create_user_id=user.user.user_id, space_id=target_space, parent_id=destination,
                    folder_name=name if source is root else source.folder_name,
                    normalized_name=normalized_name(name) if source is root else source.normalized_name,
                    description=source.description, color=source.color, folder_kind=source.folder_kind,
                    order_num=source.order_num, revision=1, del_flag='0', **audit,
                )
                if source is root:
                    result = copied
                destination = copied.folder_id
            await FolderContentService.transfer_contents(
                db, user, project, target, source, target_space, destination, moving, audit,
                check_only=check_only, preview=preview,
            )
            queue.extend((child, destination) for child in children)
            if moving and not local_move and not check_only:
                now = audit['update_time']
                source.del_flag = '2'
                source.revision += 1
                source.update_by, source.update_time = user.user.user_name, now
                await FolderDao.add(
                    db, HfRecycleEntry, project_id=project, target_kind='folder', target_id=source.folder_id,
                    original_parent_id=source.parent_id, deleted_time=now, restore_until=now + timedelta(days=30),
                    actor_id=user.user.user_id, state='active', revision=1,
                    snapshot={'name': source.folder_name, 'folderKind': source.folder_kind}, **audit,
                )
        if local_move and not check_only:
            root.parent_id = parent
        return result

    @classmethod
    async def mutate(cls, db, user, action, payload, key, project_id=None, folder_id=None):
        methods = {
            'create': 'POST',
            'edit': 'PATCH',
            'move': 'POST',
            'copy': 'POST',
            'delete': 'DELETE',
            'restore': 'POST',
        }
        path = f'/projects/{project_id}/folders' if action == 'create' else f'/folders/{folder_id}'
        if action in ('move', 'copy', 'restore'):
            path += '/' + action
        digest = sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        try:
            if project_id is None:
                project_id = await FolderDao.project_id(db, folder_id)
            if project_id is None:
                cls.fail('RESOURCE_NOT_FOUND', '目录不存在或无权访问')
            target = int(payload.get('targetProjectId') or project_id) if action in ('copy', 'move') else project_id
            cross = target != project_id
            projects = sorted({project_id, target})
            if cross:
                for pid in projects:
                    await WorkspaceDao.lock_project(db, pid)
                await WorkspaceService.require_transfer(db, user, project_id, target, action == 'move')
            _, role, _ = await WorkspaceService.authorize(db, user, project_id, 'folder:write', write=True)
            target_role = role
            if cross:
                _, target_role, _ = await WorkspaceService.authorize(db, user, target, 'folder:write', write=True)
            spaces = {pid: await FolderDao.space(db, pid, lock=True) for pid in projects}
            if not all(spaces.values()):
                cls.fail('RESOURCE_NOT_FOUND', '项目素材空间不可用')
            space = spaces[project_id]
            folder = None
            if action != 'create':
                folder = await FolderDao.get(db, folder_id)
                if folder is None or folder.space_id != space.space_id:
                    cls.fail('RESOURCE_NOT_FOUND', '目录不存在或无权访问')
                if action != 'copy' and not cls.can_manage(role, user, folder):
                    raise PermissionException(message='只能管理自己创建的文件夹')
            replay = await WorkspaceDao.replay(db, user.user.user_id, methods[action], path, key) if key else None
            if replay:
                if replay.request_hash != digest:
                    cls.fail('IDEMPOTENCY_KEY_REUSED', '请求标识已用于不同内容')
                if replay.state != '1':
                    cls.fail('IDEMPOTENCY_IN_PROGRESS', '请求尚未完成')
                await db.commit()
                return replay.safe_result, True
            now = TimezoneUtil.utc_now()
            audit = {
                'create_by': user.user.user_name,
                'update_by': user.user.user_name,
                'create_time': now,
                'update_time': now,
            }
            if action != 'create':
                if folder.del_flag != ('2' if action == 'restore' else '0'):
                    cls.fail('RESOURCE_NOT_FOUND', '目录不存在或状态已变化')
                WorkspaceService.check_revision(folder, payload['revision'])
            if action == 'create':
                parent = int(payload['parentId']) if payload.get('parentId') else None
                await cls.check_target(db, space.space_id, parent, payload['folderKind'])
                await cls.check_name(db, space.space_id, parent, payload['name'])
                folder = await FolderDao.add(
                    db,
                    HfFolder,
                    create_user_id=user.user.user_id,
                    space_id=space.space_id,
                    parent_id=parent,
                    folder_name=payload['name'],
                    normalized_name=normalized_name(payload['name']),
                    description=payload['description'],
                    color=payload['color'],
                    folder_kind=payload['folderKind'],
                    order_num=0,
                    revision=1,
                    del_flag='0',
                    **audit,
                )
            elif action == 'edit':
                if payload.get('name') is not None:
                    await cls.check_name(db, space.space_id, folder.parent_id, payload['name'], folder_id)
                    folder.folder_name, folder.normalized_name = payload['name'], normalized_name(payload['name'])
                for field, attribute in [('description', 'description'), ('color', 'color'), ('orderNum', 'order_num')]:
                    if payload.get(field) is not None:
                        setattr(folder, attribute, payload[field])
            elif action in ('copy', 'move'):
                value = payload.get('parentId' if action == 'move' else 'targetParentId')
                parent = int(value) if value else None
                folder = await cls.transfer_tree(
                    db, user, project_id, target, spaces[target].space_id, role, folder, parent,
                    action == 'move', payload.get('name'), audit,
                )
            elif action == 'restore':
                recycle = await FolderDao.recycle(db, folder_id)
                if recycle is None or recycle.restore_until <= now:
                    cls.fail('RESTORE_EXPIRED', '自助恢复期限已过或回收记录不存在')
                value = payload.get('targetParentId', recycle.original_parent_id)
                parent = int(value) if value else None
                await cls.check_target(db, space.space_id, parent, folder.folder_kind, folder_id)
                await cls.check_name(db, space.space_id, parent, folder.folder_name, folder_id)
                folder.parent_id, folder.del_flag = parent, '0'
                recycle.state, recycle.restored_time, recycle.restored_by = 'restored', now, user.user.user_id
                recycle.revision += 1
                recycle.update_by, recycle.update_time = user.user.user_name, now
            elif action == 'delete':
                children = await FolderDao.siblings(db, space.space_id, folder_id)
                # 将子目录移至父级；冲突时整个删除回滚，绝不递归删除内容。
                for child in children:
                    await cls.check_name(db, space.space_id, folder.parent_id, child.folder_name, folder_id)
                # 先释放活跃名称，避免父子同名时受ORM更新顺序影响。
                folder.del_flag = '2'
                await FolderDao.flush(db)
                await FolderContentService.move_to_parent(
                    db, user, space.space_id, folder_id, folder.parent_id, folder.folder_kind
                )
                for child in children:
                    child.parent_id = folder.parent_id
                    child.revision += 1
                    child.update_by, child.update_time = user.user.user_name, now
                folder.del_flag = '2'
                await FolderDao.add(
                    db,
                    HfRecycleEntry,
                    project_id=project_id,
                    target_kind='folder',
                    target_id=folder_id,
                    original_parent_id=folder.parent_id,
                    deleted_time=now,
                    restore_until=now + timedelta(days=30),
                    actor_id=user.user.user_id,
                    state='active',
                    revision=1,
                    snapshot={'name': folder.folder_name, 'folderKind': folder.folder_kind},
                    **audit,
                )
            if action not in ('create', 'copy') and not cross:
                folder.revision += 1
                folder.update_by, folder.update_time = user.user.user_name, now
            await FolderDao.flush(db)
            result = cls.result(
                folder, target, target_role, user, bool(await FolderDao.siblings(db, folder.space_id, folder.folder_id))
            )
            response = json.loads(ResponseUtil.success(data=result).body)
            if key:
                await ProjectDao.save_idempotency(
                    db,
                    actor_id=user.user.user_id,
                    api_prefix='/api/v1',
                    http_method=methods[action],
                    normalized_path=path,
                    idempotency_key=key,
                    request_hash=digest,
                    state='1',
                    http_status=200,
                    result_type='folder',
                    result_id=str(folder.folder_id),
                    safe_result=response,
                    expires_time=now + timedelta(days=1),
                    completed_time=now,
                    fencing_token=1,
                    **audit,
                )
            await db.commit()
            return response, False
        except Exception:
            await db.rollback()
            raise
