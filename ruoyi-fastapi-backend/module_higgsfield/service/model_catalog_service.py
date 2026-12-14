"""制作端发布能力投影，不返回供应商账号、别名及凭据内部信息。"""

from pydantic import ValidationError

from common.vo import PageModel
from exceptions.exception import ServiceWarning
from module_higgsfield.dao.model_catalog_dao import ModelCatalogDao
from module_higgsfield.entity.vo.model_capability_vo import ModelCapabilities
from module_higgsfield.service.generation_policy_service import GenerationPolicyService
from module_higgsfield.service.model_capability_service import ModelCapabilityService
from module_higgsfield.service.project_workspace_service import WorkspaceService
from module_higgsfield.service.gateway_image_test import BASE
from module_higgsfield.service.video_reference_padding import SEEDANCE_25, reference_mode_policy


class ModelCatalogService:
    @staticmethod
    def runtime_ready():
        try:
            GenerationPolicyService.configured()
            return True
        except ServiceWarning:
            return False

    @staticmethod
    def availability(project, config, runtime_ready):
        # 目录没有完整输入，不能代替价格、引用和凭据容量校验。
        if project.status != '0':
            reason = 'PROJECT_READ_ONLY'
        elif not runtime_ready:
            reason = 'GENERATION_POLICY_UNAVAILABLE'
        else:
            reason = 'GENERATION_PREFLIGHT_REQUIRED'
        return {'available': False, 'reasonCode': reason}

    @staticmethod
    def capability(version):
        try:
            config = ModelCapabilities.model_validate(version.capabilities)
            if version.gateway_alias not in SEEDANCE_25:
                config.reference_rules.roles.pop('reference_person', None)
            return config
        except ValidationError:
            WorkspaceService.conflict('MODEL_CAPABILITY_INVALID', '模型能力配置无效，请联系管理员')

    @classmethod
    async def listing(cls, db, user, query):
        project, _, _ = await WorkspaceService.authorize(db, user, int(query.project_id), 'generation:create')
        rows, variants, total = await ModelCatalogDao.page(db, query)
        runtime_ready = cls.runtime_ready() if rows and project.status == '0' else False
        grouped = {}
        for variant in variants:
            grouped.setdefault(variant.model_version_id, []).append(
                {'id': str(variant.variant_id), 'dimensions': variant.dimensions}
            )
        preview_models = {*SEEDANCE_25, 'mm-imagen2', 'mm-h3'}
        native_connections = await ModelCatalogDao.sample_connections(db, {
            model.connection_id for model, version in rows if version.gateway_alias in preview_models
        }, BASE)
        rate_versions = {version.model_version_id for model, version in rows
                         if version.gateway_alias in preview_models and model.connection_id in native_connections}
        rates = await ModelCatalogDao.generation_platform_rates(db, rate_versions)
        for items in grouped.values():
            for item in items:
                rate = rates.get(int(item['id']))
                if rate is not None:
                    item.update(rate)
        values = []
        for model, version in rows:
            config = cls.capability(version)
            public = ModelCapabilityService.effective_config(version.gateway_alias, {
                'parametersSchema': config.parameters_schema.model_dump(by_alias=True),
                'defaultParameters': config.default_parameters,
            })
            values.append(
                {
                    'id': str(model.model_id),
                    'versionId': str(version.model_version_id),
                    'displayName': model.display_name,
                    'kind': model.kind,
                    'menuMeta': config.presentation.model_dump(by_alias=True),
                    **public,
                    'referenceRules': config.reference_rules.model_dump(by_alias=True),
                    'gptImageEdit': model.kind == 'image' and version.gateway_alias == 'mm-imagen2',
                    'supportsVideoSample': version.gateway_alias in SEEDANCE_25 and model.connection_id in native_connections,
                    'requestPreview': {
                        'model': version.gateway_alias, 'native': model.connection_id in native_connections,
                    } if version.gateway_alias in preview_models else None,
                    'videoReferenceMode': reference_mode_policy(version.gateway_alias, config.reference_rules) if model.kind == 'video' else None,
                    'availableVariants': grouped.get(version.model_version_id, []),
                    'availability': cls.availability(project, config, runtime_ready),
                }
            )
        return PageModel(
            rows=values,
            total=total,
            pageNum=query.page_num,
            pageSize=query.page_size,
            hasNext=query.page_num * query.page_size < total,
        )

    @classmethod
    async def selected(cls, db, user, project_id, version_id, kind):
        await WorkspaceService.authorize(db, user, project_id, 'generation:create')
        row = await ModelCatalogDao.version(db, project_id, version_id)
        if row is None or row[0].kind != kind:
            WorkspaceService.conflict('MODEL_CAPABILITY_UNAVAILABLE', '模型版本未发布、未授权此项目或类型不匹配')
        return cls.capability(row[1])
