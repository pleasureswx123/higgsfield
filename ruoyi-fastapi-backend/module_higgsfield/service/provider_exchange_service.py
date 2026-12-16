"""保存发送时的脱敏交换证据；查询不会重新编译或发送请求。"""
from module_higgsfield.dao.project_activity_notification_dao import ProjectActivityNotificationDao

from module_higgsfield.service.gateway_image_test import needs_biz_id

import json
import hashlib
import asyncio
import ipaddress
import logging
import re
import shlex
from datetime import datetime, timezone
from uuid import uuid4
from time import perf_counter

from module_higgsfield.dao.provider_call_dao import ProviderCallDao
from module_higgsfield.service.job_lease_service import JobLeaseService
from module_higgsfield.service.output_source_crypto_service import OutputSourceCryptoService


class AssetQueryUrlCrypto(OutputSourceCryptoService):
    """供应商查询返回的签名地址绑定单次交换，与上传地址分别保存。"""

    @staticmethod
    def context(exchange_id, ordinal):
        return f'hf:asset-query-url:v1:{exchange_id}:{ordinal}'.encode('ascii')


class ProviderExchangeService:
    @classmethod
    def redact(cls, value, secret='', depth=0, budget=None, parse_embedded=True):
        budget = budget if budget is not None else [100000]
        if budget[0] <= 0:
            return '[展示容量已达上限]'
        budget[0] -= 1
        if depth > 16:
            return '[已省略深层内容]'
        if isinstance(value, dict):
            result = {}
            for key, item in list(value.items())[:200]:
                if re.search(
                    r'authorization|cookie|secret|api.?key|password|b64|base64|signature|access.?token|refresh.?token|credential|cost|price|balance|_platformGatewayHeaders',
                    key,
                    re.I,
                ):
                    result[key] = '[已脱敏]'
                else:
                    result[key] = cls.redact(item, secret, depth + 1, budget, parse_embedded)
            if len(value) > 200:
                result['_omittedFields'] = len(value) - 200
            return result
        if isinstance(value, list):
            result = [cls.redact(item, secret, depth + 1, budget, parse_embedded) for item in value[:100]]
            return result + ([f'[另有 {len(value) - 100} 项已省略]'] if len(value) > 100 else [])
        if isinstance(value, str):
            if secret:
                value = value.replace(secret, '[密钥已脱敏]')
            # 图片接口可能将完整 JSON 放在 content 中，先解析再删除媒体正文。
            if parse_embedded and value.lstrip().startswith(('{', '[')):
                try:
                    return cls.redact(json.loads(value), secret, depth + 1, budget)
                except (ValueError, RecursionError):
                    pass
            value = re.sub(r'data:[^\s"\']+', '[内嵌媒体已省略]', value)
            value = re.sub(r'https?://[^\s"\'<>]+', '[媒体或外部地址已脱敏]', value)
            value = re.sub(r'(?i)bearer\s+\S+|sk-[\w-]+', '[凭据已脱敏]', value)
            limit = min(32000, budget[0])
            budget[0] -= min(len(value), limit)
            return value[:limit] + ('[超长内容已截断]' if len(value) > limit else '')
        return value if value is None or isinstance(value, (bool, int, float)) else '[已省略]'

    @staticmethod
    def curl(request):
        if request['headers'].get('Content-Type', '').startswith('multipart/'):
            return None
        command = 'curl --request ' + shlex.quote(request['method']) + ' ' + shlex.quote(request['url'])
        for key, value in request['headers'].items():
            command += ' --header ' + shlex.quote(f'{key}: {value}')
        if request.get('body') is not None:
            command += ' --data-raw ' + shlex.quote(json.dumps(request['body'], ensure_ascii=False))
        return command

    @classmethod
    def apifox_curl(cls, request, media_urls=None, *, upload=None):
        """按保存的交换记录生成导入命令，用 Apifox 变量标明需要补齐的值。"""
        if not request.get('method') or not request.get('url') or not isinstance(request.get('headers'), dict):
            return None
        headers = {key: cls.redact(value) for key, value in request['headers'].items()
                   if key in {'Accept', 'Accept-Encoding', 'Content-Type', 'X-Biz-Id'}}
        if any(key.lower() == 'authorization' for key in request['headers']):
            headers['Authorization'] = 'Bearer {{API_KEY}}'
        if headers.get('Content-Type', '').startswith('multipart/'):
            headers.pop('Content-Type')
            field = 'file=@/path/to/file'
            if upload and re.fullmatch(r'(image|video|audio)/[a-z0-9.+-]+', upload.get('mimeType') or ''):
                field += ';type=' + upload['mimeType']
                if str(upload.get('fileId')).isdecimal():
                    field += ';filename=reference-' + str(upload['fileId'])
            return cls.curl({**request, 'headers': headers, 'body': None}) + ' --form ' + shlex.quote(field)
        body = cls.redact(request.get('body'), parse_embedded=False)
        for index, (container, key) in enumerate(cls.media_slots(body)):
            if container[key] == '[媒体或外部地址已脱敏]' and index in (media_urls or {}):
                container[key] = media_urls[index]
        command = cls.curl({**request, 'headers': headers, 'body': body})
        for index in range(command.count('[媒体或外部地址已脱敏]')):
            command = command.replace('[媒体或外部地址已脱敏]', '{{MEDIA_URL_' + str(index + 1) + '}}', 1)
        return command

    @staticmethod
    def media_slots(body):
        """按适配器发送顺序定位媒体字段，保留素材 ID 和内嵌媒体的序号。"""
        if not isinstance(body, dict):
            return
        if 'URL' in body and 'AssetType' in body and 'ProjectName' in body:
            yield body, 'URL'
            return
        images = body.get('images')
        if isinstance(images, list):
            for index in range(len(images)):
                yield images, index
            return
        parts = body.get('content')
        messages = body.get('messages')
        if isinstance(messages, list) and messages and isinstance(messages[0], dict):
            parts = messages[0].get('content')
        for part in parts if isinstance(parts, list) else ():
            if isinstance(part, dict) and part.get('type') in ('image_url', 'video_url', 'audio_url'):
                field = part.get(part['type'])
                if isinstance(field, dict) and 'url' in field:
                    yield field, 'url'

    @staticmethod
    def bind(transport, context, call_id):
        async def save(identity, evidence):
            async with context.sessions() as db:
                job, _ = await JobLeaseService.guard(db, context.lease)
                call = await ProviderCallDao.locked(db, call_id)
                if call is None or call.job_id != context.lease.job_id:
                    raise ValueError('调用证据与任务不匹配')
                metadata = dict(call.request_metadata)
                exchanges = dict(metadata.get('exchanges', {}))
                previous = exchanges.get(identity, {})
                exchanges[identity] = {**previous, **evidence}
                metadata['exchanges'] = exchanges
                call.request_metadata = metadata
                call.update_time = datetime.now(timezone.utc)
                await ProjectActivityNotificationDao.publish(db, job, own_only=True)
                await db.commit()

        transport.evidence_writer = save

    @staticmethod
    def inline_image_sizes(payload):
        """记录内嵌参考图的 Base64 正文字节数，不保留图片内容。"""
        messages = payload.get('messages') if isinstance(payload, dict) else None
        if not isinstance(messages, list) or not messages or not isinstance(messages[0], dict):
            return {}
        parts = messages[0].get('content')
        if not isinstance(parts, list):
            return {}
        images = (part.get('image_url') for part in parts if isinstance(part, dict) and part.get('type') == 'image_url')
        sizes = {}
        for index, image in enumerate(images):
            url = image.get('url') if isinstance(image, dict) else None
            if isinstance(url, str) and url.startswith('data:image/'):
                offset = url.find(',')
                if offset >= 0:
                    sizes[str(index)] = len(url) - offset - 1
        return sizes

    @classmethod
    async def capture(cls, transport, method, path, content, content_type, action):
        writer = transport.evidence_writer
        if writer is None:
            return await action()
        identity = uuid4().hex
        secret = transport.secret.get_secret_value()
        body = None
        inline_sizes = {}
        media_hashes = {}
        if isinstance(content, bytes):
            try:
                payload = json.loads(content)
                for index, (container, key) in enumerate(cls.media_slots(payload)):
                    url = container[key]
                    if isinstance(url, str) and url.startswith('https://'):
                        media_hashes[str(index)] = hashlib.sha256(url.encode()).hexdigest()
                if path == 'v1/chat/completions':
                    inline_sizes = cls.inline_image_sizes(payload)
                body = cls.redact(payload, secret, parse_embedded=False)
                del payload
            except (ValueError, UnicodeError):
                body = '[非 JSON 请求正文已省略]'
        elif content is not None:
            body = '[流式上传文件已省略，参见请求元数据]'
        request = {
            'method': method,
            'url': transport.connection.base_url + path,
            'headers': {
                'Authorization': 'Bearer <YOUR_API_KEY>',
                'X-Biz-Id': cls.redact(transport.connection.config.biz_id, secret),
                'Content-Type': content_type,
                'Accept': 'application/json',
                'Accept-Encoding': 'identity',
            },
            'body': body,
        }
        if not needs_biz_id(transport.connection.base_url, path):
            request['headers'].pop('X-Biz-Id')
        await writer(
            identity, {'id': identity, 'request': request, 'startedAt': datetime.now(timezone.utc).isoformat(),
                       **({'inlineMediaBytes': inline_sizes} if inline_sizes else {}),
                       **({'mediaUrlHashes': media_hashes} if media_hashes else {}),
                       'requestBodyBytes': len(content) if isinstance(content, bytes) else None,
                       'requestBodySha256': hashlib.sha256(content).hexdigest() if isinstance(content, bytes) else None}
        )
        clock = perf_counter()
        timings = {}
        starts = {}
        milestones = {}
        network = {}

        async def trace(name, info):
            # 不保存底层info，里面可能带请求头或连接秘密。
            phase, _, outcome = name.rpartition('.')
            if name == 'connection.connect_tcp.complete':
                network['newConnectionObserved'] = True
                try:
                    address = info['return_value'].get_extra_info('server_addr')
                    network['peerIp'] = str(ipaddress.ip_address(address[0]))
                    network['peerPort'] = int(address[1])
                except (AttributeError, KeyError, TypeError, ValueError, IndexError, OSError):
                    # 连接后端可能不提供地址，诊断缺失不得打断请求。
                    pass
            if phase.startswith(('connection.', 'http11.', 'http2.')):
                if outcome == 'started' and not phase.endswith(('close', 'response_closed')):
                    network['lastStartedPhase'] = phase
                if outcome == 'failed' and 'failedPhase' not in network:
                    from module_higgsfield.service.provider_network_diagnostic import error_chain
                    network['failedPhase'] = phase
                    if isinstance(info.get('exception'), BaseException):
                        network['traceErrorChain'] = error_chain(info['exception'])
            if outcome == 'started':
                starts[phase] = perf_counter()
            elif outcome in {'complete', 'failed'} and phase in starts:
                timings[phase] = round((perf_counter() - starts.pop(phase)) * 1000, 3)
            milestone = None
            if name in {'http11.send_request_body.complete', 'http2.send_request_body.complete'}:
                milestone = 'requestSentAt'
            elif name in {'http11.receive_response_headers.complete', 'http2.receive_response_headers.complete'}:
                milestone = 'responseHeadersAt'
            elif name in {'http11.receive_response_body.complete', 'http2.receive_response_body.complete'}:
                milestone = 'responseBodyAt'
            if milestone:
                milestones[milestone] = datetime.now(timezone.utc).isoformat()
                # 视频状态查询的计时随结果一起保存，避免传输回调争用任务行锁。
                if method == 'GET' and path.startswith(('v1/video/tasks/', 'v1/contents/generations/get/tasks/')):
                    return
                try:
                    await writer(identity, {**milestones, 'timingsMs': dict(timings)})
                except Exception:
                    # 请求已在传输中，监测存储故障不能打断响应或诱发再次付费调用。
                    milestones['timingWriteDelayed'] = True

        transport.network_trace = trace
        try:
            result = await action()
        except asyncio.CancelledError:
            # 标明是本地协程取消，不能误写成供应商拒绝；保存失败不掩盖取消。
            try:
                async with asyncio.timeout(2):
                    await writer(identity, {'finishedAt': datetime.now(timezone.utc).isoformat(),
                        **milestones, 'timingsMs': {**timings, 'total': round((perf_counter() - clock) * 1000, 3)},
                        'issue': 'LOCAL_EXECUTION_CANCELLED',
                        'diagnostic': {**network, 'exceptionType': 'CancelledError', 'phase': 'local_cancel'}})
            except Exception:
                pass
            raise
        finally:
            transport.network_trace = None
        timings['total'] = round((perf_counter() - clock) * 1000, 3)
        evidence = {
            'finishedAt': datetime.now(timezone.utc).isoformat(),
            **milestones, 'timingsMs': timings,
            'transport': result.transport,
            'httpStatus': result.http_status,
            'issue': result.issue,
            'diagnostic': {**(result.diagnostic or {}), **network},
            'response': cls.redact(result.body if result.body is not None else result.diagnostic_body, secret),
        }
        if path in ('v1/assets/get', 'v1/mm/assets/get') and isinstance(result.body, dict):
            url = result.body.get('URL')
            if (isinstance(url, str) and url.startswith('https://') and not (secret and secret in url)
                    and isinstance(body, dict) and body.get('Id') and body['Id'] == result.body.get('Id')):
                try:
                    evidence['assetUrlCiphertext'] = AssetQueryUrlCrypto().encrypt(url, identity, 0).decode('ascii')
                except Exception as exc:
                    # 诊断链接保存失败不能改变审核结果或触发重试。
                    logging.getLogger(__name__).warning('素材查询地址加密失败：%s', type(exc).__name__)
        # 分组查询可能包含其他项目素材，只保留本次查询的业务码与条数。
        if path.startswith(('v1/assets/group/', 'v1/asset-groups/')) and isinstance(result.body, dict):
            data = result.body.get('data')
            evidence['response'] = {'code': result.body.get('code'),
                                    'count': len(data) if isinstance(data, list) else None}
        try:
            await writer(identity, evidence)
        except Exception as exc:
            # 已收到的响应继续交给业务层持久化；展示日志故障不能丢弃结果或诱发重新付费。
            logging.getLogger(__name__).warning('供应商响应展示证据保存失败：%s', type(exc).__name__)
        return result
