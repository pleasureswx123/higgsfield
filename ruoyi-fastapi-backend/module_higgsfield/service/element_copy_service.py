"""双向授权后整体复制固定修订；两项目按ID顺序加锁避免反向复制死锁。"""

from uuid import uuid4
from module_higgsfield.service.folder_service import FolderService
from utils.time_util import TimezoneUtil
from module_higgsfield.dao.element_dao import ElementDao
from module_higgsfield.dao.asset_dao import AssetDao
from module_higgsfield.service.folder_content_service import FolderContentService
from module_higgsfield.dao.folder_dao import FolderDao
from module_higgsfield.dao.project_workspace_dao import WorkspaceDao
from module_higgsfield.entity.do.asset_do import HfAsset, HfAssetVersion, HfFolderEntry
from module_higgsfield.entity.do.audit_do import HfAuditLog
from module_higgsfield.entity.do.copy_do import HfContentCopy
from module_higgsfield.entity.do.element_do import HfElement, HfPropertyDefinition
from module_higgsfield.entity.vo.element_vo import RevisionContent
from module_higgsfield.service.element_content_service import ElementContentService
from module_higgsfield.service.element_service import ElementService
from module_higgsfield.service.project_workspace_service import WorkspaceService
from module_higgsfield.service.write_service import WriteService


