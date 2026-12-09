"""为已授权的不可变视频版本读取轨道信息，仅缓存成功的探测结果。"""

from functools import lru_cache
from threading import BoundedSemaphore

from starlette.concurrency import run_in_threadpool

from exceptions.exception import ServiceWarning
from module_higgsfield.service.storage_service import StorageService
from module_higgsfield.service.video_reference_padding import read_video_stream

_probe_slots = BoundedSemaphore(4)


@lru_cache(maxsize=2048)
def _read(key):
    with _probe_slots:
        return read_video_stream(StorageService(), key)


async def reference_stream_fields(mime, key):
    if mime not in ('video/mp4', 'video/quicktime'):
        return {}
    try:
        return await run_in_threadpool(_read, key)
    except (ValueError, OSError, ServiceWarning):
        # 单个文件探测失败时仍返回候选列表，界面禁用此项并给出处理方式。
        return {}
