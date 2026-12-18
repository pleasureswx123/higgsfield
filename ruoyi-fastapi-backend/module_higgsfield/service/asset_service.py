from module_higgsfield.service.reference_stream_service import reference_stream_fields
from module_higgsfield.service.stored_media_service import StoredMediaService
from module_higgsfield.entity.vo.project_workspace_vo import CreatorPage
from module_higgsfield.dao.asset_dao import AssetDao
from module_higgsfield.dao.generation_read_dao import GenerationReadDao
from module_higgsfield.dao.model_catalog_dao import ModelCatalogDao
from module_higgsfield.service.reference_rendition_cache import cached_image
from module_higgsfield.service.video_reference_padding import requires_copy, upload_policy
from module_higgsfield.dao.comment_dao import CommentDao
from module_higgsfield.dao.folder_dao import FolderDao
from module_higgsfield.dao.project_workspace_dao import WorkspaceDao
from module_higgsfield.entity.do.asset_do import HfAsset, HfAssetVersion, HfFolderEntry, HfUploadBinding
from module_higgsfield.service.folder_service import FolderService
from module_higgsfield.service.project_workspace_service import WorkspaceService
from module_higgsfield.service.upload_service import UploadService
from module_higgsfield.service.write_service import WriteService
from utils.time_util import TimezoneUtil
from uuid import uuid4
from zipfile import BadZipFile
from xml.etree.ElementTree import ParseError
from module_higgsfield.entity.do.audit_do import HfAuditLog
from module_higgsfield.entity.vo.asset_formats import asset_media_type
from starlette.concurrency import run_in_threadpool
from module_higgsfield.service.storage_service import StorageService
from module_higgsfield.service.docx_content_service import DocxContentService
from module_higgsfield.service.pptx_content_service import PptxContentService


