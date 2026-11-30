"""创作栏只读检查已授权的固定参考图；不创建任务或调用供应商。"""

import asyncio

from PIL import Image

from exceptions.exception import ServiceWarning
from module_higgsfield.dao.asset_dao import AssetDao
from module_higgsfield.dao.model_catalog_dao import ModelCatalogDao
from module_higgsfield.service.model_capability_service import ModelCapabilityService
from module_higgsfield.service.model_catalog_service import ModelCatalogService
from module_higgsfield.service.project_workspace_service import WorkspaceService
from module_higgsfield.service.reference_compile_service import ReferenceCompileService
from module_higgsfield.service.storage_service import StorageService
from module_higgsfield.service.video_reference_padding import check_image_roles, check_video_inputs, check_video_stream, prepare_image, upload_policy


class VideoReferenceCheckService:
    slots = asyncio.Semaphore(2)

    @classmethod
    async def check(cls, db, user, payload, storage=None):
        project = int(payload.project_id)
        await WorkspaceService.authorize(db, user, project, 'generation:create', write=True)
        model = await ModelCatalogDao.version(db, project, int(payload.model_version_id))
        if not model or model[0].kind != 'video':
            WorkspaceService.conflict('MODEL_CAPABILITY_UNAVAILABLE', '视频模型暂不可用，请重新选择模型')
        alias = model[1].gateway_alias
        cap = ModelCatalogService.capability(model[1])
        compiled = await ReferenceCompileService.resolve(
            db, user, project, payload, {name: rule.media_types for name, rule in cap.reference_rules.roles.items()}
        )
        ModelCapabilityService.references(cap, compiled, require_complete=False)
        policy = upload_policy(alias, payload.model_version_id)
        media = compiled['media']
        try:
            seconds = check_video_inputs(media, payload.task_type) if alias == 'mm-eva-sd-2.5' else None
            check_image_roles(alias, media, cap.reference_rules)
        except ValueError as exc:
            WorkspaceService.conflict('VIDEO_INPUT_INVALID', str(exc))
        files = []
        for item in media:
            if item['mediaType'] == 'image' or (alias == 'mm-eva-sd-2.5' and item['mediaType'] == 'video'):
                file = await AssetDao.file(db, int(item['fileId']))
                asset = await AssetDao.asset(db, int(item['assetId']))
                files.append((item, file.storage_key, asset.asset_name))
        await db.rollback()
        issues, adapted = [], []
        async with cls.slots:
            for item, key, name in files:
                label = f'第 {item["ordinal"] + 1} 项参考素材「{name}」'
                try:
                    if item['mediaType'] == 'video':
                        await asyncio.to_thread(check_video_stream, storage or StorageService(), key, item['mimeType'])
                        continue
                    result = await asyncio.to_thread(
                        prepare_image, storage or StorageService(), key, item, policy, inspect_original=True
                    )
                    if result:
                        adapted.append(label)
                    del result
                except ServiceWarning as exc:
                    issues.append(f'{label}：{exc.message}，请检查素材后重试')
                except (OSError, Image.DecompressionBombError, SyntaxError):
                    issues.append(f'{label}：图片无法解码，请重新上传有效的静态图片')
                except ValueError as exc:
                    issues.append(f'{label}：{exc}')
        return {'issues': issues, 'adapted': adapted, **({'videoSeconds': str(seconds), 'videoDurations': {
            str(item['assetVersionId']): item['seconds'] for item in media if item['mediaRole'] == 'reference_video'
        }} if seconds else {})}