class ElementCopyService:
    fail = staticmethod(WorkspaceService.conflict)

    @classmethod
    async def copy(cls, db, user, element_id, payload, key):
        path, data = f'/elements/{element_id}/copy', payload.model_dump(by_alias=True, exclude={'target_folder_id', 'move_revision', 'auto_alias'})
        if payload.target_folder_id or payload.move_revision or payload.auto_alias:
            data = payload.model_dump(by_alias=True)
        try:
            await WriteService.lock(db, user, path, key)
            copied, replay = await cls.copy_in_transaction(db, user, element_id, payload, path, key, data)
            if replay:
                await db.commit()
                return replay, True
            target_project = int(payload.target_project_id)
            return await WriteService.finish(
                db, user, path, key, data, ElementService.result(copied, target_project), 'element', copied.element_id
            )
        except Exception:
            await db.rollback()
            raise

    @classmethod
    async def copy_in_transaction(cls, db, user, element_id, payload, path=None, key=None, data=None, *, check_only=False):
        """文件夹整体操作复用逐个元素的授权和复制，锁、幂等及提交由外层统一管理。"""
        nested = path is None
        source_project = await ElementDao.project_id(db, element_id)
        target_project = int(payload.target_project_id)
        if source_project is None:
            cls.fail('RESOURCE_NOT_FOUND', '来源元素不存在或无权访问')
        moving = payload.move_revision is not None
        if not nested:
            for project_id in sorted({source_project, target_project}):
                await WorkspaceDao.lock_project(db, project_id)
            await WorkspaceService.require_transfer(db, user, source_project, target_project, moving)
        source, _, _ = await ElementService.authorized(db, user, element_id, 'element:read', include_deleted=moving)
        if source_project != target_project or payload.target_folder_id is not None:
            await WorkspaceService.authorize(db, user, target_project, 'folder:write', write=True)
        if moving:
            await WorkspaceService.authorize(db, user, source_project, 'folder:write', write=True)
            if source_project == target_project:
                cls.fail('INVALID_TARGET', '同项目请使用目录移动')
            for permission in ('element:edit', 'element:remove'):
                await WorkspaceService.authorize(db, user, source_project, permission, write=True,
                                                 owner_id=source.create_user_id)
        await WorkspaceService.authorize(db, user, source_project, 'element:copy', owner_id=source.create_user_id)
        await WorkspaceService.authorize(
            db, user, target_project, 'element:create', write=True, owner_id=user.user.user_id
        )
        revision = await ElementDao.revision(db, int(payload.source_revision_id))
        if revision is None or revision.element_id != element_id:
            cls.fail('REFERENCE_UNAVAILABLE', '指定修订不属于来源元素')
        content_data = await ElementContentService.result(db, revision)
        content = RevisionContent(
            description=revision.description,
            isFictionalPerson=revision.is_fictional_person,
            propertyValues=content_data['propertyValues'],
            media=content_data['media'],
        )
        # 每次重放仍复核来源媒体使用权，不能借旧响应绕过撤权。
        await ElementContentService.validate(
            db, user, source_project, source.space_id, content,
            previous_revision_id=revision.revision_id if moving else None,
        )
        sources = await ElementDao.media_sources(db, [int(item.asset_version_id) for item in content.media])
        for _, asset, _ in sources:
            for permission in ('asset:read', 'asset:reference'):
                await WorkspaceService.authorize(
                    db, user, source_project, permission, owner_id=asset.create_user_id
                )
        if sources and target_project != source_project:
            await WorkspaceService.authorize(
                db, user, target_project, 'asset:create', write=True, owner_id=user.user.user_id
            )
        version_map = {}
        if target_project != source_project and sources:
            target_space = await FolderDao.space(db, target_project)
            if not target_space:
                cls.fail('RESOURCE_NOT_FOUND', '目标素材空间不可用')
            for version, asset, _ in sources:
                match = await FolderContentService.matching_asset(
                    db, user, target_project, target_space.space_id, version.version_id
                )
                if match:
                    version_map[str(version.version_id)] = str(match[0].version_id)
                elif moving and asset.del_flag != '0':
                    # 先移动素材时只带走当前版。元素固定的旧版仅允许向同一目的地补齐。
                    recycled = await AssetDao.recycle(db, asset.asset_id)
                    if not (recycled and recycled.project_id == source_project
                            and recycled.snapshot.get('movedToProjectId') == str(target_project)
                            and recycled.restore_until > TimezoneUtil.utc_now()
                            and version.version_id != asset.current_version_id):
                        cls.fail('REFERENCE_UNAVAILABLE', '目标项目没有对应版本，请先恢复来源素材再移动元素')
        if check_only:
            return None, None
        if not nested:
            replay = await WriteService.replay(db, user, path, key, data)
            if replay:
                return None, replay
        if moving:
            WorkspaceService.check_revision(source, payload.move_revision)
            if source.current_revision_id != revision.revision_id or source.del_flag != '0':
                cls.fail('REFERENCE_UNAVAILABLE', '来源元素已变化，请刷新后重试')
        # 项目锁已按序持有，空间锁也按序取得。
        spaces = {}
        for project_id in sorted({source_project, target_project}):
            spaces[project_id] = await FolderDao.space(db, project_id, lock=True)
        target_space = spaces[target_project]
        folder_id = int(payload.target_folder_id) if payload.target_folder_id else None
        if folder_id:
            await FolderService.check_target(db, target_space.space_id, folder_id, 'element')
        alias = payload.alias
        if payload.auto_alias:
            alias = (await ElementService.suggest_alias(db, user, target_project, alias))['alias']
        elif await ElementDao.alias_exists(db, target_space.space_id, alias):
            cls.fail('ALIAS_CONFLICT', '目标项目已使用该别名')
        audit = WriteService.audit(user)
        if source_project != target_project:
            for version, asset, file in sources:
                if str(version.version_id) in version_map:
                    continue
                copied_asset = await ElementDao.add(
                    db,
                    HfAsset,
                    space_id=target_space.space_id,
                    asset_name=asset.asset_name,
                    media_type=asset.media_type,
                    is_fictional_person=asset.is_fictional_person,
                    create_user_id=user.user.user_id,
                    **audit,
                )
                copied_version = await ElementDao.add(
                    db,
                    HfAssetVersion,
                    asset_id=copied_asset.asset_id,
                    version_no=1,
                    file_id=file.file_id,
                    source_asset_version_id=version.version_id,
                    media_metadata=version.media_metadata,
                    create_user_id=user.user.user_id,
                    **audit,
                )
                copied_asset.current_version_id = copied_version.version_id
                entry = await ElementDao.add(
                    db, HfFolderEntry, space_id=target_space.space_id, asset_id=copied_asset.asset_id, **audit
                )
                # 只标记本次随元素自动补齐的素材，不能将用户主动复制的根目录素材算作待归档。
                await AssetDao.add(
                    db, HfAuditLog, actor_kind='user', actor_id=user.user.user_id,
                    project_id=target_project, object_type='folder_entry', object_id=str(entry.entry_id),
                    action='element_media_auto_added', request_id=str(uuid4()),
                    before_after={'versionId': str(copied_version.version_id), 'entryRevision': str(entry.revision)},
                    **audit,
                )
                version_map[str(version.version_id)] = str(copied_version.version_id)
                await cls.evidence(
                    db, user, 'asset', source_project, version.version_id, target_project, copied_version.version_id
                )
            values = []
            for snapshot in revision.property_snapshot:
                definition = await cls.target_definition(db, user, target_space.space_id, source_project, snapshot)
                values.append(
                    {
                        'definitionId': str(definition.property_id),
                        'definitionVersion': definition.version_no,
                        'value': snapshot['value'],
                    }
                )
            content.property_values = RevisionContent(propertyValues=values).property_values
            for media in content.media:
                media.asset_version_id = version_map[media.asset_version_id]
        # 新媒体均来自已授权的源版本；不额外要求目标下载或全项目读取权限。
        snapshots = revision.property_snapshot
        if source_project != target_project:
            snapshots = []
            for value in content.property_values:
                definition = await ElementDao.definition(db, int(value.definition_id))
                snapshots.append(
                    {
                        'definitionId': str(definition.property_id),
                        'definitionVersion': definition.version_no,
                        'propertyKey': definition.property_key,
                        'name': definition.property_name,
                        'valueType': definition.value_type,
                        'options': definition.options,
                        'value': value.value,
                    }
                )
            snapshots.sort(key=lambda item: item['propertyKey'])
        copied = await ElementDao.add(
            db,
            HfElement,
            space_id=target_space.space_id,
            element_name=payload.name or source.element_name,
            alias=alias,
            folder_id=folder_id,
            category=source.category,
            create_user_id=user.user.user_id,
            **audit,
        )
        copied_revision = await ElementContentService.append(
            db, user, copied, content, snapshots, content_data['label']
        )
        await cls.evidence(
            db, user, 'element', source_project, revision.revision_id, target_project, copied_revision.revision_id
        )
        if moving:
            now = TimezoneUtil.utc_now()
            await ElementService.recycle_in_transaction(db, user, source, source_project, now)
            source.revision += 1
            source.update_by, source.update_time = user.user.user_name, now
            await db.flush()
        return copied, None

    @staticmethod
    async def evidence(db, user, kind, source_project, source_version, target_project, target_version):
        await ElementDao.add(
            db,
            HfContentCopy,
            target_kind=kind,
            source_project_id=source_project,
            source_version_id=source_version,
            target_project_id=target_project,
            target_version_id=target_version,
            actor_id=user.user.user_id,
            **WriteService.audit(user),
        )

    @classmethod
    async def target_definition(cls, db, user, space_id, source_project, snapshot):
        def matches(row):
            return (
                row.property_name == snapshot['name']
                and row.value_type == snapshot['valueType']
                and row.options == snapshot['options']
            )

        property_key = snapshot['propertyKey']
        existing = await ElementDao.latest_definition(db, space_id, property_key)
        if existing and matches(existing):
            return existing
        if existing:
            # 同名但不兼容时创建独立来源键，不发布或覆盖目标已有属性定义。
            property_key = f'copy_{source_project}_{snapshot["definitionId"]}'
            existing = await ElementDao.latest_definition(db, space_id, property_key)
            if existing and matches(existing):
                return existing
            if existing:
                property_key += '_' + uuid4().hex[:12]
        return await ElementDao.add(
            db,
            HfPropertyDefinition,
            space_id=space_id,
            property_key=property_key,
            version_no=1,
            property_name=snapshot['name'],
            value_type=snapshot['valueType'],
            options=snapshot['options'],
            **WriteService.audit(user),
        )
