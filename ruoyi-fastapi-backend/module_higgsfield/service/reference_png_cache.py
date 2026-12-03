"""按固定素材版本缓存供应商上传用的无损 PNG 副本。"""
import asyncio
import hashlib
import os
import re
import struct
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import NamedTemporaryFile

import oxipng
from filelock import FileLock

from module_higgsfield.service.image_reference_policy import MAX_UPLOAD_IMAGE_BYTES


CACHE_ROOT = Path('vf_admin/reference_png_cache/v1')
_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix='reference-png')


def _metadata(data):
    """除像素压缩流外，逐块比对含颜色、透明度和方向在内的原始信息。"""
    view = memoryview(data)
    offset = 8
    while offset + 12 <= len(view):
        size, kind = struct.unpack_from('>I4s', view, offset)
        end = offset + size + 12
        if end > len(view) or kind == b'acTL':
            raise ValueError('仅优化完整的静态 PNG')
        if kind != b'IDAT':
            yield view[offset:end]
        offset = end
        if kind == b'IEND' and offset == len(view):
            return
    raise ValueError('PNG 结束位置无效')


def _optimize(data):
    if len(data) < 33 or not data.startswith(b'\x89PNG\r\n\x1a\n'):
        return None
    width, height = struct.unpack_from('>II', data, 16)
    if width * height > 16_777_216:
        return None
    metadata = list(_metadata(data))
    result = oxipng.optimize_from_memory(data, level=0, optimize_alpha=False, bit_depth_reduction=False,
                                         color_type_reduction=False, palette_reduction=False, grayscale_reduction=False)
    if len(result) < len(data) and metadata == list(_metadata(result)):
        return result
    return None


def prepare_copy(handle, version, digest, size, root=None):
    if not re.fullmatch(r'[0-9a-f]{64}', digest) or not 0 < size <= MAX_UPLOAD_IMAGE_BYTES:
        return None
    directory = (root or CACHE_ROOT) / digest[:2] / f'{int(version)}-{digest}'
    try:
        directory.mkdir(parents=True, exist_ok=True)
        with FileLock(directory / 'prepare.lock', timeout=5):
            if (directory / 'original').exists():
                return None
            for cached in directory.glob('*.png'):
                if not re.fullmatch(r'[0-9a-f]{64}', cached.stem):
                    continue
                if 0 < cached.stat().st_size < size:
                    with cached.open('rb') as stream:
                        if hashlib.file_digest(stream, 'sha256').hexdigest() == cached.stem:
                            return cached
                # 已压过的版本遇到坏副本时固定使用原图，避免重复优化。
                (directory / 'original').touch()
                cached.unlink(missing_ok=True)
                return None
            handle.seek(0)
            data = handle.read(size + 1)
            if len(data) != size or hashlib.sha256(data).hexdigest() != digest:
                raise ValueError('参考图原文件与固定版本不一致')
            try:
                result = _optimize(data)
            except (oxipng.PngError, ValueError):
                result = None
            if result is None or len(result) >= size:
                (directory / 'original').touch()
                return None
            target = directory / (hashlib.sha256(result).hexdigest() + '.png')
            with NamedTemporaryFile(dir=directory, delete=False) as temp:
                temporary = Path(temp.name)
            try:
                temporary.write_bytes(result)
                os.replace(temporary, target)
            finally:
                temporary.unlink(missing_ok=True)
            return target
    except OSError:
        # 缓存不可写时仍使用原图；上传流会重新检查长度及摘要。
        return None


async def upload_copy(handle, version, digest, size):
    future = asyncio.get_running_loop().run_in_executor(_pool, prepare_copy, handle, version, digest, size)
    try:
        return await asyncio.shield(future)
    except asyncio.CancelledError:
        # 等读文件的线程退出后再允许调用方关闭句柄。
        await future
        raise
