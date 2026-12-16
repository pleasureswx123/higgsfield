from typing import Annotated

from fastapi import Header, Query, Request

from common.aspect.pre_auth import PreAuthDependency
from common.router import APIRouterPro
from module_higgsfield.controller.project_workspace_controller import Db, Key, ProjectId, User, mutation_response
from module_higgsfield.entity.vo.generation_action_vo import GenerationCancel, GenerationRetryArchive
from module_higgsfield.entity.vo.generation_input_vo import GenerationInput, VideoReferenceCheck
from module_higgsfield.service.reference_preparation_service import ReferencePreparationService
from module_higgsfield.service.video_reference_check_service import VideoReferenceCheckService
from module_higgsfield.entity.vo.generation_query_vo import GenerationQuery, GenerationActivityQuery
from module_higgsfield.service.generation_activity_service import GenerationActivityService
from module_higgsfield.service.generation_accept_service import GenerationAcceptService
from module_higgsfield.service.generation_archive_retry_service import GenerationArchiveRetryService
from module_higgsfield.service.generation_cancel_service import GenerationCancelService
from module_higgsfield.service.generation_policy_service import GenerationPolicyService
from module_higgsfield.service.generation_read_service import GenerationReadService
from module_higgsfield.service.generation_validation_service import GenerationValidationService
from module_higgsfield.service.task_event_service import TaskEventService
from module_higgsfield.service.project_activity_stream_service import ProjectActivityStreamService
from module_higgsfield.service.project_workspace_service import WorkspaceService
from utils.response_util import ResponseUtil

generation_controller = APIRouterPro(
    prefix='/api/v1', tags=['制作平台-生成任务'], order_num=87, dependencies=[PreAuthDependency()]
)


@generation_controller.post('/generations/prepare-references', summary='提前准备已选参考素材')
async def prepare_references(request: Request, payload: VideoReferenceCheck, db: Db, user: User, renew: bool = False):
    try:
        await ReferencePreparationService.run(db.bind, user, payload, request.is_disconnected, renew=renew)
    except ValueError:
        WorkspaceService.conflict('REFERENCE_PREPARATION_FAILED', '参考素材尚未准备完成，请重新检查')
    return ResponseUtil.success()


@generation_controller.post('/generations/reference-status', summary='核对参考素材可用性，下载地址按权限返回')
async def reference_status(request: Request, payload: VideoReferenceCheck, db: Db, user: User, include_urls: bool = False):
    try:
        rows = await ReferencePreparationService.prepare(
            db, user, payload, request.is_disconnected, preview=True, status_only=not include_urls
        )
    except ValueError:
        WorkspaceService.conflict('REFERENCE_CHECK_FAILED', '暂时无法核对参考素材，请重新检查')
    return ResponseUtil.success(data={'required': rows is not None, 'rows': rows or []},
                                headers={'Cache-Control': 'no-store'})


@generation_controller.post('/generations/preview-references', summary='查看当前模型已准备的参考地址和审核状态')
async def preview_references(request: Request, payload: VideoReferenceCheck, db: Db, user: User):
    try:
        rows = await ReferencePreparationService.prepare(db, user, payload, request.is_disconnected, preview=True)
    except ValueError:
        WorkspaceService.conflict('REFERENCE_PREVIEW_UNAVAILABLE', '暂时无法核对素材地址，请检查参考素材')
    return ResponseUtil.success(data=rows or [], headers={'Cache-Control': 'private, no-store'})


@generation_controller.post('/generations/check-video-references', summary='只读检查视频参考素材及可适配性')
async def check_video_references(request: Request, payload: VideoReferenceCheck, db: Db, user: User):
    return ResponseUtil.success(data=await VideoReferenceCheckService.check(db, user, payload))


@generation_controller.post('/generations/validate', summary='检查生成可受理性，不预占或发起消费')
async def validate_generation(request: Request, payload: GenerationInput, db: Db, user: User):
    return ResponseUtil.success(
        data=await GenerationValidationService.validate(
            db, user, payload, GenerationPolicyService.configured()
        )
    )


@generation_controller.post('/generations', summary='原子受理任务，实际用量事后计费')
async def accept_generation(request: Request, payload: GenerationInput, key: Key, db: Db, user: User):
    policy = GenerationPolicyService.configured()
    return mutation_response(
        await GenerationAcceptService.accept(
            db, user, payload, key, currencies=policy.currencies(), missing_budget_policy=policy.missing_budget_policy
        )
    )


@generation_controller.post('/generations/{job_id}/cancel', summary='取消明确未提交的任务并释放原预占')
async def cancel(request: Request, job_id: ProjectId, payload: GenerationCancel, key: Key, db: Db, user: User):
    return mutation_response(await GenerationCancelService.cancel(db, user, job_id, payload, key))


@generation_controller.post('/generations/{job_id}/retry-archive', summary='仅重试已有失败输出的归档')
async def retry_archive(request: Request, job_id: ProjectId, payload: GenerationRetryArchive, key: Key, db: Db, user: User):
    return mutation_response(await GenerationArchiveRetryService.retry(db, user, job_id, payload, key))


@generation_controller.get('/generations', summary='分页读取当前授权范围内的生成任务')
async def listing(request: Request, query: Annotated[GenerationQuery, Query()], db: Db, user: User):
    return ResponseUtil.success(model_content=await GenerationReadService.listing(db, user, query))


@generation_controller.get('/generations/activity', summary='合并读取个人任务状态和授权项目进行中数量')
async def activity(request: Request, query: Annotated[GenerationActivityQuery, Query()], db: Db, user: User):
    return ResponseUtil.success(data=await GenerationActivityService.read(db, user, query))


@generation_controller.get('/projects/{project_id}/generation-events', summary='订阅授权项目任务变化，断线后重新同步快照')
async def project_events(request: Request, project_id: ProjectId, db: Db, user: User):
    scope = await ProjectActivityStreamService.authorize(db, user, project_id)
    await db.rollback()
    return ResponseUtil.streaming(
        data=ProjectActivityStreamService.stream(request, request.headers.get('authorization', ''),
            project_id, user.user.user_id, scope), media_type='text/event-stream',
        headers={'Cache-Control': 'no-store', 'X-Accel-Buffering': 'no'},
    )


@generation_controller.get('/generations/{job_id}/input', summary='读取已授权生成任务的固定输入')
async def original_input(request: Request, job_id: ProjectId, db: Db, user: User):
    return ResponseUtil.success(data=await GenerationReadService.input(db, user, job_id))


@generation_controller.get('/generations/{job_id}', summary='读取任务聚合状态与已授权输出快照')
async def snapshot(request: Request, job_id: ProjectId, db: Db, user: User):
    return ResponseUtil.success(data=await GenerationReadService.snapshot(db, user, job_id, include_media_urls=True),
                                headers={'Cache-Control': 'no-store'})


@generation_controller.get('/generations/{job_id}/events', summary='订阅任务持久事件与重放')
async def events(
    request: Request,
    job_id: ProjectId,
    db: Db,
    user: User,
    last_event_id: Annotated[str | None, Header(alias='Last-Event-ID', max_length=40)] = None,
):
    sequence = TaskEventService.cursor(job_id, last_event_id)
    frames, sequence, visibility = await TaskEventService.batch(db, user, job_id, sequence)
    await db.rollback()
    token = request.headers.get('authorization', '')
    return ResponseUtil.streaming(
        data=TaskEventService.stream(request, token, job_id, sequence, frames, visibility),
        media_type='text/event-stream',
        headers={'Cache-Control': 'no-store', 'X-Accel-Buffering': 'no'},
    )