class AssetService:
    """素材身份、不可变版本和唯一上传绑定在同一事务提交。"""

    fail = WorkspaceService.conflict

    @classmethod
    async def document_text(cls, db, user, version_id, storage=None):
        """只返回正文字符串，不解析HTML，也不执行Office内容。"""
        version = await AssetDao.version(db, version_id)
        if version is None:
            cls.fail('RESOURCE_NOT_FOUND', '素材版本不存在或无权访问')
        project_id = await AssetDao.project_id(db, version.asset_id)
        asset = await AssetDao.asset(db, version.asset_id)
        if project_id is None or asset is None:
            cls.fail('RESOURCE_NOT_FOUND', '素材不存在或无权访问')
        await WorkspaceService.authorize(db, user, project_id, 'asset:read', owner_id=asset.create_user_id)
        file = await AssetDao.file(db, version.file_id)
        if asset.del_flag != '0' or file is None or file.state != '1':
            cls.fail('FILE_NOT_READY', '文件不可用或素材已删除')
        mime, key, size = file.mime_type, file.storage_key, file.byte_size
        if mime not in {DocxContentService.mime, PptxContentService.mime, 'text/plain', 'text/markdown', 'text/html'}:
            cls.fail('DOCUMENT_PREVIEW_UNSUPPORTED', '该格式不支持文本预览')
        limit = 64 * 1024 * 1024
        if size > limit:
            cls.fail('DOCUMENT_PREVIEW_TOO_LARGE', '文档过大，请下载后查看')
        await db.rollback()
        storage = storage or StorageService()

        def extract():
            with storage.open_key(key) as handle:
                body = handle.read(limit + 1)
            if len(body) != size or len(body) > limit:
                raise ValueError('文档大小异常')
            if mime == DocxContentService.mime:
                sections = ['\n'.join(DocxContentService.paragraphs(body, max_bytes=limit))]
            elif mime == PptxContentService.mime:
                sections = PptxContentService.slides(body, max_bytes=limit)
            else:
                sections = [body.decode('utf-8-sig')]
            if sum(map(len, sections)) > 2000000:
                raise ValueError('预览文本超限')
            return {'versionId': str(version_id), 'mimeType': mime, 'sections': sections}

        try:
            return await run_in_threadpool(extract)
        except (ValueError, OSError, LookupError, BadZipFile, ParseError):
            cls.fail('DOCUMENT_PREVIEW_UNAVAILABLE', '无法读取文档正文，请下载原文件查看')

    @staticmethod
    def allowed_actions(project, role, scopes, user, asset):
        return sorted(
            code for code in ('asset:edit', 'asset:remove', 'content:review')
            if project.status == '0'
            and (scopes.get(code) == 'project' or (scopes.get(code) == 'own' and asset.create_user_id == user.user.user_id))
            and (role == 'owner' or '*:*:*' in user.permissions or code in user.permissions)
        )

    @classmethod
    async def library(cls, db, user, project_id, query):
        project, role, _ = await WorkspaceService.authorize(db, user, project_id, 'asset:read')
        scopes = await WorkspaceDao.permission_scopes(db, role, project_id)
        space = await FolderDao.space(db, project_id)
        if query.folder_id:
            await FolderService.check_target(db, space.space_id, int(query.folder_id), 'media')
        rows, total = await AssetDao.library(db, space.space_id, query, user.user.user_id)
        can_read_comments = 'comment:read' in scopes and (role == 'owner' or '*:*:*' in user.permissions or 'comment:read' in user.permissions)
        comment_counts = await CommentDao.asset_version_counts(db, [asset.current_version_id for asset, _ in rows]) if can_read_comments else {}
        stages = {}
        if 'generation:read' in scopes and (role == 'owner' or '*:*:*' in user.permissions or 'generation:read' in user.permissions):
            stages = await GenerationReadDao.asset_stages(db, [a.current_version_id for a, _ in rows if a.media_type == 'video'],
                project_id, None if scopes['generation:read'] == 'project' else user.user.user_id)
        generated = await AssetDao.generated_versions(db, space.space_id, [a.current_version_id for a, _ in rows])
        creators = await WorkspaceDao.creator_names(db, AssetDao.creator_ids(space.space_id))
        items = []
        for asset, entry in rows:
            result = await cls.result(db, asset)
            result['author'] = {'displayName': creators.get(str(asset.create_user_id), '已删除用户')}
            result['generated'] = asset.current_version_id in generated
            result['videoOrigin'] = stages.get(asset.current_version_id)
            result['commentCount'] = comment_counts.get(asset.current_version_id, 0) if can_read_comments else None
            result['allowedActions'] = cls.allowed_actions(project, role, scopes, user, asset)
            items.append(
                {
                    'id': str(entry.entry_id),
                    'entryId': str(entry.entry_id),
                    'kind': 'asset',
                    'name': asset.asset_name,
                    'createTime': asset.create_time,
                    'revision': str(entry.revision),
                    'folderId': str(entry.folder_id) if entry.folder_id else None,
                    'asset': result,
                }
            )
        return CreatorPage(
            creators=creators,
            rows=items,
            pageNum=query.page_num,
            pageSize=query.page_size,
            total=total,
            hasNext=query.page_num * query.page_size < total,
        )

    @classmethod
    async def move(cls, db, user, project_id, payload, key, copy=False):
        path = f"/projects/{project_id}/library/{'copy' if copy else 'move'}"
        target = int(payload.target_project_id or project_id)
        cross = target != project_id
        data = payload.model_dump(by_alias=True, exclude=set() if cross else {'target_project_id', 'asset_revision'})
        try:
            await WriteService.lock(db, user, path, key)
            if cross:
                await WorkspaceService.require_media_transfer(db, user, project_id, target, moving=not copy)
            else:
                await WorkspaceService.authorize(db, user, project_id, 'folder:write', write=True)
            spaces = {}
            for pid in sorted({project_id, target}):
                spaces[pid] = await FolderDao.space(db, pid, lock=True)
                if not spaces[pid]:
                    cls.fail('RESOURCE_NOT_FOUND', '项目素材空间不可用')
            space = spaces[project_id]
            entry = await AssetDao.entry(db, space.space_id, int(payload.entry_id))
            asset = await AssetDao.asset(db, entry.asset_id) if entry and entry.asset_id else None
            if entry is None:
                cls.fail('RESOURCE_NOT_FOUND', '素材归属不存在或无权访问')
            if not asset or asset.space_id != space.space_id:
                cls.fail('RESOURCE_NOT_FOUND', '来源素材不存在或无权访问')
            from module_higgsfield.service.folder_content_service import FolderContentService

            await FolderContentService.authorize_asset(db, user, project_id, target, asset, not copy)
            if cross:
                # 重放也要核对目标项目的素材访问权，不向已撤权的成员返回历史条目。
                for code in ('asset:read', 'asset:reference'):
                    await WorkspaceService.authorize(db, user, target, code)
            replay = await WriteService.replay(db, user, path, key, data)
            if replay:
                await db.commit()
                return replay, True
            if asset.del_flag != '0':
                cls.fail('RESOURCE_REMOVED', '已回收素材不能复制或移动，请先恢复素材')
            WorkspaceService.check_revision(entry, payload.revision)
            folder_id = int(payload.folder_id) if payload.folder_id else None
            await FolderService.check_target(db, spaces[target].space_id, folder_id, 'media')
            reused = False
            if cross:
                from module_higgsfield.service.asset_lifecycle_service import AssetLifecycleService
                from module_higgsfield.service.element_copy_service import ElementCopyService

                if not payload.asset_revision:
                    cls.fail('REVISION_CONFLICT', '请刷新后重新选择来源素材')
                WorkspaceService.check_revision(asset, payload.asset_revision)
                audit = WriteService.audit(user)
                if copy:
                    # 复制只复用可见的当前版本，不移动已有素材，也不回退其版本。
                    match = await FolderContentService.matching_asset(
                        db, user, target, spaces[target].space_id, asset.current_version_id, current_only=True
                    )
                    new_entry = match[2] if match else None
                    reused = new_entry is not None
                    if reused:
                        folder_id = new_entry.folder_id
                else:
                    new_entry = await FolderContentService.reuse_transfer_asset(
                        db, user, target, spaces[target].space_id, asset, folder_id, audit
                    )
                if not new_entry:
                    new_entry, version = await FolderContentService.copy_asset(
                        db, user, asset, entry, spaces[target].space_id, folder_id, audit
                    )
                    await ElementCopyService.evidence(
                        db, user, 'asset', project_id, asset.current_version_id, target, version.version_id
                    )
                if not copy:
                    now = TimezoneUtil.utc_now()
                    await AssetLifecycleService.recycle_in_transaction(db, user, project_id, asset, entry, now, moved_to=target)
                    asset.revision += 1
                    asset.update_by, asset.update_time = user.user.user_name, now
                entry = new_entry
            elif copy:
                entry, _ = await FolderContentService.copy_asset(
                    db, user, asset, entry, space.space_id, folder_id, WriteService.audit(user)
                )
            else:
                entry.folder_id, entry.revision = folder_id, entry.revision + 1
                entry.update_by, entry.update_time = user.user.user_name, TimezoneUtil.utc_now()
            await AssetDao.flush(db)
            return await WriteService.finish(
                db,
                user,
                path,
                key,
                data,
                {
                    'entryId': str(entry.entry_id),
                    'folderId': str(folder_id) if folder_id is not None else None,
                    'revision': str(entry.revision),
                    **({'reused': reused} if copy else {}),
                },
                'folder_entry',
                entry.entry_id,
            )
        except Exception:
            await db.rollback()
            raise

    @classmethod
    async def check_media_source(cls, db, user, project_id, asset, version_id, element_revision_id):
        # 必须逐次核验固定修订及其所属元素，不能凭素材版本绕过回收限制。
        if element_revision_id is None:
            if asset.del_flag != '0':
                cls.fail('FILE_NOT_READY', '文件不可用或素材已删除')
            return
        from module_higgsfield.dao.element_dao import ElementDao
        revision = await ElementDao.revision(db, element_revision_id)
        element = await ElementDao.element(db, revision.element_id) if revision else None
        if not element or element.space_id != asset.space_id:
            cls.fail('REFERENCE_UNAVAILABLE', '元素不可用')
        if element.del_flag != '0' and (
            asset.del_flag != '0' or not await ElementDao.deleted_snapshot(db, project_id, element.element_id)
        ):
            cls.fail('REFERENCE_UNAVAILABLE', '引用快照或来源素材不可用')
        await WorkspaceService.authorize(db, user, project_id, 'element:read', owner_id=element.create_user_id)
        media = await ElementDao.revision_media(db, element_revision_id)
        if not any(row.asset_version_id == version_id for row in media):
            cls.fail('REFERENCE_REVISION_MISMATCH', '该素材不属于指定元素版本')

    @classmethod
    async def media(cls, db, user, version_id, range_header=None, download=False, head=False, storage=None, thumbnail=False,
                    video_model_version=None, element_revision_id=None):
        version = await AssetDao.version(db, version_id)
        if version is None:
            cls.fail('RESOURCE_NOT_FOUND', '素材版本不存在或无权访问')
        asset_id, file_id = version.asset_id, version.file_id
        project_id = await AssetDao.project_id(db, asset_id)
        if project_id is None:
            cls.fail('RESOURCE_NOT_FOUND', '素材版本不存在或无权访问')
        asset, file = await AssetDao.asset(db, asset_id), await AssetDao.file(db, file_id)
        await WorkspaceService.authorize(
            db, user, project_id, 'asset:download' if download else 'asset:read', owner_id=asset.create_user_id
        )
        await cls.check_media_source(db, user, project_id, asset, version_id, element_revision_id)
        if file is None or file.state != '1':
            cls.fail('FILE_NOT_READY', '文件不可用或素材已删除')
        if thumbnail:
            from module_higgsfield.service.thumbnail_read_service import ThumbnailReadService
            return await ThumbnailReadService.stream(db, file, range_header, head, storage)
        key, size, mime, name = file.storage_key, file.byte_size, file.mime_type, asset.asset_name
        if video_model_version and mime.startswith('image/'):
            model = await ModelCatalogDao.version(db, project_id, video_model_version)
            if model:
                policy = upload_policy(model[1].gateway_alias, video_model_version)
                role = next((role for role in policy.roles if role != 'reference_video'), 'reference_image')
                item = dict(assetVersionId=version_id, mediaType='image', mediaRole=role, width=file.width, height=file.height,
                            sha256=file.sha256, byteSize=size, mimeType=mime)
                if requires_copy(item, policy) or not (file.width and file.height):
                    await db.rollback()
                    rendered = await run_in_threadpool(cached_image, storage or StorageService(), key, item, policy)
                    if rendered:
                        headers = {'Content-Length': str(rendered.size), 'Cache-Control': 'no-store',
                                   'Content-Disposition': 'inline', 'X-Content-Type-Options': 'nosniff'}
                        return None if head else iter((await run_in_threadpool(rendered.path.read_bytes),)), headers, rendered.mime, 200
        async def record_download(byte_range):
            try:
                # 打开文件期间事务已释放，发送前重新校验撤权及回收状态。
                await WorkspaceDao.lock_project(db, project_id)
                current = await AssetDao.asset(db, asset_id)
                if current is None:
                    cls.fail('RESOURCE_NOT_FOUND', '素材不存在或无权访问')
                await WorkspaceService.authorize(db, user, project_id, 'asset:download', owner_id=current.create_user_id)
                current_file = await AssetDao.file(db, file_id)
                await cls.check_media_source(db, user, project_id, current, version_id, element_revision_id)
                if current_file is None or current_file.state != '1':
                    cls.fail('FILE_NOT_READY', '文件不可用或素材已删除')
                await AssetDao.add(db, HfAuditLog, actor_kind='user', actor_id=user.user.user_id,
                    project_id=project_id, object_type='asset', object_id=str(asset_id), action='download_authorized',
                    request_id=str(uuid4()), before_after={'authorized': {'versionId': str(version_id),
                        'byteStart': str(byte_range.start), 'byteLength': str(byte_range.length),
                        'transferComplete': False}}, **WriteService.audit(user))
                await db.commit()
            except Exception:
                await db.rollback()
                raise
        result = await StoredMediaService.stream(db, key, size, mime, name, range_header, download, head, storage,
                                                on_ready=record_download if download and not head else None)
        if asset_media_type(mime) == 'document' and not download:
            stream, headers, _, status = result
            headers['Content-Security-Policy'] = "sandbox; default-src 'none'; base-uri 'none'; form-action 'none'"
            if mime in ('text/html', 'text/markdown', 'text/plain'):
                mime = 'text/plain; charset=utf-8'
            elif mime != 'application/pdf':
                # Office原件不能由浏览器直接执行；正文使用单独文本预览接口。
                headers['Content-Disposition'] = 'attachment'
            return stream, headers, mime, status
        return result

    @staticmethod
    async def generation_info(db, user, version):
        """预览仅投影有权读取的生成参数，不暴露供应商执行快照。"""
        from exceptions.exception import PermissionException
        from module_higgsfield.dao.generated_output_dao import GeneratedOutputDao
        from module_higgsfield.service.generation_read_service import GenerationReadService
        from module_higgsfield.service.sample_video_service import SampleVideoService

        seen = set()
        while version and version.version_id not in seen:
            seen.add(version.version_id)
            if version.source_output_id:
                break
            if not version.source_asset_version_id:
                return None
            version = await AssetDao.version(db, version.source_asset_version_id)
        if not version or not version.source_output_id:
            return None
        output = await GeneratedOutputDao.get(db, version.source_output_id)
        if output is None:
            return None
        job = await GenerationReadDao.job(db, output.job_id)
        if job is None:
            return None
        try:
            _, _, allowed = await WorkspaceService.authorize(db, user, job.project_id, 'generation:read', owner_id=job.actor_id)
        except PermissionException:
            return None
        snapshot = job.input_snapshot or {}
        prompt = snapshot.get('prompt') or {}
        paragraphs = []
        for paragraph in prompt.get('content', []):
            segments, previous = [], {}
            for node in paragraph.get('content', []):
                if node.get('type') == 'text':
                    segments.append(node.get('text', ''))
                elif node.get('type') == 'mention':
                    # 编辑器将标签保存为「名称正文 + 固定引用键」，名称已经展示时不重复占位。
                    label = previous.get('text', '') if previous.get('type') == 'text' else ''
                    if not (label.endswith(' ') and '@' in label.rsplit('\n', 1)[-1]):
                        segments.append('@素材引用')
                previous = node
            paragraphs.append(''.join(segments))
        text = '\n'.join(paragraphs)
        parameters = snapshot.get('parameters') or {}
        model = await GenerationReadDao.model(db, job.model_version_id)
        stage = snapshot.get('videoStage')
        extra = {}
        if stage == 'sample' and 'asset:read' in allowed:
            reference = await SampleVideoService.saved_reference(db, job)
            extra['sample'] = {
                'id': str(job.job_id), 'projectId': str(job.project_id), 'model': {'versionId': str(job.model_version_id)},
                'sampleExpiresAt': reference['expiresAt'] if reference else None,
                'sampleEstimate': await SampleVideoService.estimate_inputs(db, job) if 'generation:create' in allowed else None,
                'sampleFinals': await GenerationReadDao.sample_finals(db, job, user.user.user_id),
                'canGenerate': 'generation:create' in allowed,
            }
        elif stage == 'final':
            source = await GenerationReadService.source_job(db, user, job)
            version_id = await db.scalar(GenerationReadDao.video_version(int(source))) if source else None
            extra['sourceSampleVersionId'] = str(version_id) if version_id else None
        return {
            **extra, 'videoStage': stage,
            'jobId': str(job.job_id),
            'prompt': text,
            'modelName': model.display_name if model else None,
            'quality': parameters.get('quality'),
            'resolution': parameters.get('resolution'),
            'aspectRatio': parameters.get('aspect_ratio'),
            'createTime': job.create_time,
        }

    @staticmethod
    async def result(db, asset, version=None, user=None):
        version = version or await AssetDao.version(db, asset.current_version_id)
        file = await AssetDao.file(db, version.file_id)
        return {
            'id': str(asset.asset_id),
            'spaceId': str(asset.space_id),
            'name': asset.asset_name,
            'mediaType': asset.media_type,
            'isFictionalPerson': asset.is_fictional_person,
            'workStatus': asset.work_status,
            'currentVersionId': str(version.version_id),
            'uploaded': await AssetDao.is_uploaded_version(db, version.version_id),
            **({'generation': await AssetService.generation_info(db, user, version)} if user else {}),
            'revision': str(asset.revision),
            'createUserId': str(asset.create_user_id),
            'createTime': asset.create_time,
            'file': {
                'id': str(file.file_id),
                'mimeType': file.mime_type,
                'byteSize': str(file.byte_size),
                'width': file.width,
                'height': file.height,
                'seconds': str(file.seconds) if file.seconds is not None else None,
                'state': 'ready' if file.state == '1' else 'unavailable',
            },
        }

    @classmethod
    async def get(cls, db, user, asset_id):
        project_id = await AssetDao.project_id(db, asset_id)
        if project_id is None:
            cls.fail('RESOURCE_NOT_FOUND', '素材不存在或无权访问')
        asset = await AssetDao.asset(db, asset_id)
        project, role, _ = await WorkspaceService.authorize(db, user, project_id, 'asset:read', owner_id=asset.create_user_id)
        if asset.del_flag != '0':
            cls.fail('RESOURCE_NOT_FOUND', '素材不存在或已删除')
        result = await cls.result(db, asset, user=user)
        scopes = await WorkspaceDao.permission_scopes(db, role, project_id)
        result['allowedActions'] = cls.allowed_actions(project, role, scopes, user, asset)
        scope = scopes.get('element:read')
        if scope in ('own', 'project') and (role == 'owner' or '*:*:*' in user.permissions or 'element:read' in user.permissions):
            from module_higgsfield.dao.element_dao import ElementDao
            links = await ElementDao.linked_elements(db, asset, user.user.user_id if scope == 'own' else None)
            result['linkedElements'] = [
                {'id': str(row.element_id), 'name': row.element_name, 'alias': row.alias, 'versionId': str(row.version_id)}
                for row in links
            ]
        author = await WorkspaceDao.user(db, asset.create_user_id)
        result['author'] = {
            'displayName': (author['nick_name'] or author['user_name'])
            if author and author['del_flag'] == '0' else '已删除用户',
        }
        return result

    @classmethod
    async def get_version(cls, db, user, version_id, element_revision_id=None):
        """固定版本预览复用素材对象授权，避免元素引用误开最新版本。"""
        version = await AssetDao.version(db, version_id)
        if version is None:
            cls.fail('RESOURCE_NOT_FOUND', '素材版本不存在或无权访问')
        detail = await cls.get(db, user, version.asset_id) if element_revision_id is None else {}
        asset = await AssetDao.asset(db, version.asset_id)
        if element_revision_id is not None:
            project_id = await AssetDao.project_id(db, version.asset_id)
            if not project_id or not asset:
                cls.fail('RESOURCE_NOT_FOUND', '素材版本不存在或无权访问')
            for permission in ('asset:read', 'asset:reference'):
                await WorkspaceService.authorize(db, user, project_id, permission, owner_id=asset.create_user_id)
            await cls.check_media_source(db, user, project_id, asset, version_id, element_revision_id)
            author = await WorkspaceDao.user(db, asset.create_user_id)
            detail['author'] = {
                'displayName': (author['nick_name'] or author['user_name'])
                if author and author['del_flag'] == '0' else '已删除用户',
            }
        result = await cls.result(db, asset, version, user=user)
        if result['file']['mimeType'].startswith('video/'):
            file = await AssetDao.file(db, version.file_id)
            mime, key = file.mime_type, file.storage_key
            await db.rollback()
            result['file'].update(await reference_stream_fields(mime, key))
        result['linkedElements'] = [link for link in detail.get('linkedElements', []) if link['versionId'] == str(version_id)]
        result['author'] = detail.get('author')
        return result

    @classmethod
    async def bind(cls, db, user, payload, key, asset_id=None):
        data = payload.model_dump(by_alias=True)
        path = '/assets' if asset_id is None else f'/assets/{asset_id}/versions'
        try:
            await WriteService.lock(db, user, path, key)
            project_id = int(payload.project_id) if asset_id is None else await AssetDao.project_id(db, asset_id)
            if project_id is None:
                cls.fail('RESOURCE_NOT_FOUND', '素材不存在或无权访问')
            existing_asset = await AssetDao.asset(db, asset_id) if asset_id else None
            await WorkspaceService.authorize(
                db,
                user,
                project_id,
                'asset:create' if asset_id is None else 'asset:edit',
                write=True,
                owner_id=existing_asset.create_user_id if existing_asset else None,
            )
            space = await FolderDao.space(db, project_id, lock=True)
            replay = await WriteService.replay(db, user, path, key, data)
            if replay:
                await db.commit()
                return replay, True
            upload = await AssetDao.upload(db, int(payload.upload_id))
            if upload is None or upload.project_id != project_id or upload.owner_id != user.user.user_id:
                cls.fail('RESOURCE_NOT_FOUND', '上传不存在或不属于当前项目和用户')
            session = await UploadService.authorize(db, user, int(payload.upload_id), write=True)
            if session.project_id != project_id or session.state != '3':
                cls.fail('UPLOAD_NOT_READY', '上传尚未验证完成或不属于当前项目')
            if await AssetDao.binding(db, session.upload_id):
                cls.fail('UPLOAD_ALREADY_BOUND', '该上传已绑定素材，请使用原结果或重新上传')
            file = await AssetDao.file(db, session.completed_file_id)
            if (
                file is None
                or file.state != '1'
                or file.sha256 != session.verified_sha256
                or file.byte_size != session.byte_size
            ):
                cls.fail('FILE_NOT_READY', '上传文件尚未就绪或元数据不一致')
            media_type = asset_media_type(file.mime_type)
            if media_type is None:
                cls.fail('ASSET_FORMAT_UNSUPPORTED', '该上传格式不能绑定为素材')
            audit = WriteService.audit(user)
            if asset_id is None:
                parent = int(payload.folder_id) if payload.folder_id else None
                await FolderService.check_target(db, space.space_id, parent, 'media')
                asset = await AssetDao.add(
                    db,
                    HfAsset,
                    space_id=space.space_id,
                    asset_name=payload.name,
                    media_type=media_type,
                    create_user_id=user.user.user_id,
                    revision=1,
                    del_flag='0',
                    **audit,
                )
                version_no = 1
            else:
                asset = await AssetDao.asset(db, asset_id)
                if asset.del_flag != '0':
                    cls.fail('RESOURCE_NOT_FOUND', '素材已删除')
                WorkspaceService.check_revision(asset, payload.revision)
                if asset.media_type != media_type:
                    cls.fail('MEDIA_TYPE_MISMATCH', '新版本必须保持素材媒体类别')
                version_no = (await AssetDao.version(db, asset.current_version_id)).version_no + 1
                asset.revision += 1
                asset.update_by, asset.update_time = user.user.user_name, TimezoneUtil.utc_now()
            version = await AssetDao.add(
                db,
                HfAssetVersion,
                asset_id=asset.asset_id,
                version_no=version_no,
                file_id=file.file_id,
                create_user_id=user.user.user_id,
                media_metadata={
                    'mimeType': file.mime_type,
                    'width': file.width,
                    'height': file.height,
                    'seconds': str(file.seconds) if file.seconds is not None else None,
                },
                **audit,
            )
            asset.current_version_id = version.version_id
            await AssetDao.add(
                db,
                HfUploadBinding,
                session_id=session.upload_id,
                asset_version_id=version.version_id,
                bound_by=user.user.user_id,
                **audit,
            )
            if asset_id is None:
                await AssetDao.add(
                    db,
                    HfFolderEntry,
                    space_id=space.space_id,
                    folder_id=parent,
                    asset_id=asset.asset_id,
                    revision=1,
                    order_num=0,
                    **audit,
                )
            await AssetDao.flush(db)
            result = (
                await cls.result(db, asset)
                if asset_id is None
                else {
                    'id': str(version.version_id),
                    'assetId': str(asset.asset_id),
                    'versionNo': version.version_no,
                    'fileId': str(file.file_id),
                    'createTime': version.create_time,
                    'revision': str(asset.revision),
                }
            )
            return await WriteService.finish(db, user, path, key, data, result, 'asset', asset.asset_id)
        except Exception:
            await db.rollback()
            raise
