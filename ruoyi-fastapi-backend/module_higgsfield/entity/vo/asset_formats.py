"""素材文档格式白名单，上传校验、绑定及筛选共用。"""
DOCUMENT_MIME_TYPES = {
    'pdf': 'application/pdf',
    'txt': 'text/plain',
    'md': 'text/markdown',
    'html': 'text/html',
    'docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    'pptx': 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
}
ARCHIVE_VIDEO_TYPES = frozenset({'video/mp4', 'video/webm', 'video/quicktime'})
ARCHIVE_IMAGE_TYPES = frozenset({'image/png', 'image/jpeg', 'image/webp'})
ARCHIVE_MEDIA_TYPES = ARCHIVE_IMAGE_TYPES | ARCHIVE_VIDEO_TYPES
MEDIA_MIME_TYPES = ARCHIVE_MEDIA_TYPES | {'image/heic', 'image/heif', 'audio/mpeg', 'audio/wav'}


def asset_media_type(mime):
    if mime in DOCUMENT_MIME_TYPES.values():
        return 'document'
    if mime in MEDIA_MIME_TYPES:
        return mime.split('/')[0]
    return None


def media_extension(mime: str) -> str:
    return 'mov' if mime == 'video/quicktime' else mime.split('/')[1]
