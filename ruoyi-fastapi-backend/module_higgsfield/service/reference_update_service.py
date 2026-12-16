"""固定元素引用的只读更新检查，不自动替换草稿或历史任务。"""
from exceptions.exception import PermissionException
from module_higgsfield.dao.element_dao import ElementDao
from module_higgsfield.dao.folder_dao import FolderDao
from module_higgsfield.entity.vo.reference_vo import ReferenceQuery
from module_higgsfield.service.project_workspace_service import WorkspaceService
from module_higgsfield.service.reference_service import ReferenceService


class ReferenceUpdateService:
    @staticmethod
    async def check(db, user, payload):
        project_id = int(payload.project_id)
        await WorkspaceService.authorize(db, user, project_id, 'generation:create')
        # 视频候选检查可能释放事务，跨次查询只保留空间编号。
        space_id = (await FolderDao.space(db, project_id)).space_id
        items = []
        for identity in dict.fromkeys(payload.element_revision_ids):
            item = {'elementRevisionId': identity, 'state': 'unavailable'}
            revision = await ElementDao.revision(db, int(identity))
            element = await ElementDao.element(db, revision.element_id) if revision else None
            if element and element.space_id == space_id:
                try:
                    await WorkspaceService.authorize(db, user, project_id, 'element:read', owner_id=element.create_user_id)
                    if element.del_flag != '0':
                        snapshot = await ElementDao.deleted_snapshot(db, project_id, element.element_id)
                        if snapshot:
                            item.update(state='snapshot', alias=snapshot.get('alias'))
                        items.append(item)
                        continue
                    # 视频探测前会回滚只读事务，之后不能再访问过期的 ORM 对象。
                    element_id = str(element.element_id)
                    result = await ReferenceService.search(db, user, ReferenceQuery(
                        projectId=payload.project_id, kind='element', elementId=element_id, pageSize=1,
                    ))
                except PermissionException:
                    pass
                else:
                    if result.rows:
                        candidate = result.rows[0]
                        item['elementId'] = element_id
                        item['displayName'] = candidate['displayName']
                        item['alias'] = candidate.get('alias')
                        item['state'] = 'current' if candidate['elementRevisionId'] == identity else 'updated'
                        if item['state'] == 'updated':
                            # 仅自动跟随原主素材，草稿中手选的附图仍按原版本匹配。
                            media = await ElementDao.revision_media(db, int(identity))
                            item['previousPrimaryId'] = next(
                                (str(link.asset_version_id) for link in media if link.is_primary == 'Y'), None
                            )
                            item['candidate'] = candidate
            items.append(item)
        return {'items': items}
