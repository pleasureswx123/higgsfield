"""受理短事务内准备固定输入，不提交事务、不预占或调用供应商。"""

from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

from module_admin.entity.vo.user_vo import CurrentUserModel
from module_higgsfield.dao.draft_dao import DraftDao
from module_higgsfield.dao.folder_dao import FolderDao
from module_higgsfield.dao.generation_read_dao import GenerationReadDao
from module_higgsfield.dao.model_catalog_dao import ModelCatalogDao
from module_higgsfield.dao.model_dao import ModelDao
from module_higgsfield.entity.do.model_do import HfModelVariant
from module_higgsfield.entity.vo.generation_input_vo import GenerationInput
from module_higgsfield.entity.vo.image_request_vo import ImageRequestParameters
from module_higgsfield.entity.vo.model_capability_vo import ModelCapabilities, scalar_equal
from module_higgsfield.service.sample_video_service import SampleVideoService
from module_higgsfield.service.folder_service import FolderService
from module_higgsfield.service.generation_target_service import GenerationTargetService
from module_higgsfield.service.image_reference_policy import validate_image_references
from module_higgsfield.service.image_request_service import ImageRequestService
from module_higgsfield.service.videoplus_request_service import VideoPlusRequestService
from module_higgsfield.service.image_size_service import ImageSizeService
from module_higgsfield.service.model_capability_service import ModelCapabilityService
from module_higgsfield.service.model_catalog_service import ModelCatalogService
from module_higgsfield.service.project_workspace_service import WorkspaceService
from module_higgsfield.service.reference_compile_service import ReferenceCompileService
from module_higgsfield.service.video_reference_adaptation import check_selected_visuals, selected_video_lengths
from module_higgsfield.service.video_reference_padding import SEEDANCE_25, requires_copy, upload_policy
from module_higgsfield.service.write_service import WriteService


