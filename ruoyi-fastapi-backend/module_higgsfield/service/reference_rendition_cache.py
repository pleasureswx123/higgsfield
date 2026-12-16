"""按素材版本和模型输入规格复用本机兼容副本，供接口与工作器共同读取。"""

import json
import os
from dataclasses import dataclass
from hashlib import file_digest, sha256
from pathlib import Path
from tempfile import NamedTemporaryFile

from filelock import FileLock

from module_higgsfield.service.video_reference_adaptation import prepare_video
from module_higgsfield.service.video_reference_padding import prepare_image, requires_copy

CACHE_ROOT = Path('vf_admin/reference_renditions/v1')
EXTENSIONS = {'image/png': '.png', 'image/jpeg': '.jpg', 'image/webp': '.webp', 'video/mp4': '.mp4'}


@dataclass(frozen=True)
class Rendition:
    path: Path
    mime: str
    size: int
    digest: str


def _cached(storage, key, item, policy, options, build):
    identity = [
        str(getattr(storage.policy, 'root', '')), str(key), str(item['assetVersionId']), item['sha256'],
        item['mimeType'], int(item['byteSize']), item.get('width'), item.get('height'),
        storage.policy.max_pixels, policy.mime_limits,
        policy.image_dimensions.model_dump() if policy.image_dimensions else None, options,
    ]
    fingerprint = sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    folder = CACHE_ROOT / fingerprint[:2] / fingerprint
    folder.mkdir(parents=True, exist_ok=True)
    with FileLock(folder / 'prepare.lock'):
        for mime, ext in EXTENSIONS.items():
            for path in folder.glob('*' + ext):
                size = path.stat().st_size
                if 0 < size <= policy.mime_limits.get(mime, 0):
                    with path.open('rb') as handle:
                        if file_digest(handle, 'sha256').hexdigest() == path.stem:
                            return Rendition(path, mime, size, path.stem)
                path.unlink()
        result = build()
        if result is None:
            return None
        data, mime, digest = result
        path = folder / (digest + EXTENSIONS[mime])
        with NamedTemporaryFile(dir=folder, delete=False) as temp:
            temporary = Path(temp.name)
        try:
            temporary.write_bytes(data)
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
        return Rendition(path, mime, len(data), digest)


def cached_image(storage, key, item, policy, *, inspect_original=False, preserve_alpha=False):
    def build():
        return prepare_image(storage, key, item, policy, inspect_original=inspect_original, preserve_alpha=preserve_alpha)

    if not requires_copy(item, policy) and (not policy.image_dimensions or item.get('width') and item.get('height')):
        if inspect_original:
            # 完整解码可发现损坏的原件。
            result = build()
            if result:
                return _cached(storage, key, item, policy, ['image', preserve_alpha], lambda: result)
        return None
    return _cached(storage, key, item, policy, ['image', preserve_alpha], build)


def cached_video(storage, key, item, length, tail, policy):
    if 'reference_video' not in policy.roles:
        raise ValueError('当前通道没有开放视频参考')
    options = ['video-v2', str(item['seconds']), format(length.normalize(), 'f'), bool(tail)]
    return _cached(storage, key, item, policy, options, lambda: prepare_video(storage, key, item, length, tail, policy))
