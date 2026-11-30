"""视频参考图预览与供应商上传共用的无裁剪补边。"""

from hashlib import file_digest, sha256
from io import BytesIO

from PIL import Image, ImageOps


def needs_padding(alias, role, width, height):
    if alias != 'mm-eva-sd-2.5' or role not in {'reference_image', 'first_frame', 'last_frame'}:
        return False
    return bool(width and height and (2 * height > 5 * width or 2 * width > 5 * height))


def render_padding(storage, key, expected_sha, *, max_bytes=20_000_000):
    """只读原件，居中保留完整构图；优先无损 PNG，必要时使用 JPEG。"""
    with storage.open_key(key) as source:
        if file_digest(source, 'sha256').hexdigest() != expected_sha:
            raise ValueError('参考图内容与固定版本不一致')
        source.seek(0)
        with Image.open(source) as original:
            if original.width * original.height > storage.policy.max_pixels or getattr(original, 'n_frames', 1) != 1:
                raise ValueError('参考图像素或帧数超出处理范围')
            picture = ImageOps.exif_transpose(original).convert('RGBA')
    picture.thumbnail((6000, 6000), Image.Resampling.LANCZOS)
    w, h = picture.size
    size = (max(w, 300, (2 * h + 4) // 5), max(h, 300, (2 * w + 4) // 5))
    canvas = Image.new('RGB', size, 'black')
    canvas.paste(picture, ((size[0] - w) // 2, (size[1] - h) // 2), picture)
    for fmt, mime, options in [('PNG', 'image/png', {}), ('JPEG', 'image/jpeg', {'quality': 90})]:
        stream = BytesIO()
        canvas.save(stream, format=fmt, **options)
        if stream.tell() <= max_bytes:
            data = stream.getvalue()
            return data, mime, sha256(data).hexdigest()
    raise ValueError('补边后文件超过供应商上传大小限制')
