from sqlalchemy import select

from module_higgsfield.entity.do.asset_do import HfAsset, HfAssetVersion, HfStoredFile
from module_higgsfield.entity.do.element_do import HfElement, HfElementRevisionMedia
from module_higgsfield.entity.do.folder_do import HfFolder, HfRecycleEntry


class TrashDao:
    """按回收记录校验所属空间及仍处于删除状态的目标。"""

    @staticmethod
    async def entries(db, project_id, ids, lock=False):
        query = select(HfRecycleEntry).where(
            HfRecycleEntry.project_id == project_id, HfRecycleEntry.recycle_id.in_(ids),
            HfRecycleEntry.state == 'active', HfRecycleEntry.target_kind.in_(['asset', 'element', 'folder']),
        ).order_by(HfRecycleEntry.recycle_id)
        return (await db.scalars(query.with_for_update() if lock else query)).all()

    @staticmethod
    async def targets(db, space_id, kind, ids):
        model, key = {
            'asset': (HfAsset, HfAsset.asset_id),
            'folder': (HfFolder, HfFolder.folder_id),
            'element': (HfElement, HfElement.element_id),
        }[kind]
        return (await db.scalars(select(model).where(
            model.space_id == space_id, model.del_flag == '2', key.in_(ids)
        ))).all()

    @staticmethod
    async def cover(db, kind, target):
        query = (
            select(HfStoredFile, HfAsset.create_user_id).select_from(HfStoredFile)
            .join(HfAssetVersion, HfAssetVersion.file_id == HfStoredFile.file_id)
            .join(HfAsset, HfAsset.asset_id == HfAssetVersion.asset_id)
            .where(HfAsset.space_id == target.space_id)
        )
        if kind == 'asset':
            query = query.where(HfAssetVersion.version_id == target.current_version_id,
                                HfAssetVersion.asset_id == target.asset_id)
        else:
            query = query.join(HfElementRevisionMedia,
                               HfElementRevisionMedia.asset_version_id == HfAssetVersion.version_id).where(
                HfElementRevisionMedia.element_revision_id == target.current_revision_id
            ).order_by(HfElementRevisionMedia.is_primary.desc(), HfElementRevisionMedia.ordinal)
        return (await db.execute(query.limit(1))).first()
