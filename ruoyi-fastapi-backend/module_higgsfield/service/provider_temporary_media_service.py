"""供应商任务共用的临时媒体上传与地址复用。"""

import asyncio
from contextlib import ExitStack
from module_higgsfield.service.reference_png_cache import upload_copy

from module_higgsfield.service.reference_rendition_cache import cached_image
from module_higgsfield.service.generation_access_service import GenerationAccessService
from module_higgsfield.service.image_reference_policy import image_edit_upload_policy
from module_higgsfield.dao.asset_dao import AssetDao
from module_higgsfield.service.job_lease_service import JobLeaseService
from module_higgsfield.service.project_workspace_service import WorkspaceService
from module_higgsfield.service.provider_exchange_service import ProviderExchangeService
from module_higgsfield.service.provider_http_service import ProviderHttpService
from module_higgsfield.service.provider_job_binding_service import ProviderJobBindingService
from module_higgsfield.service.provider_upload_crypto_service import ProviderUploadCryptoService
from module_higgsfield.service.provider_upload_service import ProviderUploadService
from module_higgsfield.service.provider_upload_stream import ProviderUploadStream
from module_higgsfield.service.storage_io_service import open_source
from module_higgsfield.service.storage_service import StorageService


class ProviderTemporaryMediaService:
    def __init__(self, *, credential_crypto, storage=None):
        self.credentials = credential_crypto
        self.storage = storage
        self.crypto = ProviderUploadCryptoService(credential_crypto.keyring)

    async def resolve_urls(self, context, media, *, required_seconds, max_bytes):
        """按固定序号取得原文件地址，全部上传完成后再次检查剩余有效期。"""
        uploads = {}
        for item in media:
            padded = None
            if int(item['byteSize']) > max_bytes:
                async with context.sessions() as db:
                    job, _ = await JobLeaseService.guard(db, context.lease)
                    await GenerationAccessService.require(db, job)
                    file = await AssetDao.file(db, int(item['fileId']))
                    if file is None or file.state != '1' or file.sha256 != item['sha256']:
                        WorkspaceService.conflict('UPLOAD_SOURCE_INVALID', '固定文件已不可读取')
                    key = file.storage_key
                padded = await asyncio.to_thread(
                    cached_image, self.storage or StorageService(), key, item, image_edit_upload_policy(max_bytes),
                    preserve_alpha=True,
                )
            prepared = await self.prepare_upload(
                context, item, required_seconds=required_seconds, max_bytes=max_bytes, padded=padded,
            )
            uploads[item['ordinal']] = prepared.upload_id
        urls = {}
        for ordinal, upload_id in uploads.items():
            async with context.sessions() as db:
                urls[ordinal] = await ProviderUploadService.ready_url(
                    db, context.lease, upload_id, required_seconds=required_seconds, crypto=self.crypto,
                )
        return urls

    async def prepare_upload(self, context, item, *, required_seconds, max_bytes, registration_project=None, padded=None):
        """有效地址直接复用；已过期或剩余时间不足时，从固定文件版本流式上传。"""
        # 选图时的上传可能刚刚开始，短暂等待可避免整个任务进入较长的延迟重试。
        for delay in (0, 0.5, 1, 2):
            if delay:
                await asyncio.sleep(delay)
            async with context.sessions() as db:
                prepared = await ProviderUploadService.begin(
                    db,
                    context.lease,
                    int(item['assetVersionId']),
                    required_seconds=required_seconds,
                    crypto=self.crypto, ordinal=item['ordinal'],
                    registration_project=registration_project,
                    padded_upload=(padded.digest, padded.size, padded.mime) if padded else None,
                )
            if prepared.status != 'busy':
                break
        if prepared.status == 'upload':
            async with context.sessions() as db:
                job, _ = await JobLeaseService.guard(db, context.lease)
                _, _, _, version, config = await ProviderJobBindingService.require(db, context.lease, job)
                source = await AssetDao.version(db, int(item['assetVersionId']))
                file = await AssetDao.file(db, source.file_id) if source else None
                if (file is None or file.state != '1' or str(file.file_id) != str(item['fileId'])
                        or file.sha256 != item['sha256'] or file.byte_size != int(item['byteSize'])
                        or file.mime_type != item['mimeType']):
                    WorkspaceService.conflict('UPLOAD_SOURCE_INVALID', '固定文件已不可读取')
                key = file.storage_key
                transport = ProviderHttpService.from_versions(config, version, crypto=self.credentials)
            async with open_source(self.storage or StorageService(), key) as handle:
                with ExitStack() as files:
                    stream = files.enter_context(padded.path.open('rb')) if padded else handle
                    size = padded.size if padded else int(item['byteSize'])
                    digest = padded.digest if padded else item['sha256']
                    mime = padded.mime if padded else item['mimeType']
                    if not padded and mime == 'image/png':
                        copy = await upload_copy(handle, item['assetVersionId'], digest, size)
                        if copy:
                            stream = files.enter_context(copy.open('rb'))
                            size, digest = copy.stat().st_size, copy.stem
                            async with context.sessions() as db:
                                await ProviderUploadService.bind_png_copy(db, context.lease, prepared.call_id, digest, size)
                    upload = ProviderUploadStream(stream, file_name='reference-' + str(item['fileId']),
                                                  mime_type=mime, byte_size=size, sha256=digest, max_bytes=max_bytes)
                    ProviderExchangeService.bind(transport, context, prepared.call_id)
                    result = await transport.upload(upload)
            async with context.sessions() as db:
                issue = await ProviderUploadService.record(
                    db, context.lease, prepared.upload_id, result, crypto=self.crypto
                )
            if issue == 'UPLOAD_ADDRESS_UNUSABLE':
                WorkspaceService.conflict('UPLOAD_ADDRESS_UNUSABLE', '供应商返回的地址不可用，后台将检查重传次数')
            if issue:
                await context.advance('block')
                WorkspaceService.conflict(issue, '素材上传未完成，请查看任务详情')
        elif prepared.status == 'blocked':
            await context.advance('block')
            WorkspaceService.conflict('UPLOAD_STOPPED', '素材上传已停止，请查看任务详情')
        elif prepared.status not in {'ready', 'registered'}:
            if prepared.status == 'busy':
                WorkspaceService.conflict('UPLOAD_IN_PROGRESS', '正在等待已有上传完成')
            WorkspaceService.conflict('PROVIDER_UPLOAD_UNRESOLVED', '上传尚未确认可用，不能提交生成')
        return prepared
