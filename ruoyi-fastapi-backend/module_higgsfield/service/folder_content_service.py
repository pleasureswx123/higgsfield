from exceptions.exception import PermissionException
from module_higgsfield.dao.element_dao import ElementDao
from module_higgsfield.entity.vo.element_vo import ElementCopy
from module_higgsfield.dao.asset_dao import AssetDao
from module_higgsfield.entity.do.asset_do import HfAsset, HfAssetVersion, HfFolderEntry
from module_higgsfield.service.project_workspace_service import WorkspaceService
from module_higgsfield.service.write_service import WriteService


class FolderContentService:
    """目录内容复制产生新身份并固定来源版本，不复制NAS字节。"""

    @staticmethod
    async def move_to_parent(db, user, space_id, folder_id, parent_id, kind='media'):
        audit = WriteService.audit(user)
        if kind == 'element':
            for element in await ElementDao.in_folder(db, space_id, folder_id):
                element.folder_id = parent_id
                element.revision += 1
                element.update_by, element.update_time = audit['update_by'], audit['update_time']
            return
        for entry in await AssetDao.entries(db, space_id, folder_id):
            entry.folder_id = parent_id
            entry.revision += 1
            entry.update_by, entry.update_time = audit['update_by'], audit['update_time']

    @staticmethod
    async def transfer_contents(db, user, project, target, folder, target_space, destination, moving, audit, *,
                                check_only=False, preview=None):
        from module_higgsfield.service.asset_lifecycle_service import AssetLifecycleService
        from module_higgsfield.service.element_copy_service import ElementCopyService

        cross = project != target
        if folder.folder_kind == 'element':
            for element in await ElementDao.in_folder(db, folder.space_id, folder.folder_id):
                if moving and not cross:
                    for code in ('element:read', 'element:edit'):
                        await WorkspaceService.authorize(db, user, project, code, owner_id=element.create_user_id)
                    continue
                payload = ElementCopy(
                    sourceRevisionId=str(element.current_revision_id), targetProjectId=str(target),
                    targetFolderId=str(destination) if destination else None, alias=element.alias, autoAlias=True,
                    moveRevision=str(element.revision) if moving else None,
                )
                await ElementCopyService.copy_in_transaction(db, user, element.element_id, payload, check_only=check_only)
            return
        checked = set()
        for entry, asset in await AssetDao.folder_assets(db, folder.space_id, folder.folder_id):
            if not asset or asset.space_id != folder.space_id:
                WorkspaceService.conflict('FOLDER_CONTENT_NOT_READY', '文件夹中有无法确认归属的内容，操作已取消')
            if asset.del_flag != '0':
                continue
            # 同一目录内授权只区分本人和他人。缓存仅在本次遍历有效，提交时仍重新校验。
            own = asset.create_user_id == user.user.user_id
            if own not in checked:
                await FolderContentService.authorize_asset(db, user, project, target, asset, moving)
                checked.add(own)
            if moving and not cross:
                continue
            reused = None
            if cross:
                reused = await FolderContentService.reuse_transfer_asset(
                    db, user, target, target_space, asset, destination, audit, check_only=check_only,
                    copying_folder=not moving, preview=preview,
                )
            if check_only:
                continue
            if not reused:
                _, version = await FolderContentService.copy_asset(db, user, asset, entry, target_space, destination, audit)
            if cross and not reused:
                await ElementCopyService.evidence(
                    db, user, 'asset', project, asset.current_version_id, target, version.version_id
                )
            if moving:
                now = audit['update_time']
                await AssetLifecycleService.recycle_in_transaction(db, user, project, asset, entry, now, moved_to=target)
                asset.revision += 1
                asset.update_by, asset.update_time = user.user.user_name, now

    @staticmethod
    async def matching_asset(db, user, target, space_id, version_id, *, current_only=False):
        match = await AssetDao.matching_version(db, space_id, version_id, current_only=current_only)
        for code in ('asset:read', 'asset:reference'):
            await WorkspaceService.authorize(
                db, user, target, code, owner_id=match[1].create_user_id if match else user.user.user_id
            )
        return match

    @staticmethod
    async def reuse_transfer_asset(db, user, target, space_id, source, destination, audit, *,
                                   check_only=False, copying_folder=False, preview=None):
        """移动和整夹复制都只匹配当前版，复制时仅归位未整理的元素附带素材。"""
        match = await FolderContentService.matching_asset(
            db, user, target, space_id, source.current_version_id, current_only=True
        )
        if not match:
            return None
        version, asset, entry = match
        if copying_folder:
            relocate = await AssetDao.is_untouched_element_media(db, target, entry, version.version_id)
            if preview is not None:
                preview['relocateCount' if relocate else 'keepCount'] += 1
            if not relocate:
                return entry
        # 文件夹预检时目标子目录尚未创建，正式操作会将已有条目放进新目录。
        if check_only or entry.folder_id != destination:
            try:
                await WorkspaceService.authorize(db, user, target, 'asset:edit', owner_id=asset.create_user_id)
            except PermissionException as exc:
                raise PermissionException(message='无权调整目标项目中已有素材的位置，请联系目标项目负责人。') from exc
            if not check_only:
                entry.folder_id = destination
                entry.revision += 1
                entry.update_by, entry.update_time = audit['update_by'], audit['update_time']
        return entry

    @staticmethod
    async def authorize_asset(db, user, project, target, asset, moving):
        cross = project != target
        if cross or not moving:
            await WorkspaceService.authorize(db, user, target, 'asset:create', write=True, owner_id=user.user.user_id)
        permissions = ['asset:read']
        if moving:
            permissions.append('asset:edit')
            if cross:
                permissions.append('asset:remove')
        if cross or not moving:
            permissions.append('asset:reference')
        for code in permissions:
            await WorkspaceService.authorize(db, user, project, code, owner_id=asset.create_user_id)

    @staticmethod
    async def copy_asset(db, user, source, entry, space_id, target_id, audit):
        """调用者已核验来源、目标权限和目录，在同一事务中复制当前版本。"""
        version = await AssetDao.version(db, source.current_version_id)
        if version is None or version.asset_id != source.asset_id:
            WorkspaceService.conflict('FILE_NOT_READY', '来源素材版本不可用')
        file = await AssetDao.file(db, version.file_id)
        if not file or file.state != '1':
            WorkspaceService.conflict('FILE_NOT_READY', '目录内容尚未归档，不能复制')
        copied = await AssetDao.add(
            db,
            HfAsset,
            space_id=space_id,
            asset_name=source.asset_name,
            media_type=source.media_type,
            is_fictional_person=source.is_fictional_person,
            create_user_id=user.user.user_id,
            revision=1,
            del_flag='0',
            **audit,
        )
        copied_version = await AssetDao.add(
            db,
            HfAssetVersion,
            asset_id=copied.asset_id,
            version_no=1,
            file_id=file.file_id,
            create_user_id=user.user.user_id,
            media_metadata=version.media_metadata,
            source_asset_version_id=version.version_id,
            **audit,
        )
        copied.current_version_id = copied_version.version_id
        copied_entry = await AssetDao.add(
            db,
            HfFolderEntry,
            space_id=space_id,
            folder_id=target_id,
            asset_id=copied.asset_id,
            revision=1,
            order_num=entry.order_num,
            **audit,
        )

        return copied_entry, copied_version
