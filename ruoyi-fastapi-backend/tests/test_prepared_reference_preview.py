"""预览只查询已准备素材，注册身份按模型通道隔离。"""
import unittest
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from module_higgsfield.service.reference_preparation_service import (
    JobLeaseDao, ProviderCallDao, ProviderUploadDao, ReferencePreparationService,
)


class ReferencePreviewTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.db = AsyncMock()
        self.transport = AsyncMock()
        self.crypto = Mock()
        self.owner = {'account_id': 3, 'credential_version_id': 4}

    async def read(self, site):
        return await ReferencePreparationService.preview_item(
            self.db, self.owner, self.transport, self.crypto,
            {'assetVersionId': '144', 'mediaType': 'video'}, 'digest', 3600, site)

    async def test_only_usable_upload_url(self):
        now = datetime.now(timezone.utc)
        upload = SimpleNamespace(url_ciphertext=b'x', provider_upload_id=66, credential_version_id=4,
                                 expires_time=now + timedelta(hours=2))
        self.crypto.decrypt.return_value = 'https://example.org/v.mp4?signature=test'
        with patch.object(ProviderUploadDao, 'latest_unknown', return_value=False), patch.object(JobLeaseDao, 'now', return_value=now), patch.object(
                ProviderUploadDao, 'reusable', side_effect=[None, upload]) as reusable:
            self.assertEqual(await self.read(None), {'state': 'pending'})
            result = await self.read(None)
            reusable.assert_called_with(self.db, 144, 3, 4, now + timedelta(hours=1), rendition='digest')
        self.assertEqual(result['url'], self.crypto.decrypt.return_value)
        self.assertEqual(result['validUntil'], (now + timedelta(hours=1)).isoformat())
        self.assertFalse(self.transport.mock_calls)

    async def test_registered_video_never_falls_back_to_signed_url(self):
        registry = {site: {'state': 'registered', 'id': 'asset-' + site} for site in ('eva', 'nova')}
        call = SimpleNamespace(response_metadata={'assetRegistrations': registry})
        body = {'base_resp': {'status_code': 0}, 'AssetType': 'Video', 'URL': 'https://example.org/signed',
                'Status': 'Active', 'Id': 'asset-eva', 'ProjectName': 'eva'}
        self.transport.get_asset.return_value = SimpleNamespace(body=body, http_status=200)
        with patch.object(ProviderUploadDao, 'registration', return_value=SimpleNamespace(provider_call_id=1)), \
                patch.object(ProviderCallDao, 'get', return_value=call):
            self.assertEqual(await self.read('eva'), {'state': 'ready', 'url': 'asset://asset-eva'})
            self.assertEqual((await self.read('nova'))['state'], 'unknown')
            self.transport.get_asset.assert_called_with('asset-nova')
            for transport, code, reason in [('timeout', None, '超时'), ('network_error', None, '连接失败'),
                                            ('response', 502, 'HTTP 502')]:
                self.transport.get_asset.return_value = SimpleNamespace(transport=transport, http_status=code)
                result = await self.read('eva')
                self.assertEqual(result['state'], 'unknown')
                self.assertIn(reason, result['reason'])
            self.transport.get_asset.return_value = SimpleNamespace(body=body, http_status=200)
            body.update(Id='asset-nova', ProjectName='nova', Status='Processing')
            self.assertEqual(await self.read('nova'), {'state': 'processing'})
            body.update(Status='Failed', Error={'Message': {'Code': 'InputVideoSensitiveContentDetected.PolicyViolation'}})
            self.assertEqual(await self.read('nova'), {'state': 'failed', 'reason': '输入视频可能涉及版权限制。'})
            registry['nova'] = {'state': 'registering'}
            self.assertEqual(await self.read('nova'), {'state': 'registering'})
        self.crypto.decrypt.assert_not_called()
        self.transport.register_asset.assert_not_called()
        self.transport.upload.assert_not_called()

    async def test_submission_requires_all_current_versions(self):
        from exceptions.exception import ServiceWarning
        from module_higgsfield.entity.vo.generation_input_vo import VideoReferenceCheck

        payload = VideoReferenceCheck(projectId='11', modelVersionId='5', references=[
            dict(ordinal=0, referenceKey='1', assetVersionId='144', mediaRole='reference_video'),
            dict(ordinal=1, referenceKey='2', assetVersionId='194', mediaRole='reference_image'),
        ])
        submission = SimpleNamespace(**dict(payload), parameters={})
        image = dict(ordinal=1, assetVersionId='194', state='ready')
        video = dict(ordinal=0, assetVersionId='144', state='ready')
        with patch.object(ReferencePreparationService, 'prepare') as prepare:
            for rows in ([], [image], [image, dict(video, assetVersionId='145')],
                         *([image, dict(video, state=state)] for state in
                           ('failed', 'unknown', 'processing', 'registering', 'expired', 'pending'))):
                prepare.return_value = rows
                with self.assertRaises(ServiceWarning):
                    await ReferencePreparationService.check_ready(self.db, None, submission)
            prepare.return_value = [image, video]
            await ReferencePreparationService.check_ready(self.db, None, submission)
            self.assertTrue(prepare.call_args.kwargs['status_only'])

    async def test_renew_only_after_confirmed_expiry(self):
        entry = dict(state='registered', id='asset-nova')
        call = SimpleNamespace(response_metadata={'assetRegistrations': {'nova': entry}})
        upload = SimpleNamespace(provider_call_id=1)
        with (patch.object(ProviderUploadDao, 'registration', return_value=upload),
              patch.object(ProviderUploadDao, 'lock_scope'),
              patch.object(ProviderCallDao, 'get', return_value=call),
              patch.object(ProviderCallDao, 'locked', return_value=call),
              patch.object(JobLeaseDao, 'now', return_value=datetime.now(timezone.utc)),
              patch.object(ReferencePreparationService, 'preview_item') as preview):
            for state in ('failed', 'unknown', 'processing', 'ready', 'expired'):
                preview.return_value = {'state': state}
                await ReferencePreparationService.renew_expired(
                    self.db, self.owner, self.transport, self.crypto, {'assetVersionId': '144'}, None, 3600, 'nova')
                self.assertEqual(call.response_metadata['assetRegistrations']['nova']['state'],
                                 'invalid' if state == 'expired' else 'registered')

    async def test_manual_registration_recovery(self):
        from module_higgsfield.service.asset_registration_recovery import AssetRegistrationRecovery as recovery
        service = ReferencePreparationService
        now = datetime.now(timezone.utc)
        upload = SimpleNamespace(provider_call_id=1, provider_upload_id=9)
        original = SimpleNamespace(operation='register', account_id=3, credential_version_id=4,
            request_metadata={'project': 'eva', 'providerUploadId': '9'}, finished_time=now,
            http_status=502, response_metadata={})
        for outcomes, expected in [
            ([('found', 'asset-found')], 'registered'),
            ([('missing', None), ('found', 'asset-delayed')], 'registered'),
            ([('missing', None), ('missing', None)], 'invalid'),
            ([('missing', None), ('unknown', None)], 'registering'),
            ([('ambiguous', None)], 'registering'),
        ]:
            registry = {'eva': recovery.pending(2, 'Video', 123)}
            call = SimpleNamespace(call_id=1, account_id=3, credential_version_id=4,
                                   response_metadata={'assetRegistrations': registry})
            with self.subTest(outcomes=outcomes), ExitStack() as stack:
                def stub(obj, method, **kwargs):
                    return stack.enter_context(patch.object(obj, method, **kwargs))
                stub(ProviderUploadDao, 'lock_scope')
                stub(ProviderUploadDao, 'registration', return_value=upload)
                stub(ProviderCallDao, 'locked', return_value=call)
                stub(ProviderCallDao, 'get', return_value=original)
                stub(JobLeaseDao, 'now', return_value=now)
                stub(service, 'intent', return_value=SimpleNamespace(call_id=3))
                stub(service, 'bind_evidence')
                stub(recovery, 'finish_group')
                stub(recovery, 'CHECK_INTERVAL', new=0)
                lookup = stub(recovery, 'lookup', side_effect=outcomes)
                await service.recover_registration(self.db, self.owner, self.transport,
                    {'assetVersionId': '144', 'mediaType': 'video'}, None, 'eva', AsyncMock(return_value=False))
                entry = call.response_metadata['assetRegistrations']['eva']
                self.assertEqual(entry['state'], expected)
                self.assertEqual(entry.get('id'), outcomes[-1][1])
                self.assertEqual(lookup.await_count, len(outcomes))
                if expected == 'invalid':
                    self.assertTrue(entry['refreshUpload'])
                    self.assertEqual(entry['name'], registry['eva']['name'])
                if expected == 'registered':
                    lookup.reset_mock()
                    await service.recover_registration(self.db, self.owner, self.transport,
                        {'assetVersionId': '144', 'mediaType': 'video'}, None, 'eva', AsyncMock(return_value=False))
                    lookup.assert_not_awaited()
        self.transport.register_asset.assert_not_called()
        self.transport.upload.assert_not_called()

    async def test_manual_prepare_reuses_or_replaces_once(self):
        service = ReferencePreparationService
        for cached, expired, unknown, uploads, registrations in (
            (True, False, False, 0, 1), (True, True, False, 1, 1),
            (False, False, False, 1, 1), (False, False, True, 0, 0),
        ):
            old = SimpleNamespace(provider_upload_id=1, state='1', url_ciphertext=b'x')
            with self.subTest(cached=cached, expired=expired, unknown=unknown), ExitStack() as stack:
                def stub(obj, method, **kwargs):
                    return stack.enter_context(patch.object(obj, method, **kwargs))
                stub(ProviderUploadDao, 'lock_scope')
                stub(ProviderUploadDao, 'registration', return_value=None)
                stub(ProviderUploadDao, 'locked', return_value=old)
                stub(ProviderUploadDao, 'reusable', side_effect=lambda *a, **kw: old if cached and old.state == '1' else None)
                stub(ProviderUploadDao, 'unresolved', return_value=None)
                stub(ProviderUploadDao, 'latest_unknown', return_value=unknown)
                stub(JobLeaseDao, 'now', return_value=datetime.now(timezone.utc))
                probe = stack.enter_context(patch('module_higgsfield.service.reference_preparation_service.temporary_url_expired',
                                                   return_value=expired))
                upload = stub(service, 'upload_file', return_value=SimpleNamespace(provider_upload_id=2))
                register = stub(service, 'register_portrait', return_value=None)
                await service.prepare_item(self.db, self.owner, self.transport, self.crypto, None, 'file',
                    {'assetVersionId': '144'}, None, 60, 100, 'eva', renew=True)
                self.assertEqual(probe.await_count, int(cached))
                self.assertEqual(upload.await_count, uploads)
                self.assertEqual(register.await_count, registrations)

    async def test_url_probe_does_not_treat_transient_errors_as_expiry(self):
        import httpx
        from module_higgsfield.service.reference_url_probe import temporary_url_expired, OutputDownloadService
        target = ([httpx.URL('https://192.0.2.1/file')], 'cdn.example.org', 'cdn.example.org')
        with patch.object(OutputDownloadService, 'target', return_value=target), patch.object(
                httpx.AsyncHTTPTransport, 'handle_async_request') as send:
            for code in (200, 206, 302, 403, 404, 410, 503):
                send.return_value = httpx.Response(code)
                self.assertEqual(await temporary_url_expired(None, 'https://cdn.example.org/file'), code in (404, 410))
                request = send.call_args.args[0]
                self.assertEqual(request.headers['range'], 'bytes=0-0')
                self.assertNotIn('authorization', request.headers)
            send.side_effect = TimeoutError
            self.assertFalse(await temporary_url_expired(None, 'https://cdn.example.org/file'))

    async def test_late_group_lookup_cannot_replace_new_identity(self):
        from module_higgsfield.service.asset_registration_recovery import AssetRegistrationRecovery as recovery
        now = datetime.now(timezone.utc)
        service = ReferencePreparationService
        upload = SimpleNamespace(provider_call_id=1, provider_upload_id=9)
        entry = recovery.pending(2, 'Video', 123)
        call = SimpleNamespace(call_id=1, account_id=3, credential_version_id=4,
                               response_metadata={'assetRegistrations': {'eva': entry}})
        original = SimpleNamespace(operation='register', account_id=3, credential_version_id=4,
            request_metadata={'project': 'eva', 'providerUploadId': '9'}, finished_time=now,
            http_status=502, response_metadata={})

        async def late(*args):
            call.response_metadata['assetRegistrations']['eva'] = dict(entry, state='registered', id='asset-new')
            return 'found', 'asset-old'

        with (patch.object(ProviderUploadDao, 'lock_scope'),
              patch.object(ProviderUploadDao, 'registration', return_value=upload),
              patch.object(ProviderCallDao, 'locked', return_value=call),
              patch.object(ProviderCallDao, 'get', return_value=original),
              patch.object(JobLeaseDao, 'now', return_value=now),
              patch.object(service, 'intent', return_value=SimpleNamespace(call_id=3)),
              patch.object(service, 'bind_evidence'), patch.object(recovery, 'finish_group'),
              patch.object(recovery, 'lookup', side_effect=late) as lookup):
            await service.recover_registration(self.db, self.owner, self.transport,
                {'assetVersionId': '144', 'mediaType': 'video'}, None, 'eva', AsyncMock(return_value=False))
            lookup.assert_awaited_once()
            self.assertEqual(call.response_metadata['assetRegistrations']['eva']['id'], 'asset-new')

    async def test_registration_expiry_only_one_replacement(self):
        service = ReferencePreparationService
        old = SimpleNamespace(provider_upload_id=1, url_ciphertext=b'x')
        new = SimpleNamespace(provider_upload_id=2)
        with (patch.object(ProviderUploadDao, 'lock_scope'),
              patch.object(ProviderUploadDao, 'registration', return_value=None),
              patch.object(ProviderUploadDao, 'reusable', side_effect=[old, old, None]),
              patch.object(ProviderUploadDao, 'unresolved', return_value=None),
              patch.object(ProviderUploadDao, 'latest_unknown', return_value=False),
              patch.object(JobLeaseDao, 'now', return_value=datetime.now(timezone.utc)),
              patch('module_higgsfield.service.reference_preparation_service.temporary_url_expired', return_value=False),
              patch.object(service, 'upload_file', return_value=new) as upload,
              patch.object(service, 'register_portrait', return_value=True) as register):
            await service.prepare_item(self.db, self.owner, self.transport, self.crypto, None, 'file',
                {'assetVersionId': '144'}, None, 60, 100, 'eva', renew=True)
            upload.assert_awaited_once()
            self.assertEqual([c.args[4].provider_upload_id for c in register.await_args_list], [1, 2])