class GenerationInputService:
    @staticmethod
    def prompt_issue(kind, compiled, parameters, *, seedance=False):
        """仅首尾帧、带自动延长指令的模式可省略正文，正式出片沿用原样片。"""
        action = parameters.get('omni_reference_task_type')
        if kind == 'video' and seedance and (action == 'extend' or (
            action != 'edit' and any(item['mediaRole'] in ('first_frame', 'last_frame') for item in compiled['media'])
        )):
            return None
        if any(node['type'] == 'text' and node['text'].translate(
                str.maketrans('', '', '\u200b\u200c\u200d\ufeff')).strip()
               for paragraph in compiled['promptParagraphs'] for node in paragraph):
            return None
        if kind == 'image':
            return '请填写图片提示词或修改说明。'
        if action == 'edit':
            return '请填写修改说明，例如要替换的背景或需要保留的动作'
        return '请填写视频提示词，例如主体动作或镜头运动。'

    @staticmethod
    def select_variant(
        capabilities: ModelCapabilities, parameters: dict, variants: list[HfModelVariant]
    ) -> HfModelVariant:
        dimensions = capabilities.variant_dimensions
        if any(name not in parameters or not rule.accepts(parameters[name]) for name, rule in dimensions.items()):
            WorkspaceService.conflict('MODEL_VARIANT_UNAVAILABLE', '生成参数缺少合法的计价规格维度')
        matched = [
            row
            for row in variants
            if set(row.dimensions) == set(dimensions)
            and all(scalar_equal(row.dimensions[name], parameters[name]) for name in dimensions)
        ]
        if len(matched) != 1:
            WorkspaceService.conflict('MODEL_VARIANT_UNAVAILABLE', '生成参数无法唯一匹配已发布计价规格')
        return matched[0]

    @classmethod
    async def prepare(cls, db: AsyncSession, user: CurrentUserModel, payload: GenerationInput, *, native_image: bool = False, native_video: bool = False) -> dict:
        project_id = int(payload.project_id)
        await WorkspaceService.authorize(db, user, project_id, 'generation:create', write=True)
        if payload.target_element_id:
            await GenerationTargetService.validate(db, user, project_id, payload.target_element_id)
        if payload.draft_id:
            draft = await DraftDao.get(db, int(payload.draft_id))
            if draft is None or draft.owner_id != user.user.user_id or draft.project_id != project_id:
                WorkspaceService.conflict('RESOURCE_NOT_FOUND', '草稿不存在或无权访问')
            WorkspaceService.check_revision(draft, payload.draft_revision)
            references = await DraftDao.references(db, draft.draft_id)
            saved = [
                {
                    'referenceKey': str(row.reference_key),
                    'assetVersionId': str(row.asset_version_id),
                    'elementRevisionId': str(row.element_revision_id) if row.element_revision_id else None,
                    'mediaRole': row.media_role,
                    'ordinal': row.ordinal,
                }
                for row in references
            ]
            expected = {
                key: draft.body.get(key)
                for key in ('prompt', 'parameters', 'modelVersionId', 'folderId', 'sourceJobId')
            }
            actual = payload.model_dump(
                by_alias=True, include={'prompt', 'parameters', 'model_version_id', 'folder_id', 'source_job_id'}
            )
            if (
                draft.kind != payload.kind
                or WriteService.digest(expected) != WriteService.digest(actual)
                or WriteService.digest(saved)
                != WriteService.digest(
                    [row.model_dump(by_alias=True) for row in sorted(payload.references, key=lambda row: row.ordinal)]
                )
            ):
                WorkspaceService.conflict('DRAFT_INPUT_MISMATCH', '提交内容与草稿修订不一致，请先保存草稿')
            image_edit = draft.body.get('imageEditSelection')
            if payload.kind == 'image' and image_edit is not None:
                first = min(payload.references, key=lambda item: item.ordinal, default=None)
                if not first or str(first.asset_version_id) != image_edit.get('sourceVersionId'):
                    WorkspaceService.conflict('DRAFT_INPUT_MISMATCH', '请先选择要编辑的原图')
        if payload.source_job_id:
            source = await GenerationReadDao.job(db, int(payload.source_job_id))
            if source is None or source.project_id != project_id:
                WorkspaceService.conflict('RESOURCE_NOT_FOUND', '来源任务不存在或无权访问')
            await WorkspaceService.authorize(db, user, project_id, 'generation:read', owner_id=source.actor_id)
        row = await ModelCatalogDao.version(db, project_id, int(payload.model_version_id))
        if row is None or row[0].kind != payload.kind:
            WorkspaceService.conflict('MODEL_CAPABILITY_UNAVAILABLE', '模型版本未发布、未授权此项目或类型不匹配')
        if payload.video_stage and (not native_video or row[1].gateway_alias not in SEEDANCE_25):
            WorkspaceService.conflict('SAMPLE_UNSUPPORTED', '当前模型线路不支持样片模式')
        capabilities = ModelCatalogService.capability(row[1])
        final = payload.video_stage == 'final'
        original = source.input_snapshot if final else {}
        if final:
            await WorkspaceService.authorize(db, user, project_id, 'asset:read', owner_id=source.actor_id)
            if (source.model_version_id != int(payload.model_version_id) or original.get('videoStage') != 'sample'
                    or source.upstream_state != '3'):
                WorkspaceService.conflict('SAMPLE_UNAVAILABLE', '请选择同一模型已成功生成的样片')
            reference = await SampleVideoService.require_reference(db, source)
        supplied = {**original.get('parameters', {}), **payload.parameters}
        if final and 'output_format' in capabilities.parameters_schema.properties:
            # 成片格式独立于样片。旧客户端未指定时也按 MP4 生成。
            supplied['output_format'] = payload.parameters.get('output_format', 'mp4')
        if row[1].gateway_alias in SEEDANCE_25:
            supplied.pop('bitrate_mode', None)
        parameters = ModelCapabilityService.parameters(capabilities, supplied)
        if row[1].gateway_alias in SEEDANCE_25:
            parameters.pop('bitrate_mode', None)
        provider_parameters = None
        if payload.kind == 'image':
            try:
                provider_parameters = ImageRequestParameters.model_validate(ImageSizeService.parameters(parameters)).model_dump()
            except ValueError:
                WorkspaceService.conflict('MODEL_PARAMETER_INVALID', '图片参数或尺寸映射不符合供应商接口要求')
        variant_parameters = dict(parameters)
        if payload.kind == 'video' and 'has_video_input' in capabilities.variant_dimensions:
            # 从真实引用角色派生价格维度，客户端不能伪造更便宜的计价档位。
            variant_parameters['has_video_input'] = (
                any(item['mediaRole'] == 'reference_video' for item in original['compiled']['media']) if final
                else any(item.media_role == 'reference_video' for item in payload.references)
            )
        variant = cls.select_variant(capabilities, variant_parameters, await ModelDao.variants(db, row[1].model_version_id))
        space = await FolderDao.space(db, project_id)
        folder_id = original.get('folderId') if final else payload.folder_id
        await FolderService.check_target(
            db, space.space_id, int(folder_id) if folder_id else None, 'media'
        )
        compiled = original['compiled'] if final else await ReferenceCompileService.resolve(
            db,
            user,
            project_id,
            payload,
            {name: rule.media_types for name, rule in capabilities.reference_rules.roles.items()},
        )
        ModelCapabilityService.references(capabilities, compiled)
        seedance = (native_video and row[1].gateway_alias in SEEDANCE_25) or row[1].gateway_alias == 'mm-eva-sd-2.5'
        if not final:
            issue = cls.prompt_issue(payload.kind, compiled, parameters, seedance=seedance)
            if issue:
                WorkspaceService.conflict('VIDEO_INPUT_INVALID' if payload.kind == 'video' else 'IMAGE_INPUT_INVALID', issue)
        if payload.kind == 'video' and not final:
            try:
                if compiled['media']:
                    policy = upload_policy(row[1].gateway_alias, row[1].model_version_id)
                    if seedance:
                        check_selected_visuals(compiled['media'])
                        selected_video_lengths(compiled['media'], parameters.get('omni_reference_task_type'))
                        compiled['videoAdaptation'] = 1
                    for item in compiled['media']:
                        if compiled.get('videoAdaptation') and item['mediaRole'] == 'reference_video':
                            continue
                        requires_copy(item, policy)
                video_request = VideoPlusRequestService.video(row[1].gateway_alias, capabilities,
                    {'parameters': parameters, 'compiled': compiled},
                    {index: SecretStr('https://reference.invalid/media') for index in range(len(compiled['media']))},
                    native=native_video)
                if parameters.get('omni_reference_task_type') == 'edit':
                    parameters['duration'] = video_request['duration']
                if 'ratio' in video_request:
                    parameters['ratio'] = video_request['ratio']
            except ValueError as error:
                WorkspaceService.conflict('VIDEO_INPUT_INVALID', str(error))
        if payload.kind == 'image':
            try:
                validate_image_references(compiled['media'], temporary_upload=native_image)
                # 仅校验编译及长度，不读取图片、不调用网络。
                ImageRequestService.compile(row[1].gateway_alias, capabilities,
                    {'parameters': parameters, 'compiled': compiled},
                    {index: SecretStr('https://reference.invalid/image') for index in range(len(compiled['media']))},
                    native=native_image)
            except ValueError as error:
                WorkspaceService.conflict('IMAGE_INPUT_INVALID', str(error))
        return {
            'modelVersionId': str(row[1].model_version_id),
            'modelVariantId': str(variant.variant_id),
            'inputSnapshot': {
                **({'targetElementId': payload.target_element_id} if payload.target_element_id else {}),
                'prompt': original['prompt'] if final else payload.prompt.model_dump(by_alias=True),
                'parameters': parameters,
                **({'providerParameters': provider_parameters, 'sizeMappingVersion': 1} if provider_parameters else {}),
                'references': original['references'] if final else [item.model_dump(by_alias=True) for item in payload.references],
                'folderId': folder_id,
                **({'videoStage': payload.video_stage} if payload.video_stage else {}),
                **({'sampleReferenceId': reference['id'], 'sampleExpiresAt': reference['expiresAt']} if final else {}),
                'sourceJobId': payload.source_job_id,
                'draftId': payload.draft_id,
                'draftRevision': payload.draft_revision,
                'compiled': compiled,
            },
        }
