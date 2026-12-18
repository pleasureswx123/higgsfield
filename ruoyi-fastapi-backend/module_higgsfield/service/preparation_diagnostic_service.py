"""仅记录准备异常的白名单类别，不保存异常正文。"""
from exceptions.exception import ServiceWarning
from module_higgsfield.dao.preparation_diagnostic_dao import PreparationDiagnosticDao
from module_higgsfield.dao.job_event_dao import JobEventDao


class PreparationDiagnosticService:
    MESSAGES = {
        'UPLOAD_IN_PROGRESS': '素材还在上传，任务已保存。上传完成后会自动继续，请勿重复生成。',
        'UPLOAD_REFRESH': '临时链接已过期或剩余时间不足，后台会重新上传素材。',
        'UPLOAD_WAIT_LIMIT': '素材上传未能就绪，已停止等待。请检查参考文件或联系管理员核查上传服务，再重新生成。',
        'ASSET_WAIT_LIMIT': '人物素材长时间未就绪，已停止等待。请管理员核查素材审核状态，确认后再生成。',
        'PREPARATION_WAIT_LIMIT': '素材准备多次未完成，已停止自动处理。请检查参考素材，或联系管理员查看调用详情。',
        'UPLOAD_ADDRESS_UNUSABLE': '供应商返回的素材地址不可用，后台会核对重传次数。',
        'ASSET_ID_INVALID': '人物素材已明确失效，后台会刷新素材后再提交生成，无需重复点击。',
        'ASSET_QUERY_UNCONFIRMED': '人物素材状态暂未确认，后台会继续查询；不会因此重新注册或提交生成。',
        'ASSET_RENEWAL_EXHAUSTED': '人物素材刷新后再次失效，已停止自动注册，请核查供应商素材状态；尚未提交生成。',
        'PROVIDER_UPLOAD_UNRESOLVED': '上传地址尚未确认可用或有效期不足，后台会重新核查；尚未提交生成。',
        'ASSET_PROCESSING': '虚拟人物素材正在供应商素材库处理中，后台会继续查询，无需再次点击生成。',
        'ASSET_REGISTRATION_FAILED': '供应商未通过虚拟人物素材注册，请核查或更换参考图片或视频；尚未提交视频生成。',
        'ASSET_REGISTRATION_REJECTED': '供应商未通过人物素材注册，已停止自动重试。请更换参考素材后再生成。',
        'ASSET_REGISTRATION_CHECKING': '人物素材注册结果待确认，后台正在核查原素材组，尚未提交生成。',
        'ASSET_REGISTRATION_BLOCKED': '无法确认人物素材注册结果，已停止自动重试，尚未提交生成。请联系管理员核对原素材组和注册记录。',
        'ASSET_REGISTRATION_UNKNOWN': '虚拟人物素材注册结果尚未确认，请联系平台管理员核查；不会自动重复注册或生成。',
        'PROVIDER_MEDIA_UNSUPPORTED': '参考素材类型或文件大小不符合该模型要求，请更换素材。',
        'PROVIDER_BINDING_INVALID': '原任务的供应商账号与固定凭据绑定不完整，准备暂未完成。',
        'PROVIDER_CREDENTIAL_UNAVAILABLE': '原任务固定凭据或连接当前不可用，不会自动切换凭据。',
        'PROVIDER_ADAPTER_UNSUPPORTED': '固定模型或连接与当前适配器不兼容，准备暂未完成。',
        'PREPARATION_TIMEOUT': '本次准备处理超过等待时限，后台已安排后续处理。',
        'PREPARATION_FAILED': '本次准备处理发生异常，具体原因需管理员核查。',
    }

    @classmethod
    def classify(cls, error):
        if isinstance(error, TimeoutError):
            return 'PREPARATION_TIMEOUT'
        code = error.data.get('errorCode') if isinstance(error, ServiceWarning) and isinstance(error.data, dict) else None
        return code if isinstance(code, str) and code in cls.MESSAGES else 'PREPARATION_FAILED'

    @classmethod
    async def record(cls, db, job, now, worker, code):
        if code not in cls.MESSAGES:
            raise ValueError('准备诊断代码不在白名单中')
        if job.orchestration_state not in {'0', '1', '6'} and not (
            job.orchestration_state == '5' and job.upstream_state == '0' and job.cancel_state == '0'
        ):
            return
        prior = await PreparationDiagnosticDao.latest(db, job)
        data = prior.before_after if prior else {}
        if data == {'code': code, 'revision': str(job.revision)}:
            return
        job.revision += 1
        job.event_sequence += 1
        job.update_time, job.update_by = now, worker
        await PreparationDiagnosticDao.add(db, job, now, worker, code)
        await JobEventDao.state(db, job, now, worker)

    @classmethod
    async def read(cls, db, job):
        if job.orchestration_state not in {'0', '1', '6'} and not (
            job.orchestration_state == '5' and job.upstream_state == '0' and job.cancel_state == '0'
        ):
            return None
        row = await PreparationDiagnosticDao.latest(db, job)
        data = row.before_after if row and isinstance(row.before_after, dict) else {}
        code = data.get('code')
        if data.get('revision') != str(job.revision) or not isinstance(code, str) or code not in cls.MESSAGES:
            return None
        return {'code': code, 'phase': 'prepare', 'message': cls.MESSAGES[code]}
