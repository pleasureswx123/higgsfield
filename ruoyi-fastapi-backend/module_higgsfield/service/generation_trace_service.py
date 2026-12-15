"""按已持久化证据展示执行过程，未观察到的节点不推测为成功。"""
from datetime import datetime
from hashlib import sha256

from module_higgsfield.dao.generation_trace_dao import GenerationTraceDao
from module_higgsfield.service.provider_exchange_service import ProviderExchangeService
from module_higgsfield.service.provider_upload_crypto_service import ProviderUploadCryptoService
from module_higgsfield.service.submission_rejection_service import SubmissionRejectionService
from exceptions.exception import ServiceWarning


def elapsed(start, end):
    """从发送完成算到可确认的网络节点，旧记录缺少时间时留空。"""
    if not start or not end:
        return None
    try:
        delta = datetime.fromisoformat(end) - datetime.fromisoformat(start)
    except (TypeError, ValueError):
        return None
    return round(delta.total_seconds() * 1000, 3) if delta.total_seconds() >= 0 else None


class GenerationTraceService:
    @staticmethod
    def request_state(call, *, diagnostic=None):
        """发送意图与实际调用证据分开；HTTP 成功也不直接等同生成成功。"""
        if call is None:
            return 'not_started'
        # PostgreSQL JSONB 不保留插入顺序，只采信最后一次完整交换。
        latest = SubmissionRejectionService.latest(call)
        if latest.get('finishedAt'):
            code = diagnostic.get('code') if diagnostic is not None else SubmissionRejectionService.from_call(call)
            if code in ('INPUT_IMAGE_PRIVACY_REJECTED', 'INPUT_VIDEO_PRIVACY_REJECTED'):
                return code.lower()
            if latest.get('transport') == 'response' and latest.get('httpStatus') == 504:
                return 'gateway_timeout'
            return 'response_received' if latest.get('transport') == 'response' else 'transport_error'
        if latest.get('requestSentAt'):
            return 'awaiting_response'
        return 'preparing_request'

    STAGES = {
        'manual_review_required': '自动核查已暂停，等待管理员核实供应商状态',
        'unknown_capacity_released': '已释放平台并发名额',
        'manual_requery': '管理员恢复原任务状态核查',
        'worker_claimed': '后台已领取任务',
        'references_preparing': '开始准备参考图与请求参数',
        'references_ready': '参考图与请求参数准备完成',
        'response_received': '已收到供应商响应',
        'results_saving': '响应解析完成，开始保存结果',
    }
    STATES = {
        'accepted': '任务已保存，等待后台领取', 'preparing': '开始校验生成配置',
        'submitting': '发送意图已保存，开始调用供应商',
        'submission_unknown': '调用结果未确认', 'running': '供应商任务处理中',
        'finished': '任务执行结束', 'blocked': '任务执行受阻',
    }

    @classmethod
    def event(cls, event):
        data = event.payload or {}
        if data.get('downloadProgress') or 'reusedOrdinal' in data:
            return None
        label = cls.STAGES.get(data.get('stage'))
        if not label and event.event_type == 'task.state':
            label = cls.STATES.get(data.get('orchestrationState'))
        if event.event_type == 'output.state':
            label = {'not_started': '生成结果已发现，等待保存',
                     'archived': '结果已保存', 'archive_failed': '结果保存失败',
                     'archiving': '正在保存结果', 'source_expired': '结果源地址已过期'}.get(data.get('archiveState'))
        if event.event_type == 'task.problem':
            label = '执行遇到问题'
        if event.event_type == 'usage.updated':
            label = '用量记录已更新'
        code = (data.get('archiveState') if event.event_type == 'output.state' else
                data.get('stage') or data.get('orchestrationState') or event.event_type)
        return {'id': str(event.sequence), 'time': event.occurred_time, 'label': label, 'code': code} if label else None

    @staticmethod
    def call(call, *, include_body=True, replay_urls=None):
        metadata = call.request_metadata or {}
        exchanges = []
        for row in sorted(metadata.get('exchanges', {}).values(), key=lambda item: item.get('startedAt') or ''):
            request = row.get('request') or {}
            response = row.get('response')
            upload_issue = (call.response_metadata or {}).get('issue') if call.operation == 'upload' else None
            message = response.get('msg') if isinstance(response, dict) else None
            body = ProviderExchangeService.redact(request.get('body')) if include_body else None
            # 浏览器解析 JSON 数字会损失大整数精度；仅在展示层转为十进制文本，cURL 保留原类型。
            if isinstance(body, dict) and type(body.get('GroupId')) is int:
                body['GroupId'] = str(body['GroupId'])
            if include_body and isinstance(response, dict) and type(response.get('GroupId')) is int:
                response = {**response, 'GroupId': str(response['GroupId'])}
            exchanges.append({
                'method': request.get('method') if include_body else None,
                'headers': ProviderExchangeService.redact(request.get('headers')) if include_body else None,
                'endpoint': request.get('url') if include_body else None,
                'uploadIssue': upload_issue,
                'uploadReason': message[:300] if include_body and upload_issue == 'UPLOAD_REJECTED' and isinstance(message, str) else None,
                'uploadEndpoint': request.get('url') if include_body and call.operation == 'upload' else None,
                'gatewaySessionId': ((row.get('diagnostic') or {}).get('responseHeaders') or {}).get('gw-session-id') if include_body else None,
                'startedAt': row.get('startedAt'), 'finishedAt': row.get('finishedAt'),
                'requestSentAt': row.get('requestSentAt'), 'responseHeadersAt': row.get('responseHeadersAt'),
                'responseBodyAt': row.get('responseBodyAt'), 'timingsMs': row.get('timingsMs', {}),
                'requestBodyBytes': row.get('requestBodyBytes'),
                'requestBodySha256': row.get('requestBodySha256'),
                'curl': ProviderExchangeService.apifox_curl(
                    request, (replay_urls or {}).get(row.get('id')), upload=metadata if call.operation == 'upload' else None
                ) if include_body else None,
                'httpStatus': row.get('httpStatus'), 'transport': row.get('transport'),
                'request': body,
                'response': ProviderExchangeService.redact(row.get('response')) if include_body else None,
                'issue': ProviderExchangeService.redact(row.get('issue')),
                'diagnostic': {key: (row.get('diagnostic') or {}).get(key)
                               for key in ('exceptionType', 'receivedBytes', 'phase', 'failedPhase',
                                           'lastStartedPhase', 'errorChain', 'traceErrorChain',
                                           'connectTimeoutSeconds', 'readTimeoutSeconds', 'operationTimeoutSeconds',
                                           'trustEnvironmentProxy', 'followRedirects', 'automaticRetries',
                                            'httpxVersion', 'httpVersion', 'responseHeaders', 'outboundLocalAddress',
                                           'newConnectionObserved', 'peerIp', 'peerPort')},
            })
        facts = getattr(call, 'response_metadata', None) or {}
        return {'id': str(call.call_id), 'operation': call.operation,
                'groupAction': metadata.get('groupAction'), 'outcome': facts.get('outcome'),
                'expiresAt': facts.get('expiresAt'), 'issue': facts.get('issue'),
                'assetStatus': facts.get('assetStatus'), 'urlExpired': facts.get('urlExpired', False),
                'file': {key: metadata.get(key) for key in ('byteSize', 'mimeType', 'sha256')}
                        if include_body and call.operation == 'upload' else None,
                'httpStatus': call.http_status, 'acceptance': call.acceptance,
                'startedAt': call.started_time, 'finishedAt': call.finished_time,
                'exchanges': exchanges}

    @staticmethod
    def transfer_summary(media, reused, calls, *, include_versions=False):
        """按固定引用顺序列出各次传输，只有请求体发送完成才确认字节数。"""
        media = [{**item, 'ordinal': item.get('ordinal', index)} for index, item in enumerate(media)]
        transfers = {item['ordinal']: [] for item in media}
        waits = []
        terminal_at = next((row['responseBodyAt'] for call in calls if call.operation == 'video_poll'
                            and (call.response_metadata or {}).get('upstreamState') in {'succeeded', 'failed'}
                            for row in (call.request_metadata or {}).get('exchanges', {}).values()
                            if row.get('responseBodyAt') and row.get('transport') == 'response'), None)
        for call in calls:
            meta = call.request_metadata or {}
            if call.operation not in {'upload', 'image', 'video_submit'}:
                continue
            ordinal = meta.get('ordinal')
            if call.operation == 'upload' and ordinal is None:
                matches = [item['ordinal'] for item in media if item.get('assetVersionId') == meta.get('assetVersionId')]
                ordinal = matches[0] if len(matches) == 1 else None
            for row in sorted(meta.get('exchanges', {}).values(), key=lambda x: x.get('startedAt') or ''):
                sent = row.get('requestSentAt')
                timings = row.get('timingsMs') or {}
                upload_ms = next((v for k, v in timings.items() if k.endswith('.send_request_body')), None)
                if call.operation == 'upload':
                    if ordinal in transfers:
                        transfers[ordinal].append({'mode': 'upload', 'bytes': int(meta['byteSize']) if sent else None,
                                                   'durationMs': upload_ms if sent else None})
                    continue
                for index, size in (row.get('inlineMediaBytes') or {}).items():
                    if int(index) in transfers:
                        transfers[int(index)].append({'mode': 'inline', 'bytes': size if sent else None,
                                                      'durationMs': upload_ms if sent else None})
                waits.append({'operation': call.operation, 'headersMs': elapsed(sent, row.get('responseHeadersAt')),
                              'bodyMs': elapsed(sent, row.get('responseBodyAt')),
                              'videoResultMs': elapsed(sent, terminal_at) if call.operation == 'video_submit' else None, 'sent': bool(sent),
                              'finished': bool(row.get('finishedAt')), 'elapsedMs': elapsed(sent, row.get('finishedAt'))})
        for ordinal in reused:
            if ordinal in transfers:
                transfers[ordinal].append({'mode': 'reuse', 'bytes': 0, 'durationMs': 0})
        return {'references': [{'ordinal': item['ordinal'], 'mediaType': item.get('mediaType'),
                                **({'assetVersionId': str(item['assetVersionId'])} if include_versions and item.get('assetVersionId') else {}),
                                'transfers': transfers[item['ordinal']]} for item in media],
                'supplierWaits': waits}

    @classmethod
    async def read(cls, db, job, *, include_body=True, include_media_urls=False):
        events = await GenerationTraceDao.events(db, job.job_id)
        calls = await GenerationTraceDao.calls(db, job.job_id)
        timeline = []
        previous = None
        for event in events:
            item = cls.event(event)
            if item is not None:
                item['sincePreviousMs'] = max(0, round((event.occurred_time - previous).total_seconds() * 1000)) if previous else None
                if include_body and event.event_type == 'output.state' and event.payload.get('outputId'):
                    item.update(outputId=str(event.payload['outputId']), archiveState=event.payload.get('archiveState'))
                previous = event.occurred_time
                timeline.append(item)
        media = (job.input_snapshot or {}).get('compiled', {}).get('media', [])
        reused = await GenerationTraceDao.reused_ordinals(db, job.job_id) if media else set()
        prepared, uploads_by_id = await GenerationTraceDao.preparation(db, job, media, calls) if media else ([], {})
        all_calls = sorted([*prepared, *calls], key=lambda item: item.call_id)
        replay_urls = {}
        for call in all_calls if include_media_urls and include_body and media else ():
            if call.operation == 'register':
                upload = uploads_by_id.get(str(call.request_metadata.get('providerUploadId')))
                if not upload or str(upload.asset_version_id) != str(call.request_metadata.get('assetVersionId')):
                    continue
                try:
                    url = ProviderUploadCryptoService().decrypt(upload.url_ciphertext, upload.provider_upload_id,
                                                               upload.credential_version_id)
                except (ServiceWarning, TypeError):
                    continue
                for row in call.request_metadata.get('exchanges', {}).values():
                    digest = (row.get('mediaUrlHashes') or {}).get('0')
                    if row.get('id') and (not digest or sha256(url.encode()).hexdigest() == digest):
                        replay_urls[row['id']] = {0: url}
                continue
            if call.operation not in ('image', 'video_submit'):
                continue
            for row in (call.request_metadata or {}).get('exchanges', {}).values():
                slots = list(ProviderExchangeService.media_slots((row.get('request') or {}).get('body')))
                if len(slots) != len(media) or not row.get('id') or not row.get('startedAt'):
                    continue
                uploads = await GenerationTraceDao.media_uploads(db, job, media, datetime.fromisoformat(row['startedAt']))
                resolved = {}
                for index, (container, key) in enumerate(slots):
                    if container[key] != '[媒体或外部地址已脱敏]':
                        continue
                    candidates = [u for u in uploads if str(u.asset_version_id) == str(media[index]['assetVersionId'])]
                    digest = (row.get('mediaUrlHashes') or {}).get(str(index))
                    if not digest and len(candidates) != 1:
                        continue
                    for upload in candidates:
                        try:
                            url = ProviderUploadCryptoService().decrypt(upload.url_ciphertext, upload.provider_upload_id,
                                                                       upload.credential_version_id)
                        except ServiceWarning:
                            continue
                        if not digest or sha256(url.encode()).hexdigest() == digest:
                            resolved[index] = url
                            break
                replay_urls[row['id']] = resolved
        projected = []
        for call in all_calls:
            record = cls.call(call, include_body=include_body, replay_urls=replay_urls)
            meta = call.request_metadata or {}
            record['preparation'] = call.job_id is None
            record['beforeSubmit'] = bool(call.started_time and call.started_time < job.create_time)
            record['ordinals'] = [item.get('ordinal', i) for i, item in enumerate(media)
                                  if item.get('assetVersionId') and str(item['assetVersionId']) == str(meta.get('assetVersionId'))]
            projected.append(record)
        summary = cls.transfer_summary(media, reused, calls, include_versions=include_body)
        for ref, source in zip(summary['references'], media, strict=True):
            ref['portrait'] = source.get('mediaRole') == 'reference_person' or source.get('virtualPortrait') is True
        return {**summary,
                'pollSummary': await GenerationTraceDao.poll_summary(db, job.job_id), 'attemptCount': job.attempt_count,
                'events': timeline,
                'calls': projected}
