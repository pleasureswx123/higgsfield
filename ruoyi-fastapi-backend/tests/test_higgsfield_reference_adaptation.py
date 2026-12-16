"""用本地媒体验证兼容副本、续接方向和总时长，无需调用供应商。"""

import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

from PIL import Image

from module_higgsfield.service import reference_rendition_cache as cache
from module_higgsfield.service.video_reference_adaptation import (
    check_selected_visuals, prepare_video, selected_video_lengths, video_lengths, video_needs_copy,
)
from module_higgsfield.service.video_reference_padding import prepare_image, upload_policy


class ReferenceAdaptationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.policy = upload_policy('mm-nova-sd-2.5', 1)
        self.storage = SimpleNamespace(open_key=lambda key: (self.folder / key).open('rb'),
                                       policy=SimpleNamespace(ffprobe='ffprobe', max_pixels=20_000_000))

    def test_two_clips_and_minimum(self):
        media = [dict(mediaRole='reference_video', ordinal=i, seconds='17') for i in range(2)]
        self.assertEqual(list(video_lengths(media, None).values()), [15, 15])
        with self.assertRaisesRegex(ValueError, '最多保留 7 段'):
            video_lengths(media * 4, 'edit')

    def test_visual_input_boundaries(self):
        item = dict(mediaType='video', mimeType='video/mp4', byteSize='500000000',
                    ordinal=0, width=4096, height=2160)
        check_selected_visuals([item])
        for changes, message in [({'width': 4097}, '总像素'), ({'width': 299}, '宽和高'),
                                 ({'height': 1000}, '宽高比'), ({'byteSize': '500000001'}, '500 MB'),
                                 ({'mediaType': 'image', 'byteSize': '30000000'}, '小于 30 MB')]:
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, message):
                check_selected_visuals([{**item, **changes}])

    def test_selection_total_at_and_above_limit(self):
        media = [dict(mediaRole='reference_video', ordinal=i, seconds='15') for i in range(2)]
        self.assertEqual(list(selected_video_lengths(media, None).values()), [15, 15])
        media[1]['seconds'] = '15.01'
        with self.assertRaisesRegex(ValueError, '超过 30 秒上限 0.01 秒'):
            selected_video_lengths(media, None)

    def test_large_image_copy_leaves_source_intact(self):
        path = self.folder / 'image.png'
        Image.effect_noise((900, 900), 80).convert('RGB').save(path)
        original = path.read_bytes()
        limit = 80_000
        policy = self.policy.model_copy(update={'mime_limits': {'image/jpeg': limit}})
        item = dict(mediaRole='reference_image', mediaType='image', width=900, height=900, mimeType='image/png',
                    byteSize=len(original), sha256=hashlib.sha256(original).hexdigest())
        data, mime, _ = prepare_image(self.storage, path.name, item, policy)
        self.assertLessEqual(len(data), limit)
        self.assertEqual(mime, 'image/jpeg')
        self.assertEqual(path.read_bytes(), original)

    def test_frame_slots_share_a_single_render_under_concurrency(self):
        path = self.folder / 'frame.png'
        Image.new('RGB', (150, 150), 'red').save(path)
        item = dict(assetVersionId='1', mediaType='image', width=150, height=150, mimeType='image/png',
                    byteSize=path.stat().st_size, sha256=hashlib.sha256(path.read_bytes()).hexdigest())

        def prepare(role):
            return cache.cached_image(self.storage, path.name, dict(item, mediaRole=role), self.policy,
                                      inspect_original=role == 'first_frame')

        with patch.object(cache, 'CACHE_ROOT', self.folder / 'cache'), patch.object(
            cache, 'prepare_image', wraps=prepare_image
        ) as render, ThreadPoolExecutor(max_workers=2) as pool:
            first, last = pool.map(prepare, ('first_frame', 'last_frame'))
            self.assertEqual(first, last)
            self.assertEqual(render.call_count, 1)
            first.path.write_bytes(b'bad')
            self.assertEqual(prepare('first_frame'), first)
            self.assertEqual(render.call_count, 2)

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), '需要本地 FFmpeg')
    def test_prores_copy_preserves_geometry_and_compatible_mp4_passes_through(self):
        path = self.folder / 'source.mov'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=blue:s=960x540:r=24:d=2',
                        '-c:v', 'prores_ks', '-threads', '2', str(path)], check=True)
        original = path.read_bytes()
        item = dict(mediaRole='reference_video', mediaType='video', seconds='2', mimeType='video/quicktime',
                    byteSize=len(original), sha256=hashlib.sha256(original).hexdigest(), width=960, height=540)
        data, mime, digest = prepare_video(self.storage, path.name, item, Decimal(2), False, self.policy)
        self.assertEqual(original, path.read_bytes())
        output = self.folder / 'copy.mp4'
        output.write_bytes(data)
        probe = subprocess.check_output(['ffprobe', '-v', 'error', '-show_streams', '-of', 'json', str(output)])
        stream = json.loads(probe)['streams'][0]
        self.assertEqual((stream['codec_name'], stream['width'], stream['height'], stream['avg_frame_rate']),
                         ('h264', 960, 540, '24/1'))
        item.update(mimeType=mime, sha256=digest, byteSize=len(data))
        self.assertIsNone(prepare_video(self.storage, output.name, item, Decimal(2), False, self.policy))
        item['byteSize'] = 200_000_001
        self.assertTrue(video_needs_copy(self.storage, output.name, item, Decimal(2), self.policy))

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), '需要本地 FFmpeg')
    def test_real_video_head_and_tail(self):
        path = self.folder / 'source.mp4'
        subprocess.run(['ffmpeg', '-loglevel', 'error', '-f', 'lavfi', '-i', 'color=red:s=320x240:r=15:d=2',
                        '-f', 'lavfi', '-i', 'color=blue:s=320x240:r=15:d=2', '-filter_complex',
                        '[0:v][1:v]concat=n=2:v=1:a=0', '-c:v', 'mpeg4', str(path)], check=True)
        original = path.read_bytes()
        item = dict(mediaRole='reference_video', mediaType='video', seconds='4', mimeType='video/mp4',
                    byteSize=len(original), sha256=hashlib.sha256(original).hexdigest(), width=320, height=240)
        item['assetVersionId'] = '7'
        for tail in (False, True):
            with patch.object(cache, 'CACHE_ROOT', self.folder / 'cache'), patch.object(
                cache, 'prepare_video', wraps=prepare_video
            ) as render:
                result = cache.cached_video(self.storage, path.name, item, Decimal(2), tail, self.policy)
                self.assertEqual(cache.cached_video(self.storage, path.name, item, Decimal(2), tail, self.policy), result)
                self.assertEqual(render.call_count, 1)
            data, mime, digest = result.path.read_bytes(), result.mime, result.digest
            self.assertEqual((mime, digest), ('video/mp4', hashlib.sha256(data).hexdigest()))
            output = self.folder / 'copy.mp4'
            output.write_bytes(data)
            probe = subprocess.check_output(['ffprobe', '-v', 'error', '-show_streams', '-of', 'json', str(output)])
            stream = json.loads(probe)['streams'][0]
            self.assertEqual((stream['codec_name'], stream['avg_frame_rate'], Decimal(stream['duration'])),
                             ('h264', '30/1', Decimal(2)))
            pixel = subprocess.check_output(['ffmpeg', '-v', 'error', '-i', str(output), '-frames:v', '1',
                                             '-vf', 'scale=1:1', '-pix_fmt', 'rgb24', '-f', 'rawvideo', '-'])
            self.assertGreater(pixel[2 if tail else 0], 200)
        self.assertEqual(path.read_bytes(), original)
