"""仅在强ETag和精确范围校验下下载分段，连接中断时续传当前分段。"""

import asyncio
import re
from time import perf_counter

import httpx
from module_higgsfield.service.storage_io_service import file_operation


SLOW_SAMPLE_SECONDS = 8


def range_facts(response):
    value = re.fullmatch(r'bytes (\d+)-(\d+)/(\d+)', response.headers.get('content-range', ''))
    if response.status_code != 206 or value is None:
        raise ValueError('下载范围响应无效')
    start, end, total = map(int, value.groups())
    if not 0 <= start <= end < total:
        raise ValueError('下载范围边界无效')
    return start, end, total


def strong_etag(response):
    value = response.headers.get('etag', '')
    return value if re.fullmatch(r'"[^"\r\n]+"', value) else None


async def write_at(handle, offset, data):
    """同一文件的定位写不可交错；取消时等待正在执行的写入结束。"""
    def write():
        handle.seek(offset)
        handle.write(data)

    await file_operation(write)


class NetworkTimer:
    """合并并发连接的网络等待区间，避免并发连接重复累计同一秒。"""

    def __init__(self):
        self.active = 0
        self.seconds = 0.0

    async def wait(self, operation):
        if not self.active:
            self.start = perf_counter()
        self.active += 1
        try:
            return await operation
        finally:
            self.active -= 1
            if not self.active:
                self.seconds += perf_counter() - self.start


class RangeNodes:
    """仅在本次下载的已验证地址之间调度，不跨任务保存地址或下载凭据。"""

    def __init__(self, count, preferred):
        self.count = count
        self.rates = {}
        self.pending = [(preferred + i) % count for i in range(count)]
        self.preferred = preferred

    def choose(self, avoid=None):
        if self.pending:
            return self.pending.pop(0)
        candidates = [node for node in self.rates if node != avoid]
        if candidates:
            return max(candidates, key=self.rates.get)
        if avoid is not None:
            return (avoid + 1) % self.count
        return self.preferred

    def record(self, node, speed):
        self.rates[node] = (speed + self.rates.get(node, speed)) / 2

    def faster(self, node, speed):
        return any(other != node and rate > 3 * speed for other, rate in self.rates.items())


async def download_ranges(send, handle, total, etag, concurrency, progress, metrics, *, nodes, timer):
    lock = asyncio.Lock()
    # 共享迭代器只在同一事件循环内领取，每个区间始终只有一个写入者。
    width = min(1024 * 1024, (total + concurrency - 1) // concurrency)
    starts = iter(range(0, total, width))

    async def part(start):
        end = min(total, start + width) - 1
        cursor = start
        previous = None
        for attempt in range(3):
            response = None
            node = nodes.choose(previous)
            offset = cursor
            started = perf_counter()
            try:
                response = await timer.wait(send({
                    'Range': f'bytes={cursor}-{end}', 'If-Range': etag,
                }, attempts=1, node=node, read_timeout=12 if nodes.count > 1 and attempt == 0 else 30))
                network = perf_counter() - started
                if (response.headers.get('content-encoding', 'identity').lower() != 'identity'
                        or strong_etag(response) != etag
                        or range_facts(response) != (cursor, end, total)):
                    raise ValueError('分段下载的文件标识或范围发生变化')
                length = response.headers.get('content-length')
                if length is not None and int(length) != end - cursor + 1:
                    raise ValueError('分段下载长度不匹配')
                stream = response.aiter_bytes(chunk_size=65536)
                while True:
                    started = perf_counter()
                    try:
                        chunk = await timer.wait(anext(stream))
                    except StopAsyncIteration:
                        break
                    network += perf_counter() - started
                    if cursor + len(chunk) > end + 1:
                        raise ValueError('分段下载超出请求范围')
                    async with lock:
                        started = perf_counter()
                        await write_at(handle, cursor, chunk)
                        metrics['writeSeconds'] += perf_counter() - started
                    cursor += len(chunk)
                    metrics['receivedBytes'] += len(chunk)
                    await progress(metrics['receivedBytes'], total)
                    # 首次尝试持续明显落后才换节点，末尾小段和重试不反复切换。
                    speed = (cursor - offset) / max(network, 0.000001)
                    if (attempt == 0 and network >= SLOW_SAMPLE_SECONDS and end + 1 - cursor >= 131072
                            and nodes.faster(node, speed)):
                        metrics['slowSwitches'] += 1
                        raise httpx.ReadTimeout('分段下载速度持续落后，切换已验证节点续传')
                if cursor != end + 1:
                    raise httpx.RemoteProtocolError('分段下载提前结束')
                nodes.record(node, (cursor - offset) / max(network, 0.000001))
                return
            except httpx.TransportError as error:
                # 范围字节已完整落盘时，不再发送 start>end 的无效续传请求。
                # 文件标识、范围及长度已验证，最终仍须执行整文件媒体校验。
                if cursor == end + 1:
                    return
                if attempt == 2:
                    raise
                previous = node
                nodes.record(node, 0)
                metrics['resumeCount'] += 1
                if isinstance(error, (httpx.ConnectTimeout, httpx.ConnectError)):
                    await asyncio.sleep(0.25 * (attempt + 1))
            finally:
                if response is not None:
                    await response.aclose()

    async def worker():
        for start in starts:
            await part(start)

    tasks = [asyncio.create_task(worker()) for _ in range(concurrency)]
    try:
        await asyncio.gather(*tasks)
    finally:
        # 一个分段失败时取消并等待其他分段退出，再关闭或删除当前临时文件。
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
