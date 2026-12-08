"""VideoPlus 新网关单图测试契约，预览、发送和证据使用同一请求路径。"""

import asyncio
import base64
from dataclasses import replace

import httpx

BASE = 'https://mode-gw.videoplus.cc/gw'
IMAGE_PATH = 'v1/content/models/image/generations'


VIDEO_PATH = 'v1/contents/generations/tasks'
H3_PATH = 'v2/video_generation'
H3_QUERY = 'v2/query/video_generation/'
VIDEO_QUERY = 'v1/contents/generations/get/tasks/'


def native_gateway(config):
    return getattr(config, 'base_url', '').rstrip('/') == BASE


def poll_path(config, identity, model=None):
    if native_gateway(config) and model == 'mm-h3':
        return H3_QUERY + identity
    prefix = VIDEO_QUERY if native_gateway(config) else 'v1/video/tasks/'
    return prefix + identity


EDIT_PATH = 'v1/content/models/image/edits'


def native_upload(base_url, path):
    return path == 'v1/assets/upload' and base_url.rstrip('/') == BASE


def needs_biz_id(base_url, path):
    if base_url.rstrip('/') == BASE and (path in {VIDEO_PATH, H3_PATH, 'v1/asset-groups', 'v1/asset-groups/page', 'v1/register/assets', 'v1/assets/get'} or path.startswith((VIDEO_QUERY, H3_QUERY))):
        return False
    return path not in {'v1/models', IMAGE_PATH, EDIT_PATH} and not native_upload(base_url, path)


def image_path(payload):
    return EDIT_PATH if payload.get('images') else IMAGE_PATH


def probe_path(config, payload=None):
    if not native_gateway(config):
        return 'v1/chat/completions'
    if payload and 'content' in payload:
        return H3_PATH if payload.get('model') == 'mm-h3' else VIDEO_PATH
    return image_path(payload or {})


async def retain_image(response, storage, maximum):
    """临时地址仅走现有受控下载器，留存已下载图片供离线检查。"""
    body = await resolve_image_body(response.http_status, response.body, storage, maximum)
    return replace(response, body=body)


async def resolve_image_body(status, body, storage, maximum, *, ordinal=None):
    """从原始响应取得图片；单个输出恢复时只访问该序号的临时地址。"""
    if not isinstance(body, dict):
        return body
    body = dict(body)
    body.pop('_platformDownloadedImage', None)
    items = body.get('data')
    if status != 200 or not isinstance(items, list) or not 1 <= len(items) <= 10:
        return body
    from module_higgsfield.service.archive_worker_runtime import video_download_policy
    from module_higgsfield.service.output_download_service import OutputDownloadService
    retained = []
    remaining = maximum
    for index, item in enumerate(items):
        entry = dict(item) if isinstance(item, dict) else {}
        encoded = entry.get('b64_json')
        if isinstance(encoded, str):
            remaining -= max(0, len(encoded) * 3 // 4 - encoded.count('=', -2))
        elif isinstance(entry.get('url'), str) and remaining > 0 and (ordinal is None or ordinal == index):
            try:
                policy = replace(video_download_policy(), max_bytes=remaining)
                file = await OutputDownloadService(storage, policy).download(entry['url'], kind='image')
                entry['b64_json'] = await asyncio.to_thread(_encode_file, storage, file['storage_key'], remaining)
                remaining -= file['byte_size']
            except (ValueError, OSError, httpx.RequestError):
                pass  # 留存原响应；单张下载失败仍可核算整批用量。
        retained.append(entry)
    body['data'] = retained
    return body


def _encode_file(storage, key, maximum):
    try:
        with storage.open_key(key) as handle:
            return base64.b64encode(handle.read(maximum)).decode('ascii')
    finally:
        storage.remove_unbound_key(key)
