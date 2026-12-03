"""图片编辑 JSON 输入约束及部署方可选的容量限制。"""

import os

MAX_UPLOAD_IMAGE_BYTES = 20_000_000
MAX_IMAGE_REFERENCES = 16
MAX_IMAGE_URL_LENGTH = 20_971_520
IMAGE_MIME_TYPES = ('image/png', 'image/jpeg', 'image/webp')


def validate_image_references(media: list[dict], *, temporary_upload: bool = False) -> None:
    if len(media) > MAX_IMAGE_REFERENCES:
        raise ValueError('图片编辑最多支持 16 张参考图')
    single_limit = os.environ.get('HF_IMAGE_REFERENCE_MAX_BYTES')
    total_limit = os.environ.get('HF_IMAGE_REFERENCES_MAX_BYTES')
    total = 0
    for item in media:
        mime = item['mimeType']
        if mime not in IMAGE_MIME_TYPES:
            raise ValueError('参考图仅支持 PNG、JPEG、WebP')
        size = int(item['byteSize'])
        if size <= 0:
            raise ValueError('参考图文件为空')
        if temporary_upload:
            if size > MAX_UPLOAD_IMAGE_BYTES:
                raise ValueError('参考图超过供应商单张上传上限 20 MB，请缩小图片')
        else:
            # 旧接口使用内联地址，其长度包含前缀和 Base64 填充。
            encoded_length = len(f'data:{mime};base64,') + 4 * ((size + 2) // 3)
            if encoded_length > MAX_IMAGE_URL_LENGTH:
                raise ValueError('参考图编码后超过图片编辑接口的单图上限，请缩小图片后重试')
        total += size
        if single_limit and size > int(single_limit):
            raise ValueError(f'参考图超出本部署设置的单图上限（{single_limit} 字节），请缩小图片')
        if total_limit and total > int(total_limit):
            raise ValueError(f'参考图超出本部署设置的合计上限（{total_limit} 字节），请减少图片或缩小图片')
