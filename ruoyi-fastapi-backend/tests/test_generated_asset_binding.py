"""验证生成媒体归入提交目录及重放保护，不调用供应商。"""
import unittest
from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace as Row
from unittest.mock import AsyncMock, patch

from module_higgsfield.service.generated_asset_binding_service import GeneratedAssetBindingService


class GeneratedAssetBindingTests(unittest.IsolatedAsyncioTestCase):
    def test_output_names_use_beijing_creation_time_and_output_number(self):
        job = Row(job_id=43, create_time=datetime(2026, 12, 8, 16, 3, 11, tzinfo=timezone.utc))
        for kind, ext in [('image', 'png'), ('video', 'mp4')]:
            for ordinal in (0, 1):
                name = GeneratedAssetBindingService.output_name(
                    job, Row(kind=kind, ordinal=ordinal), Row(mime_type=f'{kind}/{ext}')
                )
                self.assertEqual(name, f'nt_20261209_000311_000043_{ordinal + 1:02d}.{ext}')

    def test_large_job_id_is_not_truncated(self):
        job = Row(job_id=1234567, create_time=datetime(2026, 12, 9, 2, 30, 11, tzinfo=timezone.utc))
        name = GeneratedAssetBindingService.output_name(job, Row(ordinal=0), Row(mime_type='image/jpeg'))
        self.assertEqual(name, 'nt_20261209_103011_1234567_01.jpeg')

    async def bind(self, kind='video', folder=None, metadata=None):
        job = Row(job_id=7, project_id=2, actor_id=9, create_time=datetime(2026, 12, 9, 2, 30, 11, tzinfo=timezone.utc),
                  input_snapshot={'billingMode': 'actual_usage', 'folderId': '5'})
        output = Row(kind=kind, output_id=8, ordinal=0, actual_metadata=metadata or {})
        file = Row(file_id=10, mime_type=f'{kind}/' + ('mp4' if kind == 'video' else 'png'),
                   width=1280, height=720, seconds=Decimal('5') if kind == 'video' else None)
        target = folder or Row(space_id=4, del_flag='0', folder_kind='media')
        with patch('module_higgsfield.service.generated_asset_binding_service.FolderDao.space', AsyncMock(return_value=Row(space_id=4))), \
             patch('module_higgsfield.service.generated_asset_binding_service.FolderDao.get', AsyncMock(return_value=target)), \
             patch('module_higgsfield.service.generated_asset_binding_service.AssetDao.add', AsyncMock(side_effect=[Row(asset_id=11), Row(version_id=12), Row()])) as add:
            await GeneratedAssetBindingService.bind(None, job, output, file, datetime.now(timezone.utc), 'worker')
            return output, add

    async def test_video_keeps_destination_author_file_and_duration(self):
        output, add = await self.bind()
        asset, version, entry = [call.kwargs for call in add.await_args_list]
        self.assertEqual(asset['media_type'], 'video')
        self.assertEqual(asset['create_user_id'], 9)
        self.assertEqual(asset['asset_name'], 'nt_20261209_103011_000007_01.mp4')
        self.assertEqual(version['file_id'], 10)
        self.assertEqual(version['source_output_id'], 8)
        self.assertEqual(version['media_metadata']['seconds'], '5')
        self.assertEqual(entry['folder_id'], 5)
        self.assertEqual(output.actual_metadata['assetId'], '11')

    async def test_image_still_binds(self):
        _, add = await self.bind('image')
        self.assertEqual(add.await_args_list[0].kwargs['media_type'], 'image')

    async def test_replay_does_not_duplicate_asset(self):
        _, add = await self.bind(metadata={'assetId': '11'})
        add.assert_not_awaited()

    async def test_deleted_or_foreign_folder_does_not_redirect(self):
        for folder in (Row(space_id=4, del_flag='2', folder_kind='media'),
                       Row(space_id=99, del_flag='0', folder_kind='media')):
            output, add = await self.bind(folder=folder)
            add.assert_not_awaited()
            self.assertIn('destinationIssue', output.actual_metadata)
