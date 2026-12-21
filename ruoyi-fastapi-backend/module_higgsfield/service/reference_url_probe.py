"""复核临时地址，只有明确失效时才废弃上传缓存。"""

import asyncio

import httpx

from module_higgsfield.service.output_download_service import OutputDownloadService


async def temporary_url_expired(storage, url: str) -> bool:
    # 复用下载白名单、固定公网地址及 TLS 校验，不转发密钥、不跟随跳转、不记录签名地址。
    from module_higgsfield.service.archive_worker_runtime import video_download_policy

    try:
        async with asyncio.timeout(5):
            targets, host, tls = await OutputDownloadService(storage, video_download_policy()).target(url)
            request = httpx.Request('GET', targets[0], headers={'Host': host, 'Range': 'bytes=0-0'},
                                    extensions={'sni_hostname': tls})
            async with httpx.AsyncHTTPTransport(retries=0, trust_env=False) as transport:
                response = await transport.handle_async_request(request)
                try:
                    return response.status_code in (404, 410)
                finally:
                    await response.aclose()
    except (TimeoutError, OSError, ValueError, httpx.HTTPError):
        # 禁止探测、网络异常或签名策略不明时沿用到期时间，不能据此重复上传。
        return False
