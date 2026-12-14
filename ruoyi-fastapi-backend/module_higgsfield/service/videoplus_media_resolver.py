"""将固定平台文件上传为短期外部地址，不把NAS路径发送给供应商。"""

import asyncio

from pydantic import SecretStr

from module_higgsfield.service.gateway_image_test import native_gateway
from module_higgsfield.service.reference_rendition_cache import cached_image, cached_video
from module_higgsfield.dao.asset_dao import AssetDao
from module_higgsfield.dao.model_dao import ModelDao
from module_higgsfield.dao.provider_upload_dao import ProviderUploadDao
from module_higgsfield.dao.provider_call_dao import ProviderCallDao
from module_higgsfield.service.videoplus_asset_response_service import VideoPlusAssetResponseService
from module_higgsfield.entity.vo.provider_media_policy_vo import ProviderMediaPolicies
from module_higgsfield.service.credential_crypto_service import CredentialCryptoService
from module_higgsfield.service.generation_worker_service import JobExecutionContext
from module_higgsfield.service.job_lease_service import JobLeaseService
from module_higgsfield.service.project_workspace_service import WorkspaceService
from module_higgsfield.service.provider_exchange_service import ProviderExchangeService
from module_higgsfield.service.provider_http_service import ProviderHttpService
from module_higgsfield.service.provider_job_binding_service import ProviderJobBindingService
from module_higgsfield.service.provider_temporary_media_service import ProviderTemporaryMediaService
from module_higgsfield.service.provider_upload_service import ProviderUploadService
from module_higgsfield.service.storage_service import StorageService
from module_higgsfield.service.write_service import WriteService
from module_higgsfield.service.video_reference_adaptation import video_lengths
from module_higgsfield.service.video_reference_padding import SEEDANCE_25, check_video_stream, requires_copy, upload_policy


