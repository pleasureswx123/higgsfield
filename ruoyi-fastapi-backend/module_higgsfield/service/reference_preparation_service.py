"""用户选定参考后，在正式提交使用的上传缓存里提前准备当前通道的媒体。"""

import asyncio
from contextlib import ExitStack
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from sqlalchemy.ext.asyncio import async_sessionmaker

from module_higgsfield.service.reference_rendition_cache import cached_image, cached_video
from module_higgsfield.dao.asset_dao import AssetDao
from module_higgsfield.dao.credential_dao import CredentialDao
from module_higgsfield.dao.job_lease_dao import JobLeaseDao
from module_higgsfield.dao.model_catalog_dao import ModelCatalogDao
from module_higgsfield.dao.provider_call_dao import ProviderCallDao
from module_higgsfield.dao.provider_dao import ProviderDao
from module_higgsfield.dao.provider_upload_dao import ProviderUploadDao
from module_higgsfield.service.asset_registration_recovery import AssetRegistrationRecovery
from module_higgsfield.service.credential_crypto_service import CredentialCryptoService
from module_higgsfield.service.gateway_image_test import IMAGE_PATH, native_gateway, probe_path
from module_higgsfield.service.generation_route_service import GenerationRouteService
from module_higgsfield.service.image_reference_policy import image_edit_upload_policy, validate_image_references
from module_higgsfield.service.model_capability_service import ModelCapabilityService
from module_higgsfield.service.model_catalog_service import ModelCatalogService
from module_higgsfield.service.provider_http_service import ProviderHttpService
from module_higgsfield.service.provider_upload_crypto_service import ProviderUploadCryptoService
from module_higgsfield.service.provider_upload_service import ProviderUploadService
from module_higgsfield.service.provider_upload_stream import ProviderUploadStream
from module_higgsfield.service.project_workspace_service import WorkspaceService
from module_higgsfield.service.reference_compile_service import ReferenceCompileService
from module_higgsfield.service.reference_png_cache import upload_copy
from module_higgsfield.service.storage_io_service import open_source
from module_higgsfield.service.storage_service import StorageService
from module_higgsfield.service.video_reference_adaptation import check_selected_visuals, selected_video_lengths
from module_higgsfield.service.video_reference_padding import (
    SEEDANCE_25, seedance_frame_input, check_audio_inputs, check_image_roles,
    requires_copy,
    upload_policy,
)
from module_higgsfield.service.videoplus_asset_response_service import VideoPlusAssetResponseService
from module_higgsfield.service.write_service import WriteService


