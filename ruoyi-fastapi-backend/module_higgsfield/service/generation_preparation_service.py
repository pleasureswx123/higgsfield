"""受理和输入检查共享固定输入、路由与实际计价版本，事务由调用方管理。"""

from sqlalchemy.ext.asyncio import AsyncSession

from module_admin.entity.vo.user_vo import CurrentUserModel
from module_higgsfield.dao.generation_read_dao import GenerationReadDao
from module_higgsfield.dao.provider_dao import ProviderDao
from module_higgsfield.service.gateway_image_test import IMAGE_PATH, native_gateway, probe_path
from module_higgsfield.dao.job_lease_dao import JobLeaseDao
from module_higgsfield.entity.vo.generation_input_vo import GenerationInput
from module_higgsfield.service.project_workspace_service import WorkspaceService
from module_higgsfield.service.estimate_token_service import EstimateTokenService
from module_higgsfield.service.generation_input_service import GenerationInputService
from module_higgsfield.service.generation_price_service import GenerationPriceService
from module_higgsfield.service.generation_route_service import GenerationRouteService


class GenerationPreparationService:
    @staticmethod
    async def prepare(
        db: AsyncSession,
        user: CurrentUserModel,
        payload: GenerationInput,
        *,
        currencies: dict[str, str],
        tokens: EstimateTokenService | None = None,
    ) -> dict:
        scope = {}
        if payload.video_stage == 'final':
            source = await GenerationReadDao.job(db, int(payload.source_job_id))
            if source is None or source.project_id != int(payload.project_id):
                WorkspaceService.conflict('RESOURCE_NOT_FOUND', '样片不存在或无权访问')
            await WorkspaceService.authorize(db, user, source.project_id, 'generation:read', owner_id=source.actor_id)
            scope['sample_route'] = source.input_snapshot.get('route', {})
        route = await GenerationRouteService.select(
            db, user, int(payload.project_id), int(payload.model_version_id), allow_queue=True, **scope
        )
        config = await ProviderDao.version(db, int(route['connectionVersionId']))
        prepared = await GenerationInputService.prepare(
            db, user, payload, native_image=payload.kind == 'image' and probe_path(config) == IMAGE_PATH,
            native_video=payload.kind == 'video' and native_gateway(config),
        )
        now = await JobLeaseDao.now(db)
        prices = await GenerationPriceService.freeze(
            db,
            variant_id=int(prepared['modelVariantId']),
            account_id=int(route['accountId']),
            currencies=currencies,
            at=now,
        )
        # 新任务只固定实际计价依据，不预测Token、不预占预算。
        estimate = {'mode': 'actual_usage', 'estimates': {}}
        return {**prepared, 'route': route, 'prices': prices, 'estimate': estimate, 'acceptedAt': now}