class VideoPlusMediaResolver(ProviderTemporaryMediaService):
    video_slots = asyncio.Semaphore(2)

    def __init__(
        self,
        *,
        credential_crypto: CredentialCryptoService,
        policies: ProviderMediaPolicies | None = None,
        storage: StorageService | None = None,
    ) -> None:
        super().__init__(credential_crypto=credential_crypto, storage=storage)
        self.policies = policies

    async def __call__(self, context: JobExecutionContext, compiled: dict) -> dict[int, SecretStr]:
        async with context.sessions() as db:
            job, _ = await JobLeaseService.guard(db, context.lease)
            if WriteService.digest(compiled) != WriteService.digest(job.input_snapshot.get('compiled')):
                WorkspaceService.conflict('UPLOAD_SOURCE_INVALID', '媒体清单与固定任务快照不一致')
            model = await ModelDao.version(db, job.model_version_id)
            alias = model.gateway_alias
            roles = model.capabilities.get('referenceRules', {}).get('roles', {})
            standard_25 = alias == 'mm-eva-sd-2.5' or (alias == 'mm-nova-sd-2.5' and 'last_frame' in roles)
            policy = upload_policy(alias, job.model_version_id, self.policies)
            parameters = job.input_snapshot.get('parameters', {})
        media = compiled['media']
        task_type = parameters.get('omni_reference_task_type')
        adapt = standard_25 and compiled.get('videoAdaptation') == 1
        lengths = video_lengths(media, task_type) if adapt else {}
        tail = task_type == 'extend' and parameters.get('extend_direction') != 'before'
        first_video = next(iter(lengths), None)
        for item in media:
            try:
                if not (adapt and item['mediaRole'] == 'reference_video'):
                    requires_copy(item, policy)
            except ValueError as error:
                WorkspaceService.conflict('PROVIDER_MEDIA_UNSUPPORTED', str(error))
        storage = self.storage or StorageService()
        identities, registered = {}, set()
        portrait_ordinals = {item['ordinal']: {'image': 'Image', 'video': 'Video'}[item['mediaType']] for item in media
                             if alias in SEEDANCE_25 and (item['mediaRole'] == 'reference_person' or item.get('virtualPortrait') is True)}
        project = 'eva' if alias.startswith('mm-eva-') else 'nova'
        for item in media:
            padded = None
            if (standard_25 or alias == 'mm-h3') and item['mediaType'] == 'video':
                async with context.sessions() as db:
                    await JobLeaseService.guard(db, context.lease)
                    file = await AssetDao.file(db, int(item['fileId']))
                    if file is None or file.state != '1' or file.sha256 != item['sha256']:
                        WorkspaceService.conflict('UPLOAD_SOURCE_INVALID', '参考视频与固定版本不一致')
                    key = file.storage_key
                try:
                    if adapt:
                        async with self.video_slots:
                            padded = await asyncio.to_thread(cached_video, storage, key, item, lengths[item['ordinal']],
                                                             tail and item['ordinal'] == first_video, policy)
                    else:
                        await asyncio.to_thread(check_video_stream, storage, key, item['mimeType'], h3=alias == 'mm-h3')
                except ValueError as error:
                    WorkspaceService.conflict('PROVIDER_MEDIA_UNSUPPORTED', str(error))
            if item['mediaType'] == 'image' and (requires_copy(item, policy) or
                    policy.image_dimensions and not (item.get('width') and item.get('height'))):
                async with context.sessions() as db:
                    await JobLeaseService.guard(db, context.lease)
                    file = await AssetDao.file(db, int(item['fileId']))
                    if file is None or file.state != '1' or file.sha256 != item['sha256']:
                        WorkspaceService.conflict('UPLOAD_SOURCE_INVALID', '参考图与固定版本不一致')
                    source_key = file.storage_key
                padded = await asyncio.to_thread(cached_image, storage, source_key, item, policy)
            prepared = await self.prepare_upload(
                context, item, required_seconds=policy.required_seconds,
                max_bytes=policy.mime_limits[padded.mime if padded else item['mimeType']],
                registration_project=project if item['ordinal'] in portrait_ordinals else None, padded=padded,
            )
            if prepared.status == 'registered':
                registered.add(item['ordinal'])
            identities[item['ordinal']] = prepared.upload_id
        # 全部上传完成后重新检查有效期；不能为刷新刚返回的短期地址再次创建上传意图。
        urls = {}
        registration_ids = set()
        for ordinal, identity in identities.items():
            if ordinal not in registered:
                async with context.sessions() as db:
                    urls[ordinal] = await ProviderUploadService.ready_url(
                        db, context.lease, identity, required_seconds=policy.required_seconds, crypto=self.crypto
                    )
            if ordinal in portrait_ordinals and identity not in registration_ids:
                registration_ids.add(identity)
                # 先发起所有人物的注册，让供应商同时处理；不能等待第一张就绪才注册第二张。
                await self.person_reference(context, identity, urls.get(ordinal),
                    project=project, asset_type=portrait_ordinals[ordinal], register_only=True)
        portraits = {}
        for ordinal, identity in identities.items():
            if ordinal in portrait_ordinals:
                if identity not in portraits:
                    portraits[identity] = await self.person_reference(context, identity, urls.get(ordinal),
                                                                     project=project, asset_type=portrait_ordinals[ordinal])
                urls[ordinal] = portraits[identity]
        # 必须等全部人物查询结束后再检查，避免后面的慢查询消耗前面地址的剩余有效期。
        for ordinal, identity in identities.items():
            if ordinal not in portrait_ordinals:
                async with context.sessions() as db:
                    urls[ordinal] = await ProviderUploadService.ready_url(
                        db, context.lease, identity, required_seconds=policy.required_seconds, crypto=self.crypto,
                    )
        return urls

    async def person_reference(self, context, upload_id, source, *, project, asset_type, register_only=False, group_id=None):
        """复用同一上传、账号和区域的素材注册事实；结果不明时不重复注册。"""
        async with context.sessions() as db:
            job, now = await JobLeaseService.guard(db, context.lease)
            if job.orchestration_state != '1':
                WorkspaceService.conflict('UPLOAD_STAGE_INVALID', '只能在准备阶段注册或刷新人物素材')
            _, _, _, version, config = await ProviderJobBindingService.require(db, context.lease, job)
            transport = ProviderHttpService.from_versions(config, version, crypto=self.credentials)
            upload = await ProviderUploadDao.get(db, upload_id)
            scope = (upload.asset_version_id, upload.account_id, upload.credential_version_id)
            await ProviderUploadDao.lock_scope(db, *scope)
            original = await ProviderCallDao.get(db, upload.provider_call_id)
            prior = await ProviderUploadDao.registration(db, *scope, project, rendition=original.request_metadata.get('rendition'))
            if prior and prior.provider_upload_id != upload_id:
                prior_call = await ProviderCallDao.locked(db, prior.provider_call_id)
                if prior_call.response_metadata['assetRegistrations'][project]['state'] != 'invalid':
                    upload_id = prior.provider_upload_id
            upload = await ProviderUploadDao.locked(db, upload_id)
            call = await ProviderCallDao.locked(db, upload.provider_call_id)
            registry = dict(call.response_metadata.get('assetRegistrations', {}))
            registration = registry.get(project)
            needs_registration = registration is None or registration.get('state') == 'invalid'
            needs_group = needs_registration and native_gateway(config) and group_id is None
            if needs_registration and not needs_group:
                if source is None:
                    WorkspaceService.conflict('PROVIDER_UPLOAD_UNRESOLVED', '重新注册需要有效的上传地址')
                registration_call = await self.asset_call(db, job, now, upload, 'register', project, context.lease.worker)
                registry[project] = {'state': 'registering', 'callId': str(registration_call.call_id)}
                call.response_metadata = {**call.response_metadata, 'assetRegistrations': registry}
                call.update_time, call.update_by = now, context.lease.worker
            await db.commit()
        if needs_group:
            # 分组接口不持有事务；获取后重新检查注册记录，避免并发重复注册。
            group_id = await transport.virtual_asset_group(project)
            return await self.person_reference(context, upload_id, source, project=project,
                                             asset_type=asset_type, register_only=register_only, group_id=group_id)
        if needs_registration:
            ProviderExchangeService.bind(transport, context, registration_call.call_id)
            response = await transport.register_asset(source.get_secret_value(), project=project, asset_type=asset_type,
                                                      name='人物参考视频' if asset_type == 'Video' else '人物参考图',
                                                      **({'group_id': group_id} if group_id else {}))
            await self.record_asset_call(context, registration_call.call_id, response)
            if response.transport != 'response':
                WorkspaceService.conflict('ASSET_REGISTRATION_UNKNOWN', '注册响应未确认，不会自动重新注册')
            identity = VideoPlusAssetResponseService.registration(response.http_status or 0, response.body)
            async with context.sessions() as db:
                _, now = await JobLeaseService.guard(db, context.lease)
                upload = await ProviderUploadDao.locked(db, upload_id)
                call = await ProviderCallDao.locked(db, upload.provider_call_id)
                registry = dict(call.response_metadata.get('assetRegistrations', {}))
                registration = {'state': 'registered', 'id': identity, 'callId': str(registration_call.call_id)}
                registry[project] = registration
                call.response_metadata = {**call.response_metadata, 'assetRegistrations': registry}
                call.update_time, call.update_by = now, context.lease.worker
                await db.commit()
        if not registration.get('id'):
            WorkspaceService.conflict('ASSET_REGISTRATION_UNKNOWN', '人物素材注册结果待核查，不会自动重复注册')
        if register_only:
            return
        async with context.sessions() as db:
            job, now = await JobLeaseService.guard(db, context.lease)
            upload = await ProviderUploadDao.locked(db, upload_id)
            query_call = await self.asset_call(db, job, now, upload, 'asset_get', project, context.lease.worker)
            await db.commit()
        ProviderExchangeService.bind(transport, context, query_call.call_id)
        response = await transport.get_asset(registration['id'])
        await self.record_asset_call(context, query_call.call_id, response)
        if response.transport != 'response':
            WorkspaceService.conflict('ASSET_QUERY_UNCONFIRMED', '素材查询未确认，保留原注册，不会自动重新注册')
        try:
            state = VideoPlusAssetResponseService.status(response.http_status or 0, response.body, expected_id=registration['id'], expected_type=asset_type)
        except ValueError:
            WorkspaceService.conflict('ASSET_QUERY_UNCONFIRMED', '素材查询没有返回可确认的状态，保留原注册')
        if state in {'Expired', 'Deleted'}:
            async with context.sessions() as db:
                job, now = await JobLeaseService.guard(db, context.lease)
                upload = await ProviderUploadDao.locked(db, upload_id)
                call = await ProviderCallDao.locked(db, upload.provider_call_id)
                registry = dict(call.response_metadata.get('assetRegistrations', {}))
                # 另一任务可能已更新注册，迟到的旧查询不能使新身份失效。
                if registry.get(project) == registration:
                    registry[project] = {**registration, 'state': 'invalid', 'evidenceCallId': str(query_call.call_id)}
                    call.response_metadata = {**call.response_metadata, 'assetRegistrations': registry}
                    call.update_time, call.update_by = now, context.lease.worker
                evidence = await ProviderCallDao.locked(db, query_call.call_id)
                evidence.business_code = 'ASSET_ID_INVALID'
                evidence.response_metadata = {**evidence.response_metadata, 'assetStatus': state}
                evidence.update_time, evidence.update_by = now, context.lease.worker
                await db.commit()
            WorkspaceService.conflict('ASSET_ID_INVALID', '人物素材已明确失效，准备刷新素材后再提交生成')
        if state != 'Active':
            WorkspaceService.conflict('ASSET_PROCESSING' if state == 'Processing' else 'ASSET_REGISTRATION_FAILED',
                '人物参考素材正在处理' if state == 'Processing' else '人物参考素材注册失败')
        return SecretStr(VideoPlusAssetResponseService.reference(response.http_status, response.body, expected_id=registration['id'], expected_type=asset_type))

    @staticmethod
    async def asset_call(db, job, now, upload, operation, project, worker):
        """上传可跨任务复用，但每次注册/查询的网络证据必须属于当前任务。"""
        metadata = {'providerUploadId': str(upload.provider_upload_id),
                    'assetVersionId': str(upload.asset_version_id), 'project': project}
        return await ProviderCallDao.add(db, dict(job_id=job.job_id, account_id=upload.account_id,
            credential_version_id=job.credential_version_id, operation=operation,
            request_hash=WriteService.digest(metadata), request_metadata=metadata,
            state='1', acceptance='unknown', started_time=now,
            create_time=now, update_time=now, create_by=worker, update_by=worker))

    @staticmethod
    async def record_asset_call(context, call_id, response):
        async with context.sessions() as db:
            _, now = await JobLeaseService.guard(db, context.lease)
            call = await ProviderCallDao.locked(db, call_id)
            if call is None or call.job_id != context.lease.job_id:
                raise ValueError('素材调用不属于当前任务')
            received = response.transport == 'response'
            call.state = '2' if received else '3'
            call.acceptance = 'not_applicable' if received else 'unknown'
            call.http_status = response.http_status
            call.finished_time = call.update_time = now
            call.update_by = context.lease.worker
            call.response_metadata = {'transport': response.transport}
            await db.commit()
