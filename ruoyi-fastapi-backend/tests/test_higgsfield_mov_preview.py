"""使用本地合成的 H.264 + PCM 文件回归 MOV 登记与播放，不访问供应商。"""
import hashlib
import json
import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock

from module_higgsfield.entity.vo.archive_file_vo import ArchiveFileFacts
from module_higgsfield.entity.vo.asset_formats import media_extension
from module_higgsfield.service.storage_service import StoragePolicy, StorageService
from module_higgsfield.service.stored_media_service import StoredMediaService


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), '本机需要 FFmpeg')
class MovPreviewTests(unittest.IsolatedAsyncioTestCase):
    async def test_mov_original_and_browser_stream(self):
        with TemporaryDirectory() as tmp:
            storage = StorageService(StoragePolicy(tmp, 'local-test', '', 50000000, 10000000))
            key = 'media/' + 'b' * 32
            path = Path(tmp) / key
            path.parent.mkdir()
            subprocess.run([
                'ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=size=1470x630:rate=24',
                '-f', 'lavfi', '-i', 'sine=frequency=440', '-t', '1', '-c:v', 'libx264',
                '-threads', '2', '-pix_fmt', 'yuv420p', '-c:a', 'pcm_s16le', '-f', 'mov', str(path),
            ], check=True, timeout=30)
            original = path.read_bytes()
            with storage.open_key(key) as source:
                facts = ArchiveFileFacts(storage_key=key, sha256=hashlib.sha256(original).hexdigest(),
                                         byte_size=len(original), **storage.verify_media(source))
            self.assertEqual(facts.mime_type, 'video/quicktime')
            self.assertEqual(media_extension(facts.mime_type), 'mov')

            async def read(**options):
                stream, headers, mime, status = await StoredMediaService.stream(
                    AsyncMock(), key, len(original), facts.mime_type, '视频.mov', storage=storage, **options)
                data = b''.join([chunk async for chunk in stream]) if stream else b''
                return data, mime, status

            data, mime, status = await read()
            self.assertEqual((mime, status), ('video/mp4', 200))
            preview = Path(tmp) / 'preview.mp4'
            preview.write_bytes(data)
            streams = json.loads(subprocess.check_output([
                'ffprobe', '-v', 'error', '-of', 'json', '-show_entries', 'stream=codec_name,width,height', str(preview)
            ]))['streams']
            self.assertEqual([item['codec_name'] for item in streams], ['h264', 'aac'])
            self.assertEqual((streams[0]['width'], streams[0]['height']), (1470, 630))
            self.assertEqual(await read(range_header='bytes=0-31'), (data[:32], 'video/mp4', 206))
            self.assertEqual(await read(head=True), (b'', 'video/mp4', 200))
            self.assertEqual(await read(download=True), (original, 'video/quicktime', 200))
            self.assertEqual(path.read_bytes(), original)
