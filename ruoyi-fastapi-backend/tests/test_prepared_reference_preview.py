"""预览只查询已准备素材，注册身份按模型通道隔离。"""
import unittest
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
        with patch.object(JobLeaseDao, 'now', return_value=now), patch.object(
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
            self.assertEqual(await self.read('nova'), {'state': 'unknown'})
            self.transport.get_asset.assert_called_with('asset-nova')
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
