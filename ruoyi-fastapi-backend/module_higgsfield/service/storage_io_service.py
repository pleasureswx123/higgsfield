"""在事件循环外打开和关闭受控存储文件。"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import BinaryIO

from module_higgsfield.service.storage_service import StorageService


async def file_operation(operation, *args):
    """取消归档时等后台文件操作退出，避免关闭仍在读写的句柄。"""
    task = asyncio.create_task(asyncio.to_thread(operation, *args))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        await task
        raise


@asynccontextmanager
async def open_source(storage: StorageService, key: str, *, write: bool = False) -> AsyncIterator[BinaryIO]:
    manager = storage.open_key(key, write=write)
    opening = asyncio.create_task(asyncio.to_thread(manager.__enter__))
    try:
        handle = await asyncio.shield(opening)
    except asyncio.CancelledError:
        await opening
        await file_operation(manager.__exit__, None, None, None)
        if write:
            # 独占创建已成功，但尚未交给调用者登记或清理。
            await file_operation(storage.remove_unbound_key, key)
        raise
    try:
        yield handle
    finally:
        await file_operation(manager.__exit__, None, None, None)
