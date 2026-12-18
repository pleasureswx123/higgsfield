"""元素身份、不可变内容及标签在同一授权事务中保存。"""

from datetime import timedelta
from math import ceil
import unicodedata

from common.vo import PageModel
from exceptions.exception import PermissionException
from module_higgsfield.dao.asset_dao import AssetDao
from module_higgsfield.dao.element_dao import ElementDao
from module_higgsfield.dao.folder_dao import FolderDao
from module_higgsfield.dao.project_workspace_dao import WorkspaceDao
from module_higgsfield.entity.do.element_do import HfElement, HfPropertyDefinition
from module_higgsfield.entity.do.review_do import HfReviewEvent
from module_higgsfield.entity.do.folder_do import HfRecycleEntry
from module_higgsfield.entity.vo.element_vo import RevisionContent
from module_higgsfield.service.element_content_service import ElementContentService
from module_higgsfield.service.folder_service import FolderService
from module_higgsfield.service.project_workspace_service import WorkspaceService
from module_higgsfield.service.write_service import WriteService
from utils.time_util import TimezoneUtil

STATUS_CODES = dict(zip(('none', 'working', 'review', 'approved', 'rejected'), '01234'))
STATUS_NAMES = {value: key for key, value in STATUS_CODES.items()}


class ElementService:
    fail = staticmethod(WorkspaceService.conflict)

    @staticmethod
    def result(element, project_id=None):
        return {
            'id': str(element.element_id),
            'spaceId': str(element.space_id),
            'projectId': str(project_id) if project_id else None,
            'name': element.element_name,
            'alias': element.alias,
            'category': element.category,
            'currentRevisionId': str(element.current_revision_id) if element.current_revision_id else None,
            'performerId': str(element.performer_id) if element.performer_id else None,
            'folderId': str(element.folder_id) if element.folder_id else None,
            'workStatus': STATUS_NAMES[element.work_status],
            'revision': str(element.revision),
            'createUserId': str(element.create_user_id),
            'createTime': element.create_time,
        }

    @classmethod
    async def authorized(cls, db, user, element_id, permission, write=False, include_deleted=False):
        project_id = await ElementDao.project_id(db, element_id)
        if project_id is None:
            cls.fail('RESOURCE_NOT_FOUND', '元素不存在或无权访问')
        element = await ElementDao.element(db, element_id)
        project, _, allowed = await WorkspaceService.authorize(
            db, user, project_id, permission, write=write, owner_id=element.create_user_id
        )
        if write:
            element = await ElementDao.element(db, element_id)
        if element.del_flag != '0' and not include_deleted:
            cls.fail('RESOURCE_NOT_FOUND', '元素不存在或已删除')
        return element, project, allowed

    @classmethod
    async def recycle_in_transaction(cls, db, user, element, project_id, now):
        if element.del_flag != '0':
            cls.fail('RESOURCE_REMOVED', '元素已在回收站中')
        await ElementDao.add(
            db,
            HfRecycleEntry,
            project_id=project_id,
            target_kind='element',
            target_id=element.element_id,
            original_parent_id=element.folder_id,
            deleted_time=now,
            restore_until=now + timedelta(days=30),
            actor_id=user.user.user_id,
            state='active',
            revision=1,
            snapshot={
                'name': element.element_name,
                'alias': element.alias,
                'category': element.category,
                'currentRevisionId': str(element.current_revision_id),
            },
            **WriteService.audit(user),
        )
        element.del_flag = '2'

    @classmethod
    async def lifecycle(cls, db, user, element_id, action, payload, key=None):
        path = f'/elements/{element_id}' + ('/restore' if action == 'restore' else '')
        method = 'POST' if action == 'restore' else 'DELETE'
        data = payload.model_dump(by_alias=True)
        try:
            await WriteService.lock(db, user, path, key)
            element, project, _ = await cls.authorized(
                db, user, element_id, 'element:remove', write=True, include_deleted=True
            )
            replay = await WriteService.replay(db, user, path, key, data, method)
            if replay:
                await db.commit()
                return replay, True
            WorkspaceService.check_revision(element, payload.revision)
            await FolderDao.space(db, project.project_id, lock=True)
            now = TimezoneUtil.utc_now()
            if action == 'delete':
                await cls.recycle_in_transaction(db, user, element, project.project_id, now)
            else:
                recycle = await ElementDao.recycle(db, element_id)
                if element.del_flag != '2' or recycle is None:
                    cls.fail('RESOURCE_NOT_REMOVED', '元素不在回收站中')
                if recycle.restore_until <= now:
                    cls.fail('RESTORE_EXPIRED', '自助恢复期限已过，请联系项目管理员')
                parent_id = recycle.original_parent_id
                if parent_id is not None:
                    parent = await FolderDao.get(db, parent_id)
                    if (
                        parent is None
                        or parent.del_flag != '0'
                        or parent.space_id != element.space_id
                        or parent.folder_kind != 'element'
                    ):
                        cls.fail('RESTORE_PARENT_UNAVAILABLE', '原元素目录不可用，请先恢复目录')
                await FolderService.check_target(db, element.space_id, parent_id, 'element')
                element.del_flag, element.folder_id = '0', parent_id
                recycle.state, recycle.restored_time, recycle.restored_by = 'restored', now, user.user.user_id
                recycle.revision += 1
                recycle.update_by, recycle.update_time = user.user.user_name, now
            element.revision += 1
            element.update_by, element.update_time = user.user.user_name, now
            await db.flush()
            return await WriteService.finish(
                db, user, path, key, data, cls.result(element, project.project_id), 'element', element_id, method
            )
        except Exception:
            await db.rollback()
            raise

    @classmethod
    async def trash(cls, db, user, project_id, page_num, page_size):
        project, role, _ = await WorkspaceService.authorize(db, user, project_id, 'project:read')
        scopes = await WorkspaceDao.permission_scopes(db, role, project_id)
        scope = scopes.get('element:remove')
        if scope is None or (role != 'owner' and '*:*:*' not in user.permissions and 'element:remove' not in user.permissions):
            raise PermissionException(message='没有查看元素回收站的权限')
        rows, total = await ElementDao.trash(
            db, project_id, user.user.user_id if scope == 'own' else None, page_num, page_size
        )
        now, items = TimezoneUtil.utc_now(), []
        for entry, element in rows:
            remaining = max(0, ceil((entry.restore_until - now).total_seconds() / 86400))
            can_restore = remaining > 0 and project.status == '0'
            items.append(
                {
                    'id': str(entry.recycle_id),
                    'projectId': str(project_id),
                    'targetKind': 'element',
                    'targetId': str(element.element_id),
                    'name': element.element_name,
                    'alias': element.alias,
                    'category': element.category,
                    'originalParentId': str(entry.original_parent_id) if entry.original_parent_id else None,
                    'deletedTime': entry.deleted_time,
                    'restoreUntil': entry.restore_until,
                    'remainingDays': remaining,
                    'revision': str(element.revision),
                    'canRestore': can_restore,
                    'allowedActions': ['element:restore'] if can_restore else [],
                }
            )
        return PageModel(
            rows=items, pageNum=page_num, pageSize=page_size, total=total, hasNext=page_num * page_size < total
        )

    @classmethod
    async def detail(cls, db, user, element_id):
        element, project, allowed = await cls.authorized(db, user, element_id, 'element:read')
        if project.status != '0':
            allowed = allowed - {'element:edit', 'element:copy', 'element:remove', 'element:configure', 'content:review'}
        result = cls.result(element, project.project_id)
        result['allowedActions'] = sorted(allowed)
        result['projectName'] = project.project_name
        author = await WorkspaceDao.user(db, element.create_user_id)
        result['authorName'] = (author['nick_name'] or author['user_name']) if author and author['del_flag'] == '0' else '已删除用户'
        revision = await ElementContentService.result(db, await ElementDao.revision(db, element.current_revision_id))
        sources = await ElementDao.media_sources(db, [int(item['assetVersionId']) for item in revision['media']])
        # 来源入口遵守素材自身的读取权限，不能沿用元素作者的本人范围。
        if sources:
            _, role, _ = await WorkspaceService.authorize(db, user, project.project_id, 'project:read')
            scopes = await WorkspaceDao.permission_scopes(db, role, project.project_id)
            scope = scopes.get('asset:read')
            if role == 'owner' or '*:*:*' in user.permissions or 'asset:read' in user.permissions:
                revision['sourceAssets'] = {
                    str(version.version_id): {'id': str(asset.asset_id), 'name': asset.asset_name}
                    for version, asset, _ in sources
                    if asset.del_flag == '0' and asset.space_id == element.space_id
                    and (scope == 'project' or (scope == 'own' and asset.create_user_id == user.user.user_id))
                }
        return {'element': result, 'currentRevision': revision}

    @classmethod
    async def listing(cls, db, user, query):
        if '*:*:*' not in user.permissions and 'project:read' not in user.permissions:
            raise PermissionException(message='没有制作平台项目访问权限')
        owner_only = '*:*:*' not in user.permissions and 'element:read' not in user.permissions
        if query.project_id:
            # 列表的本人范围在SQL中按每个对象作者校验，不能用空作者误拒绝 own 读取。
            access = await WorkspaceService.authorize(db, user, int(query.project_id), 'project:read')
            if query.folder_id:
                space = await FolderDao.space(db, int(query.project_id))
                await FolderService.check_target(db, space.space_id, int(query.folder_id), 'element')
        rows, total = await ElementDao.list_elements(db, user.user.user_id, query, STATUS_CODES, owner_only=owner_only)
        items = [{**cls.result(row, project_id), 'projectName': project_name, 'description': description,
                  'label': label or '', 'revisionNo': revision_no}
                 for row, project_id, project_name, description, label, revision_no in rows]
        if query.project_id and rows:
            project, _, project_actions = access
            _, _, own_actions = await WorkspaceService.authorize(
                db, user, int(query.project_id), 'project:read', owner_id=user.user.user_id
            )
            for item, (row, *_) in zip(items, rows):
                actions = own_actions if row.create_user_id == user.user.user_id else project_actions
                if project.status != '0':
                    actions = actions - {'element:edit', 'element:copy', 'element:remove', 'element:configure', 'content:review'}
                item['allowedActions'] = sorted(actions)
        if query.assignment_targets and query.project_id and rows:
            media = await ElementDao.assignment_media(db, [row.current_revision_id for row, *_ in rows])
            assigned = set()
            if query.assignment_version_id and query.assignment_source_id:
                source = int(query.assignment_source_id)
                space = await FolderDao.space(db, source)
                origins = await ElementDao.media_sources(db, [int(query.assignment_version_id)])
                if not space or not origins or origins[0][1].space_id != space.space_id or origins[0][1].del_flag != '0':
                    cls.fail('REFERENCE_UNAVAILABLE', '来源素材不可用')
                await WorkspaceService.authorize(db, user, source, 'asset:read', owner_id=origins[0][1].create_user_id)
                assigned = await ElementDao.assigned_revisions(
                    db, [row.current_revision_id for row, *_ in rows], int(query.assignment_version_id)
                )
            by_revision = {}
            for link, kind in media:
                group = by_revision.setdefault(link.element_revision_id, {'mediaType': kind, 'media': []})
                group['media'].append({
                    'assetVersionId': str(link.asset_version_id), 'ordinal': link.ordinal,
                    'isPrimary': link.is_primary == 'Y',
                })
            for item, (row, *_) in zip(items, rows):
                item['alreadyAssigned'] = row.current_revision_id in assigned
                item['allowedActions'] = ['element:edit'] if 'element:edit' in item['allowedActions'] else []
                item.update(by_revision.get(row.current_revision_id, {'mediaType': None, 'media': []}))
        return PageModel(
            rows=items,
            pageNum=query.page_num,
            pageSize=query.page_size,
            total=total,
            hasNext=query.page_num * query.page_size < total,
        )

    @classmethod
    async def validate_fields(cls, db, user, project_id, payload, element=None):
        if payload.performer_id:
            member = await WorkspaceDao.member(db, project_id, int(payload.performer_id))
            target = await WorkspaceDao.user(db, int(payload.performer_id), lock=True)
            if (
                member is None
                or member.status != '0'
                or target is None
                or target['status'] != '0'
                or target['del_flag'] != '0'
            ):
                cls.fail('PERFORMER_INVALID', '负责人必须是当前有效项目成员')
        previous = STATUS_NAMES[element.work_status] if element else 'none'
        if previous != payload.work_status:
            await WorkspaceService.authorize(
                db,
                user,
                project_id,
                'content:review',
                write=True,
                owner_id=element.create_user_id if element else user.user.user_id,
            )

    @staticmethod
    async def set_status(db, user, element, status):
        previous = STATUS_NAMES[element.work_status]
        if previous != status:
            await ElementDao.add(
                db,
                HfReviewEvent,
                element_id=element.element_id,
                actor_id=user.user.user_id,
                from_status=previous,
                to_status=status,
                **WriteService.audit(user),
            )
            element.work_status = STATUS_CODES[status]

    @classmethod
    async def sync_primary_asset(cls, db, user, project_id, revision):
        media = await ElementDao.revision_media(db, revision.revision_id)
        primary = next((item for item in media if item.is_primary == 'Y'), None)
        if primary is None:
            return None
        sources = await ElementDao.media_sources(db, [primary.asset_version_id])
        if not sources:
            return None
        asset = sources[0][1]
        if asset.media_type not in {'image', 'video'} or asset.del_flag != '0':
            return None
        linked = []
        if asset.is_fictional_person != revision.is_fictional_person:
            await WorkspaceService.authorize(db, user, project_id, 'asset:edit', owner_id=asset.create_user_id)
            asset.is_fictional_person = revision.is_fictional_person
            asset.revision += 1
            asset.update_by, asset.update_time = user.user.user_name, TimezoneUtil.utc_now()
            linked = await ElementContentService.sync_primary_portrait(db, user, project_id, asset, asset.update_time)
        return {'id': str(asset.asset_id), 'revision': str(asset.revision), 'isFictionalPerson': asset.is_fictional_person, 'linkedElements': linked}

    @classmethod
    async def suggest_alias(cls, db, user, project_id, alias):
        await WorkspaceService.authorize(db, user, project_id, 'element:create', owner_id=user.user.user_id)
        space = await FolderDao.space(db, project_id)
        base = alias.strip()
        if not space or not base or any(ord(char) < 32 for char in base):
            cls.fail('INVALID_ALIAS', '请检查元素 ID')
        # 批量检查候选值，截断长名称时保留完整数字后缀，创建事务仍执行唯一性校验。
        start = 1
        while True:
            candidates = []
            for number in range(start, start + 64):
                suffix = f'_{number}' if number > 1 else ''
                candidates.append(base[:100 - len(suffix)] + suffix)
            occupied = await ElementDao.occupied_aliases(db, space.space_id, candidates)
            for candidate in candidates:
                if candidate not in occupied:
                    return {'alias': candidate}
            start += len(candidates)

    @classmethod
    async def create_in_transaction(cls, db, user, payload):
        """调用方须先授权并持有项目写锁；本方法不提交事务。"""
        project_id = int(payload.project_id)
        space = await FolderDao.space(db, project_id, lock=True)
        if await ElementDao.alias_exists(db, space.space_id, payload.alias):
            cls.fail('ALIAS_CONFLICT', '此项目已使用该别名，回收元素的别名也会保留')
        await FolderService.check_target(
            db, space.space_id, int(payload.folder_id) if payload.folder_id else None, 'element'
        )
        await cls.validate_fields(db, user, project_id, payload)
        snapshots = await ElementContentService.validate(db, user, project_id, space.space_id, payload)
        portrait = payload.is_fictional_person
        if portrait is None:
            primary = next((item for item in payload.media if item.is_primary), None)
            sources = await ElementDao.media_sources(db, [int(primary.asset_version_id)]) if primary else []
            portrait = bool(sources and sources[0][1].is_fictional_person)
        if portrait:
            payload = payload.model_copy(update={'category': 'character', 'is_fictional_person': True})
        element = await ElementDao.add(
            db,
            HfElement,
            space_id=space.space_id,
            element_name=payload.name,
            alias=payload.alias,
            category=payload.category,
            create_user_id=user.user.user_id,
            performer_id=int(payload.performer_id) if payload.performer_id else None,
            folder_id=int(payload.folder_id) if payload.folder_id else None,
            **WriteService.audit(user),
        )
        revision = await ElementContentService.append(db, user, element, payload, snapshots, payload.label)
        await cls.set_status(db, user, element, payload.work_status)
        result = {
            'primaryAssetPortrait': await cls.sync_primary_asset(db, user, project_id, revision),
            'element': cls.result(element, project_id),
            'currentRevision': await ElementContentService.result(db, revision),
        }
        return result

    @classmethod
    async def create(cls, db, user, payload, key):
        path, data, project_id = '/elements', payload.model_dump(by_alias=True), int(payload.project_id)
        try:
            await WriteService.lock(db, user, path, key)
            await WorkspaceService.authorize(
                db, user, project_id, 'element:create', write=True, owner_id=user.user.user_id
            )
            replay = await WriteService.replay(db, user, path, key, data)
            if replay:
                await db.commit()
                return replay, True
            result = await cls.create_in_transaction(db, user, payload)
            return await WriteService.finish(db, user, path, key, data, result, 'element', int(result['element']['id']))
        except Exception:
            await db.rollback()
            raise

    @classmethod
    async def assign(cls, db, user, element_id, payload, key):
        """按项目顺序加锁，跨项目副本和元素修订一起提交。"""
        from module_higgsfield.service.element_copy_service import ElementCopyService
        from module_higgsfield.service.folder_content_service import FolderContentService

        path = f'/elements/{element_id}/assign'
        data = payload.model_dump(by_alias=True)
        source, version_id = int(payload.source_project_id), int(payload.asset_version_id)
        try:
            await WriteService.lock(db, user, path, key)
            target = await ElementDao.project_id(db, element_id)
            if target is None:
                cls.fail('RESOURCE_NOT_FOUND', '元素不可用，请重新选择')
            projects = sorted({source, target})
            for pid in projects:
                await WorkspaceDao.lock_project(db, pid)
            await WorkspaceService.require_transfer(db, user, source, target, False)
            element, _, _ = await cls.authorized(db, user, element_id, 'element:edit', write=True)
            spaces = {}
            for pid in projects:
                spaces[pid] = await FolderDao.space(db, pid, lock=True)
                if not spaces[pid]:
                    cls.fail('RESOURCE_NOT_FOUND', '项目空间不可用')
            sources = await ElementDao.media_sources(db, [version_id])
            if not sources or sources[0][1].space_id != spaces[source].space_id:
                cls.fail('REFERENCE_UNAVAILABLE', '来源素材不可用')
            _, asset, _ = sources[0]
            for permission in ('asset:read', 'asset:reference'):
                await WorkspaceService.authorize(db, user, source, permission, owner_id=asset.create_user_id)
            if source != target:
                await WorkspaceService.authorize(db, user, target, 'folder:write', write=True)
                await WorkspaceService.authorize(db, user, target, 'asset:create', write=True, owner_id=user.user.user_id)
            replay = await WriteService.replay(db, user, path, key, data)
            if replay:
                await db.commit()
                return replay, True
            WorkspaceService.check_revision(element, payload.revision)
            WorkspaceService.check_revision(asset, payload.asset_revision)
            if asset.del_flag != '0' or asset.current_version_id != version_id:
                cls.fail('REFERENCE_UNAVAILABLE', '素材已变化，请刷新后重新选择')
            revision = await ElementDao.revision(db, element.current_revision_id)
            if await ElementDao.assigned_revisions(db, [revision.revision_id], version_id):
                cls.fail('ELEMENT_MEDIA_DUPLICATE', '该素材已分配给此元素')
            previous = await ElementContentService.result(db, revision)
            if previous['mediaType'] and previous['mediaType'] != asset.media_type:
                cls.fail('ELEMENT_MEDIA_TYPE_MIXED', '请选择相同媒体类型的元素')
            if source != target:
                entry = await AssetDao.asset_entry(db, asset.asset_id)
                if not entry or entry.space_id != spaces[source].space_id:
                    cls.fail('REFERENCE_UNAVAILABLE', '来源素材已移除')
                _, copied = await FolderContentService.copy_asset(
                    db, user, asset, entry, element.space_id, None, WriteService.audit(user)
                )
                await ElementCopyService.evidence(db, user, 'asset', source, version_id, target, copied.version_id)
                version_id = copied.version_id
            media = previous['media']
            if not media and asset.media_type in ('image', 'video') and (
                bool(asset.is_fictional_person) != bool(revision.is_fictional_person)
            ):
                cls.fail('ELEMENT_PORTRAIT_MISMATCH', '素材与空元素的人物性质不同，请先编辑元素的人物性质')
            ordinal = max((item['ordinal'] for item in media), default=-1) + 1
            content = RevisionContent(
                description=revision.description, isFictionalPerson=revision.is_fictional_person,
                propertyValues=previous['propertyValues'],
                media=[*media, {'assetVersionId': str(version_id), 'ordinal': ordinal, 'isPrimary': not media}],
            )
            await ElementContentService.validate(db, user, target, element.space_id, content, revision.revision_id)
            updated = await ElementContentService.append(
                db, user, element, content, revision.property_snapshot, previous['label']
            )

            element.revision += 1
            element.update_by, element.update_time = user.user.user_name, TimezoneUtil.utc_now()
            await db.flush()
            result = {'element': cls.result(element, target), 'currentRevision': await ElementContentService.result(db, updated)}
            return await WriteService.finish(db, user, path, key, data, result, 'element', element_id)
        except Exception:
            await db.rollback()
            raise

    @classmethod
    async def mutate(cls, db, user, element_id, action, payload, key=None):
        path = f'/elements/{element_id}' + ('' if action == 'patch' else '/' + action)
        method, data = (
            ('PATCH' if action == 'patch' else 'POST'),
            payload.model_dump(by_alias=True, exclude_unset=action == 'patch'),
        )
        try:
            await WriteService.lock(db, user, path, key)
            element, project, _ = await cls.authorized(db, user, element_id, 'element:edit', write=True)
            if action == 'move':
                await WorkspaceService.authorize(db, user, project.project_id, 'folder:write')
                await WorkspaceService.authorize(
                    db, user, project.project_id, 'element:read', owner_id=element.create_user_id
                )
            replay = await WriteService.replay(db, user, path, key, data, method)
            if replay:
                await db.commit()
                return replay, True
            WorkspaceService.check_revision(element, payload.revision)
            if action in ('patch', 'save'):
                if 'alias' in data and await ElementDao.alias_exists(db, element.space_id, payload.alias, element_id):
                    cls.fail('ALIAS_CONFLICT', '此项目已使用该别名')
                for field, column in (('name', 'element_name'), ('alias', 'alias'), ('category', 'category')):
                    if field in data:
                        setattr(element, column, getattr(payload, field))
            revision = await ElementDao.revision(db, element.current_revision_id)
            if action == 'patch' and element.category != 'character' and revision.is_fictional_person:
                # 身份接口修改类型也要留下新修订，不能让新场景引用继续走人物注册或改写旧引用。
                previous = await ElementContentService.result(db, revision)
                content = RevisionContent(
                    description=revision.description, isFictionalPerson=False,
                    media=previous['media'], propertyValues=previous['propertyValues'],
                )
                revision = await ElementContentService.append(
                    db, user, element, content, revision.property_snapshot, previous['label']
                )
            if action in ('save', 'revisions'):
                payload = payload.model_copy(update={'is_fictional_person': element.category == 'character' and (
                    revision.is_fictional_person if payload.is_fictional_person is None else payload.is_fictional_person
                )})
                if action == 'save':
                    await cls.validate_fields(db, user, project.project_id, payload, element)
                    element.performer_id = int(payload.performer_id) if payload.performer_id else None
                    await cls.set_status(db, user, element, payload.work_status)
                snapshots = await ElementContentService.validate(
                    db, user, project.project_id, element.space_id, payload, revision.revision_id
                )
                previous = await ElementContentService.result(db, revision)
                media = sorted(
                    [item.model_dump(by_alias=True) for item in payload.media], key=lambda item: item['ordinal']
                )
                changed = (
                    revision.description != payload.description
                    or revision.is_fictional_person != payload.is_fictional_person
                    or revision.property_snapshot != snapshots
                    or previous['media'] != media
                )
                if changed:
                    revision = await ElementContentService.append(
                        db, user, element, payload, snapshots, payload.label if action == 'save' else ''
                    )
                elif action == 'save':
                    label = await ElementDao.label(db, revision.revision_id)
                    if label.label != payload.label:
                        label.label, label.revision = payload.label, label.revision + 1
                        label.update_user_id, label.update_by, label.update_time = (
                            user.user.user_id,
                            user.user.user_name,
                            TimezoneUtil.utc_now(),
                        )
            elif action == 'move':
                folder_id = int(payload.folder_id) if payload.folder_id else None
                await FolderService.check_target(db, element.space_id, folder_id, 'element')
                element.folder_id = folder_id
            element.revision += 1
            element.update_by, element.update_time = user.user.user_name, TimezoneUtil.utc_now()
            await db.flush()
            portrait = await cls.sync_primary_asset(db, user, project.project_id, revision) if action in ('save', 'revisions') or (action == 'patch' and 'category' in data) else None
            result = cls.result(element, project.project_id)
            if action == 'save':
                result = {'element': result, 'primaryAssetPortrait': portrait, 'currentRevision': await ElementContentService.result(db, revision)}
            elif action == 'revisions':
                result = await ElementContentService.result(db, revision)
            return await WriteService.finish(db, user, path, key, data, result, 'element', element_id, method)
        except Exception:
            await db.rollback()
            raise

    @classmethod
    async def revisions(cls, db, user, element_id, page_num, page_size):
        await cls.authorized(db, user, element_id, 'element:read')
        rows, total = await ElementDao.revisions(db, element_id, page_num, page_size)
        return PageModel(
            rows=[await ElementContentService.result(db, row) for row in rows],
            pageNum=page_num,
            pageSize=page_size,
            total=total,
            hasNext=page_num * page_size < total,
        )

    @classmethod
    async def label(cls, db, user, revision_id, payload, key=None):
        path, data = f'/element-revisions/{revision_id}/label', payload.model_dump(by_alias=True)
        try:
            await WriteService.lock(db, user, path, key)
            revision = await ElementDao.revision(db, revision_id)
            if revision is None:
                cls.fail('RESOURCE_NOT_FOUND', '修订不存在或无权访问')
            element, _, _ = await cls.authorized(db, user, revision.element_id, 'element:edit', write=True)
            replay = await WriteService.replay(db, user, path, key, data, 'PATCH')
            if replay:
                await db.commit()
                return replay, True
            label = await ElementDao.label(db, revision_id)
            WorkspaceService.check_revision(label, payload.revision)
            label.label, label.revision = payload.label, label.revision + 1
            label.update_user_id = user.user.user_id
            label.update_by, label.update_time = user.user.user_name, TimezoneUtil.utc_now()
            # 标签独立版本用于精确编辑；身份版本同时推进，防旧详情整表单覆盖新标签。
            element.revision += 1
            element.update_by, element.update_time = label.update_by, label.update_time
            await db.flush()
            result = {'elementRevisionId': str(revision_id), 'label': label.label, 'revision': str(label.revision)}
            return await WriteService.finish(
                db, user, path, key, data, result, 'element_revision_label', label.label_id, 'PATCH'
            )
        except Exception:
            await db.rollback()
            raise

    @staticmethod
    def property_result(row):
        return {
            'id': str(row.property_id),
            'propertyKey': row.property_key,
            'versionNo': row.version_no,
            'name': row.property_name,
            'valueType': row.value_type,
            'options': row.options,
        }

    @classmethod
    async def definitions(cls, db, user, project_id, page_num, page_size):
        await WorkspaceService.authorize(db, user, project_id, 'element:read')
        space = await FolderDao.space(db, project_id)
        rows, total = await ElementDao.definitions(db, space.space_id, page_num, page_size)
        return PageModel(
            rows=[cls.property_result(row) for row in rows],
            pageNum=page_num,
            pageSize=page_size,
            total=total,
            hasNext=page_num * page_size < total,
        )

    @classmethod
    async def write_definition(cls, db, user, payload, key, project_id=None, definition_id=None):
        path = (
            f'/property-definitions/{definition_id}/versions'
            if definition_id
            else f'/projects/{project_id}/property-definitions'
        )
        data = payload.model_dump(by_alias=True)
        try:
            await WriteService.lock(db, user, path, key)
            previous = await ElementDao.definition(db, definition_id) if definition_id else None
            if definition_id:
                if previous is None:
                    cls.fail('RESOURCE_NOT_FOUND', '属性定义不存在或无权访问')
                project_id = await ElementDao.space_project(db, previous.space_id)
            await WorkspaceService.authorize(db, user, project_id, 'element:configure', write=True)
            replay = await WriteService.replay(db, user, path, key, data)
            if replay:
                await db.commit()
                return replay, True
            space = await FolderDao.space(db, project_id, lock=True)
            property_key = previous.property_key if previous else payload.property_key
            latest = await ElementDao.latest_definition(db, space.space_id, property_key)
            if latest and not previous:
                cls.fail('PROPERTY_KEY_CONFLICT', '属性键已存在，请创建定义的新版本')
            if previous and latest.property_id != previous.property_id:
                cls.fail('VERSION_CONFLICT', '属性定义已有新版本，请重新加载')
            def normalized_name(value):
                return ''.join(unicodedata.normalize('NFKC', value).split()).lower()

            name = normalized_name(payload.name)
            if name in {'分类', '人物性质', '虚构人物', '名称', '版本', '元素id', '描述', '负责人', '状态'}:
                cls.fail('PROPERTY_NAME_CONFLICT', '此名称与内置字段重复，请换一个属性名称')
            # 在项目空间锁内检查最新定义，避免并发创建同名属性。
            page = 1
            while True:
                definitions, total = await ElementDao.definitions(db, space.space_id, page, 100)
                if any(item.property_key != property_key and normalized_name(item.property_name) == name for item in definitions):
                    cls.fail('PROPERTY_NAME_CONFLICT', '已存在同名属性，请换一个属性名称')
                if page * 100 >= total:
                    break
                page += 1
            row = await ElementDao.add(
                db,
                HfPropertyDefinition,
                space_id=space.space_id,
                property_key=property_key,
                version_no=latest.version_no + 1 if latest else 1,
                property_name=payload.name,
                value_type=payload.value_type,
                options=payload.options,
                **WriteService.audit(user),
            )
            return await WriteService.finish(
                db, user, path, key, data, cls.property_result(row), 'property_definition', row.property_id
            )
        except Exception:
            await db.rollback()
            raise
