"""验证参考图副本的逐像素一致性、并发复用及原图回退。"""
import hashlib
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from PIL import Image, PngImagePlugin
from module_higgsfield.service import reference_png_cache as cache


class ReferencePngTests(TestCase):
    def test_busy_lock_uses_original_without_encoding_again(self):
        data = b'reference'
        digest = hashlib.sha256(data).hexdigest()
        with TemporaryDirectory() as root:
            directory = Path(root) / digest[:2] / f'1-{digest}'
            directory.mkdir(parents=True)
            with cache.FileLock(directory / 'prepare.lock'), patch.object(cache, '_optimize') as optimize:
                self.assertIsNone(cache.prepare_copy(BytesIO(data), 1, digest, len(data), Path(root)))
                optimize.assert_not_called()

    def test_single_encode_across_competing_uploads_and_negative_cache(self):
        data = BytesIO()
        metadata = PngImagePlugin.PngInfo()
        metadata.add_text('description', 'reference')
        Image.new('RGBA', (128, 128), (10, 20, 30, 0)).save(data, 'PNG', compress_level=0, pnginfo=metadata)
        original = data.getvalue()
        digest = hashlib.sha256(original).hexdigest()
        with TemporaryDirectory() as directory:
            root = Path(directory)
            def prepare(version):
                return cache.prepare_copy(BytesIO(original), version, digest, len(original), root)

            with patch.object(cache, '_optimize', wraps=cache._optimize) as optimize, ThreadPoolExecutor(4) as workers:
                paths = list(workers.map(prepare, [1] * 4))
                optimize.assert_called_once()
                self.assertEqual(len(set(paths)), 1)
                self.assertLess(paths[0].stat().st_size, len(original))
                with Image.open(paths[0]) as result, Image.open(BytesIO(original)) as source:
                    self.assertEqual(result.tobytes(), source.tobytes())
                    self.assertEqual(result.info, source.info)
            with patch.object(cache, '_optimize', return_value=original) as optimize:
                self.assertIsNone(prepare(2))
                self.assertIsNone(prepare(2))
                optimize.assert_called_once()
