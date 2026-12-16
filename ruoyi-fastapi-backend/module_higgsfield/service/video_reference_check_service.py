"""创作栏只读检查已授权的固定参考图；不创建任务或调用供应商。"""

import asyncio
from decimal import Decimal

from PIL import Image

from exceptions.exception import ServiceWarning
from module_higgsfield.service.reference_rendition_cache import cached_image
from module_higgsfield.dao.asset_dao import AssetDao
from module_higgsfield.dao.model_catalog_dao import ModelCatalogDao
from module_higgsfield.service.model_capability_service import ModelCapabilityService
from module_higgsfield.service.model_catalog_service import ModelCatalogService
from module_higgsfield.service.project_workspace_service import WorkspaceService
from module_higgsfield.service.reference_compile_service import ReferenceCompileService
from module_higgsfield.service.storage_service import StorageService
from module_higgsfield.service.video_reference_adaptation import check_selected_visuals, selected_video_lengths, video_needs_copy
from module_higgsfield.service.video_reference_padding import seedance_frame_input, check_audio_inputs, check_h3_inputs, check_image_roles, check_video_stream, requires_copy, upload_policy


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
        standard_25 = alias == 'mm-eva-sd-2.5' or (alias == 'mm-nova-sd-2.5' and 'last_frame' in cap.reference_rules.roles)
        try:
            if standard_25:
                check_selected_visuals(media)
            lengths = selected_video_lengths(media, payload.task_type) if standard_25 else {}
            seconds = sum(lengths.values())
            if alias == 'mm-h3':
                check_h3_inputs(media)
            effective, _ = seedance_frame_input(alias, media, cap.reference_rules, payload.task_type)
            check_audio_inputs(effective, payload.task_type)
            for item in media:
                if item['mediaType'] == 'audio':
                    requires_copy(item, policy)
            check_image_roles(alias, effective, cap.reference_rules)
        except ValueError as exc:
            WorkspaceService.conflict('VIDEO_INPUT_INVALID', str(exc))
        files = []
        for item in media:
            if item['mediaType'] == 'image' or ((standard_25 or alias == 'mm-h3') and item['mediaType'] == 'video'):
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
                        if alias == 'mm-h3':
                            await asyncio.to_thread(check_video_stream, storage or StorageService(), key, item['mimeType'], h3=True)
                            continue
                        length = lengths[item['ordinal']]
                        if await asyncio.to_thread(video_needs_copy, storage or StorageService(), key, item, length, policy):
                            source_seconds = Decimal(item['seconds'])
                            detail = '转换格式'
                            if length < source_seconds:
                                tail = (payload.task_type == 'extend' and payload.extend_direction != 'before'
                                        and item['ordinal'] == next(iter(lengths)))
                                start = source_seconds - length if tail else Decimal(0)
                                detail = f'取 {start.normalize():f}～{(start + length).normalize():f} 秒'
                            adapted.append(f'{label}（{detail}）')
                        continue
                    result = await asyncio.to_thread(
                        cached_image, storage or StorageService(), key, item, policy, inspect_original=True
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
            str(item['assetVersionId']): str(lengths[item['ordinal']]) for item in media if item['mediaRole'] == 'reference_video'
        }} if seconds else {})}
