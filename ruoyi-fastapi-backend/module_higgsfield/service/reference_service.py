"""候选检索只提供当前可用引用，正式生成仍须再次校验。"""

import asyncio

from module_higgsfield.service.reference_stream_service import reference_stream_fields
from common.vo import PageModel
from module_higgsfield.dao.reference_dao import ReferenceDao
from module_higgsfield.dao.folder_dao import FolderDao
from module_higgsfield.dao.project_workspace_dao import WorkspaceDao
from module_higgsfield.service.project_workspace_service import WorkspaceService


class ReferenceService:
    @classmethod
    async def search(cls, db, user, query):
        project_id = int(query.project_id)
        project, role, _ = await WorkspaceService.authorize(db, user, project_id, 'generation:create')
        if project.status != '0':
            WorkspaceService.conflict('PROJECT_READ_ONLY', '当前项目不能创建生成引用')
        scopes = await WorkspaceDao.permission_scopes(db, role, project_id)
        if role != 'owner' and '*:*:*' not in user.permissions:
            scopes = {code: scope for code, scope in scopes.items() if code in user.permissions}
        space = await FolderDao.space(db, project_id)
        rows, total = await ReferenceDao.search(db, space.space_id, user.user.user_id, scopes, query)
        media = await ReferenceDao.revision_media(db, [row['version_id'] for row in rows if row['kind'] == 'element'])
        grouped = {}
        for item in media:
            grouped.setdefault(item.element_revision_id, []).append((item.asset_version_id, item.is_primary))
        version_ids = {row['version_id'] for row in rows if row['kind'] == 'asset'}
        version_ids.update(value.asset_version_id for value in media)
        files = await ReferenceDao.file_specs(db, version_ids)
        if any(f.mime_type.startswith('video/') for f in files):
            await db.rollback()
        streams = await asyncio.gather(*(reference_stream_fields(f.mime_type, f.storage_key) for f in files))
        specs = {str(value.version_id): {**stream, 'mimeType': value.mime_type, 'byteSize': str(value.byte_size),
                                        'width': value.width, 'height': value.height,
                                        'seconds': str(value.seconds) if value.seconds is not None else None}
                 for value, stream in zip(files, streams)}
        items = []
        for row in rows:
            item = {
                'kind': row['kind'],
                'id': str(row['id']),
                'displayName': row['name'],
                'alias': row.get('alias'),
                'category': row.get('category'),
                'isFictionalPerson': bool(row.get('is_fictional_person')),
                'byteSize': str(row['byte_size']) if row.get('byte_size') is not None else None,
                'projectId': str(project_id),
                'allowedMediaRoles': {
                    'image': ['reference_image', 'reference_person', 'first_frame', 'last_frame'],
                    'video': ['reference_video'],
                    'audio': ['reference_audio'],
                }.get(row['media_type'], []),
            }
            if row['kind'] == 'asset':
                item['allowedActions'] = ['asset:remove'] if row['can_remove'] else []
                if row['can_edit']:
                    item['allowedActions'].append('asset:edit')
                item['revision'] = str(row['revision'])
                item['assetVersionIds'] = [str(row['version_id'])]
            else:
                selected = grouped.get(row['version_id'], [])
                if not selected:
                    item['allowedMediaRoles'] = []
                item['elementRevisionId'] = str(row['version_id'])
                item['assetVersionIds'] = [str(version) for version, _ in selected]
                item['primaryAssetVersionId'] = next(
                    (str(version) for version, primary in selected if primary == 'Y'), None
                )
            item['files'] = {key: specs[key] for key in item['assetVersionIds'] if key in specs}
            items.append(item)
        return PageModel(
            rows=items,
            total=total,
            pageNum=query.page_num,
            pageSize=query.page_size,
            hasNext=query.page_num * query.page_size < total,
        )