class ReferencePreparationService:
    slots = asyncio.Semaphore(2)
    running = set()

    @classmethod
    async def run(cls, bind, user, payload, disconnected, *, renew=False):
        """断开后停止后续素材；已发出的请求用独立会话保存结果，供下一次选择复用。"""
        stopped = asyncio.Event()

        async def obsolete():
            return stopped.is_set() or await disconnected()

        async def work():
            sessions = async_sessionmaker(bind, expire_on_commit=False)
            async with sessions() as db:
                await cls.prepare(db, user, payload, obsolete, renew=renew)

        def finished(task):
            cls.running.discard(task)
            if not task.cancelled():
                task.exception()

        task = asyncio.create_task(work())
        cls.running.add(task)
        task.add_done_callback(finished)
        try:
            await asyncio.shield(task)
        finally:
            stopped.set()

    @classmethod
    async def prepare(cls, db, user, payload, disconnected, *, preview=False, status_only=False, route_out=None, renew=False):
        project, model_id = int(payload.project_id), int(payload.model_version_id)
        async with cls.slots:
            if await disconnected():
                return
            if preview and not status_only:
                await WorkspaceService.authorize(db, user, project, 'asset:download')
            route = await GenerationRouteService.select(db, user, project, model_id, allow_queue=True)
            if route_out is not None:
                route_out.update({key: route[key] for key in ('accountId', 'credentialVersionId', 'connectionVersionId')})
            config = await ProviderDao.version(db, int(route['connectionVersionId']))
            row = await ModelCatalogDao.version(db, project, model_id)
            if not row:
                WorkspaceService.conflict('REFERENCE_MODEL_UNAVAILABLE', '当前模型不可用，请重新选择')
            if config.adapter_version != 'videoplus-v1' or not native_gateway(config):
                return
            model, version = row
            alias = version.gateway_alias
            image = model.kind == 'image'
            if image and (probe_path(config) != IMAGE_PATH or alias != 'mm-imagen2'):
                return
            cap = ModelCatalogService.capability(version)
            compiled = await ReferenceCompileService.resolve(
                db,
                user,
                project,
                payload,
                {name: rule.media_types for name, rule in cap.reference_rules.roles.items()},
            )
            ModelCapabilityService.references(cap, compiled, require_complete=False)
            media = compiled['media']
            policy = image_edit_upload_policy() if image else upload_policy(alias, model_id)
            lengths = {}
            if image:
                validate_image_references(media, temporary_upload=True)
            else:
                effective, _ = seedance_frame_input(alias, media, cap.reference_rules, payload.task_type)
                check_audio_inputs(effective, payload.task_type)
                check_image_roles(alias, effective, cap.reference_rules)
                if alias == 'mm-eva-sd-2.5' or (
                    alias == 'mm-nova-sd-2.5' and 'last_frame' in cap.reference_rules.roles
                ):
                    check_selected_visuals(media)
                    lengths = selected_video_lengths(media, payload.task_type)
            for item in media:
                if item['mediaType'] == 'audio':
                    requires_copy(item, policy)
            keys = {item['fileId']: (await AssetDao.file(db, int(item['fileId']))).storage_key for item in media}
            credential = await CredentialDao.version(db, int(route['credentialVersionId']))
            crypto = CredentialCryptoService()
            transport = ProviderHttpService.from_versions(config, credential, crypto=crypto)
            site = 'eva' if alias.startswith('mm-eva-') else 'nova'
            owner = dict(
                preparation_project_id=project,
                actor_id=user.user.user_id,
                account_id=int(route['accountId']),
                credential_version_id=int(route['credentialVersionId']),
            )
            await db.commit()
            storage = StorageService()
            rows = []
            upload_crypto = ProviderUploadCryptoService(crypto.keyring)
            for item in media:
                if await disconnected():
                    return
                key = keys[item['fileId']]
                padded = None
                if item['ordinal'] in lengths:
                    tail = (
                        payload.task_type == 'extend'
                        and payload.extend_direction != 'before'
                        and item['ordinal'] == next(iter(lengths))
                    )
                    padded = await asyncio.to_thread(
                        cached_video, storage, key, item, lengths[item['ordinal']], tail, policy
                    )
                elif item['mediaType'] == 'image' and (
                    requires_copy(item, policy)
                    or policy.image_dimensions
                    and not (item.get('width') and item.get('height'))
                ):
                    padded = await asyncio.to_thread(cached_image, storage, key, item, policy, preserve_alpha=image)
                if await disconnected():
                    return
                portrait = alias in SEEDANCE_25 and (item['mediaRole'] == 'reference_person' or item.get('virtualPortrait'))
                if preview:
                    result = await cls.preview_item(db, owner, transport, upload_crypto, item,
                                                    padded.digest if padded else None, policy.required_seconds,
                                                    site if portrait else None)
                    if status_only:
                        result.pop('url', None)
                    # 编译时角色可能被归一化或合并，按原始引用序号回传。
                    rows.extend({'ordinal': source['ordinal'], 'assetVersionId': str(item['assetVersionId']),
                                 'compiledOrdinal': item['ordinal'], **result}
                                for source in compiled['sources'] if source['compiledOrdinal'] == item['ordinal'])
                    continue
                if renew and portrait:
                    await cls.renew_expired(db, owner, transport, upload_crypto, item,
                                            padded.digest if padded else None, policy.required_seconds, site)
                await cls.prepare_item(
                    db,
                    owner,
                    transport,
                    upload_crypto,
                    storage,
                    key,
                    item,
                    padded,
                    policy.required_seconds,
                    policy.mime_limits[padded.mime if padded else item['mimeType']],
                    site if portrait else None,
                )
            if preview:
                return rows

    @classmethod
    async def renew_expired(cls, db, owner, transport, crypto, item, rendition, seconds, site):
        # 客户端只能请求复核。只有供应商确认当前身份失效，才允许重新注册。
        scope = (int(item['assetVersionId']), owner['account_id'], owner['credential_version_id'])
        upload = await ProviderUploadDao.registration(db, *scope, site, rendition=rendition)
        if not upload:
            return
        call_id = upload.provider_call_id
        call = await ProviderCallDao.get(db, call_id)
        entry = dict(call.response_metadata['assetRegistrations'][site])
        if entry['state'] != 'registered':
            return
        result = await cls.preview_item(db, owner, transport, crypto, item, rendition, seconds, site)
        if result['state'] != 'expired':
            return
        await ProviderUploadDao.lock_scope(db, *scope)
        latest = await ProviderUploadDao.registration(db, *scope, site, rendition=rendition)
        if latest and latest.provider_call_id == call_id:
            locked = await ProviderCallDao.locked(db, call_id)
            if locked.response_metadata['assetRegistrations'][site] == entry:
                AssetRegistrationRecovery.save(locked, site, dict(entry, state='invalid'),
                                               await JobLeaseDao.now(db), 'reference-preparation')
        await db.commit()

    @classmethod
    async def check_ready(cls, db, user, payload):
        # 在受理事务加锁前核对供应商，避免外部查询占用写锁或提交受理事务。
        from module_higgsfield.entity.vo.generation_input_vo import VideoReferenceCheck

        async def never_disconnected():
            return False

        task = payload.parameters.get('omni_reference_task_type')
        route = {}
        try:
            check = VideoReferenceCheck(
                project_id=payload.project_id, model_version_id=payload.model_version_id,
                references=payload.references, task_type=task if task in ('edit', 'extend') else None,
                extend_direction=payload.parameters.get('extend_direction') if task == 'extend' else None,
            )
            rows = await cls.prepare(db, user, check, never_disconnected, preview=True, status_only=True, route_out=route)
        except (ValueError, TimeoutError):
            WorkspaceService.conflict('REFERENCE_CHECK_FAILED', '暂时无法核对参考素材，请重新检查')
        # 非直传通道沿用原有的输入校验。
        if rows is not None:
            now = await JobLeaseDao.now(db) if any(r.get('validUntil') for r in rows) else None
            states = {(r['ordinal'], r['assetVersionId']): r for r in rows}
            for item in payload.references:
                row = states.get((item.ordinal, str(item.asset_version_id)))
                if row and row.get('validUntil') and datetime.fromisoformat(row['validUntil']) <= now:
                    WorkspaceService.conflict('REFERENCE_NOT_READY', '参考素材地址已过期，请重新检查')
                if not row or row['state'] != 'ready':
                    reason = '未通过审核，请更换素材' if row and row['state'] == 'failed' else '尚未就绪，请重新检查'
                    WorkspaceService.conflict('REFERENCE_NOT_READY', f'第 {item.ordinal + 1} 项参考素材{reason}')
        await db.commit()
        return route

    @staticmethod
    async def preview_item(db, owner, transport, crypto, item, rendition, seconds, site):
        """沿用正式上传的复用范围，不发起上传、注册、重试或生成。"""
        scope = (int(item['assetVersionId']), owner['account_id'], owner['credential_version_id'])
        if not site:
            deadline = await JobLeaseDao.now(db) + timedelta(seconds=seconds)
            upload = await ProviderUploadDao.reusable(db, *scope, deadline, rendition=rendition)
            if not upload or not upload.url_ciphertext:
                return {'state': 'pending'}
            url = crypto.decrypt(upload.url_ciphertext, upload.provider_upload_id, upload.credential_version_id)
            address = urlsplit(url)
            if address.scheme not in ('http', 'https') or not address.hostname:
                return {'state': 'pending'}
            return {'state': 'ready', 'url': url, 'validUntil': (upload.expires_time - timedelta(seconds=seconds)).isoformat()}

        upload = await ProviderUploadDao.registration(db, *scope, site, rendition=rendition)
        if not upload:
            return {'state': 'unregistered'}
        call = await ProviderCallDao.get(db, upload.provider_call_id)
        entry = call.response_metadata['assetRegistrations'][site]
        if entry.get('state') != 'registered':
            return {'state': 'registering' if entry.get('state') == 'registering' else 'unregistered'}
        identity = entry.get('id')
        if not isinstance(identity, str) or not identity.strip():
            return {'state': 'unknown'}
        # 查询期间释放数据库事务，下载签名地址不能替代人物素材 ID。
        await db.commit()
        try:
            async with asyncio.timeout(6):
                response = await transport.get_asset(identity)
            body = response.body
            state = VideoPlusAssetResponseService.status(
                response.http_status or 0, body, expected_id=identity, expected_type=item['mediaType'].capitalize())
            if body.get('ProjectName') and body['ProjectName'] != site:
                return {'state': 'unknown'}
        except (TimeoutError, ValueError):
            return {'state': 'unknown'}
        if state == 'Active':
            return {'state': 'ready', 'url': 'asset://' + identity}
        if state == 'Failed':
            reason = VideoPlusAssetResponseService.rejection_reason(body)
            return {'state': 'failed', 'reason': reason or '供应商未提供可展示的具体原因'}
        return {'state': 'processing' if state == 'Processing' else 'expired'}

    @staticmethod
    async def intent(db, owner, operation, metadata, now):
        return await ProviderCallDao.add(
            db,
            dict(
                **owner,
                operation=operation,
                request_metadata=metadata,
                request_hash=WriteService.digest(metadata),
                started_time=now,
                state='1',
                acceptance='unknown',
                create_time=now,
                update_time=now,
                create_by='reference-preparation',
                update_by='reference-preparation',
            ),
        )

    @staticmethod
    def bind_evidence(db, transport, call_id):
        sessions = async_sessionmaker(db.bind, expire_on_commit=False)

        async def save(identity, evidence):
            async with sessions() as session:
                call = await ProviderCallDao.locked(session, call_id)
                exchanges = dict(call.request_metadata.get('exchanges', {}))
                exchanges[identity] = {**exchanges.get(identity, {}), **evidence}
                call.request_metadata = {**call.request_metadata, 'exchanges': exchanges}
                await session.commit()

        transport.evidence_writer = save

    @classmethod
    async def prepare_item(cls, db, owner, transport, crypto, storage, key, item, padded, seconds, maximum, site):
        scope = (int(item['assetVersionId']), owner['account_id'], owner['credential_version_id'])
        rendition = padded.digest if padded else None
        for attempt in range(16):
            await ProviderUploadDao.lock_scope(db, *scope)
            now = await JobLeaseDao.now(db)
            if site:
                old = await ProviderUploadDao.registration(db, *scope, site, rendition=rendition)
                if old:
                    call = await ProviderCallDao.get(db, old.provider_call_id)
                    entry = call.response_metadata['assetRegistrations'][site]
                    if entry['state'] != 'invalid':
                        await db.commit()
                        return
            upload = await ProviderUploadDao.reusable(
                db, *scope, now + timedelta(seconds=seconds), rendition=rendition
            )
            if upload or not await ProviderUploadDao.unresolved(db, *scope, rendition=rendition, unknown_job_id=0):
                break
            await db.commit()
            if not site or attempt == 15:
                return
            await asyncio.sleep(1)
        if not upload:
            upload = await cls.upload_file(
                db, owner, transport, crypto, storage, key, item, padded, seconds, maximum, now
            )
            if upload is None:
                return
        if site:
            await cls.register_portrait(db, owner, transport, crypto, upload, item, site)
        await db.commit()

    @classmethod
    async def upload_file(cls, db, owner, transport, crypto, storage, key, item, padded, seconds, maximum, now):
        rendition = padded.digest if padded else None
        size, mime, digest = (
            (padded.size, padded.mime, rendition)
            if padded
            else (int(item['byteSize']), item['mimeType'], item['sha256'])
        )
        metadata = dict(
            assetVersionId=item['assetVersionId'],
            fileId=item['fileId'],
            sha256=digest,
            byteSize=str(size),
            mimeType=mime,
            nativeUpload=True,
            requiredSeconds=seconds,
            preparationDeadline=(
                now + timedelta(seconds=transport.connection.config.operation_timeout_seconds + 120)
            ).isoformat(),
        )
        if rendition:
            metadata.update(rendition=rendition, sourceSha256=item['sha256'])
        call = await cls.intent(db, owner, 'upload', metadata, now)
        upload = await ProviderUploadDao.add(
            db,
            dict(
                asset_version_id=int(item['assetVersionId']),
                account_id=owner['account_id'],
                credential_version_id=owner['credential_version_id'],
                provider_call_id=call.call_id,
                create_by='reference-preparation',
                update_by='reference-preparation',
                create_time=now,
                update_time=now,
            ),
        )
        upload_id, call_id = upload.provider_upload_id, call.call_id
        await db.commit()
        async with open_source(storage, key) as source:
            with ExitStack() as stack:
                stream = stack.enter_context(padded.path.open('rb')) if padded else source
                if not padded and mime == 'image/png':
                    copy = await upload_copy(source, item['assetVersionId'], digest, size)
                    if copy:
                        stream = stack.enter_context(copy.open('rb'))
                        size, digest = copy.stat().st_size, copy.stem
                        call = await ProviderCallDao.locked(db, call_id)
                        call.request_metadata = {
                            **metadata,
                            'sourceSha256': item['sha256'],
                            'sourceByteSize': str(item['byteSize']),
                            'sha256': digest,
                            'byteSize': str(size),
                            'losslessPng': True,
                        }
                        call.request_hash = WriteService.digest(call.request_metadata)
                        await db.commit()
                cls.bind_evidence(db, transport, call_id)
                result = await transport.upload(
                    ProviderUploadStream(
                        stream,
                        file_name='reference-' + item['fileId'],
                        mime_type=mime,
                        byte_size=size,
                        sha256=digest,
                        max_bytes=maximum,
                    )
                )
        upload = await ProviderUploadDao.locked(db, upload_id)
        call = await ProviderCallDao.locked(db, call_id)
        if upload.state != '0':
            await db.commit()
            return
        await ProviderUploadService.finish(
            db, upload, call, await JobLeaseDao.now(db), result, crypto, 'reference-preparation'
        )
        if upload.state != '1':
            return
        return upload

    @classmethod
    async def register_portrait(cls, db, owner, transport, crypto, upload, item, site):
        upload_id = upload.provider_upload_id
        url = crypto.decrypt(upload.url_ciphertext, upload_id, owner['credential_version_id'])
        await db.commit()
        group_call = await cls.intent(db, owner, 'asset_get', dict(
            project=site, providerUploadId=str(upload_id), assetVersionId=item['assetVersionId'], groupAction='resolve'
        ), await JobLeaseDao.now(db))
        await db.commit()
        cls.bind_evidence(db, transport, group_call.call_id)
        group = None
        try:
            group = await transport.virtual_asset_group(site)
        finally:
            await AssetRegistrationRecovery.finish_group(
                db, group_call.call_id, await JobLeaseDao.now(db), 'resolved' if group else 'unknown')
        scope = (upload.asset_version_id, owner['account_id'], owner['credential_version_id'])
        await ProviderUploadDao.lock_scope(db, *scope)
        original = await ProviderCallDao.get(db, upload.provider_call_id)
        prior = await ProviderUploadDao.registration(db, *scope, site, rendition=original.request_metadata.get('rendition'))
        if prior:
            prior_call = await ProviderCallDao.locked(db, prior.provider_call_id)
            if prior_call.response_metadata['assetRegistrations'][site]['state'] != 'invalid':
                await db.commit()
                return
        call = await ProviderCallDao.locked(db, upload.provider_call_id)
        registry = dict(call.response_metadata.get('assetRegistrations', {}))
        if registry.get(site, {}).get('state') in {'registered', 'registering'}:
            await db.commit()
            return
        now = await JobLeaseDao.now(db)
        if AssetRegistrationRecovery.needs_refresh(upload, call, now):
            await db.commit()
            return
        registration = await cls.intent(
            db,
            owner,
            'register',
            dict(project=site, providerUploadId=str(upload_id), assetVersionId=item['assetVersionId']),
            await JobLeaseDao.now(db),
        )
        asset_type = {'image': 'Image', 'video': 'Video'}[item['mediaType']]
        pending = AssetRegistrationRecovery.pending(registration.call_id, asset_type, group)
        registry[site] = pending
        call.response_metadata = {**call.response_metadata, 'assetRegistrations': registry}
        await db.commit()
        cls.bind_evidence(db, transport, registration.call_id)
        response = await transport.register_asset(
            url, project=site, asset_type=asset_type, name=pending['name'], group_id=group
        )
        upload = await ProviderUploadDao.locked(db, upload_id)
        call = await ProviderCallDao.locked(db, upload.provider_call_id)
        registration = await ProviderCallDao.locked(db, registration.call_id)
        registration.state = '2' if response.transport == 'response' else '3'
        registration.finished_time = registration.update_time = await JobLeaseDao.now(db)
        registration.http_status = response.http_status
        registration.response_metadata = {'transport': response.transport}
        try:
            identity = VideoPlusAssetResponseService.registration(response.http_status or 0, response.body)
        except ValueError:
            failure = AssetRegistrationRecovery.failure(response.body, response.http_status)
            registration.response_metadata = {**registration.response_metadata, **failure}
            if failure.get('urlExpired') and call.response_metadata['assetRegistrations'].get(site) == pending:
                upload.state = '4'
                AssetRegistrationRecovery.save(call, site, dict(pending, state='invalid', refreshUpload=True),
                                               registration.finished_time, 'reference-preparation')
            await db.commit()
            return
        registry = dict(call.response_metadata['assetRegistrations'])
        if registry.get(site) != pending:
            await db.commit()
            return
        registry[site] = dict(state='registered', id=identity, callId=str(registration.call_id))
        call.response_metadata = {**call.response_metadata, 'assetRegistrations': registry}
        registration.acceptance = 'not_applicable'
        await db.commit()
        query = await cls.intent(
            db,
            owner,
            'asset_get',
            dict(project=site, providerUploadId=str(upload_id), assetVersionId=item['assetVersionId']),
            await JobLeaseDao.now(db),
        )
        await db.commit()
        cls.bind_evidence(db, transport, query.call_id)
        result = await transport.get_asset(identity)
        query = await ProviderCallDao.locked(db, query.call_id)
        query.http_status = result.http_status
        query.state = '2' if result.transport == 'response' else '3'
        query.finished_time = query.update_time = await JobLeaseDao.now(db)
        query.response_metadata = {'transport': result.transport}
        if result.transport == 'response':
            try:
                state = VideoPlusAssetResponseService.status(result.http_status, result.body, expected_id=identity, expected_type=asset_type)
            except ValueError:
                pass
            else:
                query.acceptance = 'not_applicable'
                query.response_metadata = {'assetStatus': state}
