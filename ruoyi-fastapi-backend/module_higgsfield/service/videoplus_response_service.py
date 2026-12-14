"""按留存 VideoPlus 契约解析响应；不发送请求、不记录原始正文。"""

import json
import re

from pydantic import TypeAdapter, ValidationError

from module_higgsfield.entity.vo.generated_output_vo import DiscoveredOutput
from module_higgsfield.entity.vo.provider_submission_vo import ProviderSubmissionResult, SafeIdentifier
from module_higgsfield.entity.vo.video_provider_fact_vo import VideoProviderFact
from module_higgsfield.service.usage_normalization_service import UsageNormalizationService

HTTP_SUCCESS_START, HTTP_SUCCESS_END = 200, 300
VIDEO_SUCCESS_STATES = ('succeeded', 'completed')
MAX_DURATION_SECONDS = 86400
MAX_CONTENT_LENGTH = 1_000_000
MAX_TOKEN_COUNT = 9223372036854775807
IDENTIFIER = TypeAdapter(SafeIdentifier)


def unique_object(pairs: list[tuple[str, object]]) -> dict:
    """拒绝重复JSON键，不能让不同解析器对任务编号得出不同结论。"""
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('供应商JSON字段重复')
        result[key] = value
    return result


class VideoPlusResponseService:
    @staticmethod
    def privacy_rejection(http_status, body):
        """仅识别已核实的原生视频素材拒绝。有受理标识时继续核查。"""
        if (http_status != 400 or not isinstance(body, dict) or body.get('id') != ''
                or any(key in body for key in ('task', 'task_id', 'choices', 'data'))):
            return None
        base, error = body.get('base_resp'), body.get('error')
        if not isinstance(base, dict) or base.get('status_code') != 1033 or not isinstance(error, dict):
            return None
        if error.get('code') == 'InputImageSensitiveContentDetected.PrivacyInformation':
            return 'INPUT_IMAGE_PRIVACY_REJECTED'
        if error.get('code') == 'InputVideoSensitiveContentDetected.PrivacyInformation':
            return 'INPUT_VIDEO_PRIVACY_REJECTED'
        return None

    @staticmethod
    def submission(http_status: int, body: object, *, native=False, sample_flow=False, h3=False) -> ProviderSubmissionResult:
        facts = {'acceptance': 'unknown', 'transport': 'response', 'httpStatus': http_status}
        privacy = VideoPlusResponseService.privacy_rejection(http_status, body) if native else None
        if privacy:
            return ProviderSubmissionResult(**(facts | {'acceptance': 'rejected', 'businessCode': privacy}))
        # 只识别已验证的输入拒绝，带有受理标识的响应仍需核查。
        error = body.get('error') if isinstance(body, dict) else None
        if (http_status == 400 and isinstance(error, dict)
                and error.get('code') in ('400', 400)
                and isinstance(error.get('message'), str)
                and not any(key in body for key in ('id', 'choices', 'task'))):
            message = error['message']
            code = None
            if (message.startswith('litellm.BadRequestError: The request failed because the input image ')
                    and 'may contain real person' in message):
                code = 'INPUT_REAL_PERSON_REJECTED'
            elif re.match(
                r'^litellm\.BadRequestError: Error while downloading image, error: expected the aspect ratio '
                r'to be between 0\.39 and 2\.50, but received image with aspect ratio: \d+(?:\.\d+)? instead\b',
                message,
            ):
                code = 'INPUT_IMAGE_ASPECT_RATIO'
            if code:
                return ProviderSubmissionResult(**(facts | {'acceptance': 'rejected', 'businessCode': code}))
        if isinstance(body, dict):
            try:
                facts['responseId'] = IDENTIFIER.validate_python(body.get('id'))
            except ValidationError:
                pass
        if not HTTP_SUCCESS_START <= http_status < HTTP_SUCCESS_END or not isinstance(body, dict):
            return ProviderSubmissionResult(**facts)
        try:
            if native and h3:
                base = body.get('base_resp', {'status_code': 0})
                if body.get('error') or not isinstance(base, dict) or type(base.get('status_code')) is not int or base['status_code'] != 0:
                    return ProviderSubmissionResult(**facts)
                task_id = IDENTIFIER.validate_python(body.get('task_id'))
                return ProviderSubmissionResult(**(facts | {'acceptance': 'accepted', 'upstreamTaskId': task_id}))
            if native:
                # 新网关创建成功时可只返回任务编号和业务成功码，状态在查询接口返回。
                id_receipt = sample_flow and body.keys() - {'_platformGatewayHeaders'} == {'id'}
                if body.get('error') or ('status' not in body and 'base_resp' not in body and not id_receipt):
                    raise ValueError('网关未确认任务受理')
                inner = body
            else:
                choices = body['choices']
                if not isinstance(choices, list) or len(choices) != 1:
                    raise ValueError('无法唯一确定受理响应')
                content = choices[0]['message']['content']
                if not isinstance(content, str) or len(content) > MAX_CONTENT_LENGTH:
                    raise ValueError('受理正文格式无效')
                inner = json.loads(content, object_pairs_hook=unique_object)
            if not isinstance(inner, dict):
                raise ValueError('受理正文不是对象')
            if 'base_resp' in inner:
                base = inner['base_resp']
                if not isinstance(base, dict) or type(base.get('status_code')) is not int or base['status_code'] != 0:
                    raise ValueError('内层响应未证明受理成功')
            task_id = IDENTIFIER.validate_python(inner.get('id'))
            # status 可缺失；出现错误状态时不能仅凭ID宣称已受理。
            if 'status' in inner and inner['status'] not in {
                'queued',
                'running',
                'in_progress',
                *VIDEO_SUCCESS_STATES,
            }:
                raise ValueError('内层受理状态不明确')
            facts.update(acceptance='accepted', upstreamTaskId=task_id)
        except (KeyError, IndexError, TypeError, ValueError, RecursionError):
            pass
        return ProviderSubmissionResult(**facts)

    @staticmethod
    def polling(http_status: int, body: object, *, expected_task_id: str, input_image_count: int | None = None, native=False) -> VideoProviderFact:
        IDENTIFIER.validate_python(expected_task_id)
        if not HTTP_SUCCESS_START <= http_status < HTTP_SUCCESS_END or not isinstance(body, dict):
            return VideoProviderFact(upstreamState='unknown', issues=['QUERY_RESPONSE_INVALID'])
        if 'base_resp' in body:
            base = body['base_resp']
            if not isinstance(base, dict) or type(base.get('status_code')) is not int or base['status_code'] != 0:
                return VideoProviderFact(upstreamState='unknown', issues=['QUERY_RESPONSE_INVALID'])
        is_h3 = isinstance(body.get('task'), dict)
        if is_h3:
            body = body['task']
            base = body.get('base_resp', {'status_code': 0})
            if not isinstance(base, dict) or type(base.get('status_code')) is not int or base['status_code'] != 0:
                return VideoProviderFact(upstreamState='unknown', issues=['QUERY_RESPONSE_INVALID'])
        if body.get('id') != expected_task_id:
            return VideoProviderFact(upstreamState='unknown', issues=['TASK_ID_MISMATCH'])
        states = {
            'queued': 'queued',
            'running': 'running',
            'in_progress': 'running',
            **dict.fromkeys(VIDEO_SUCCESS_STATES, 'succeeded'),
            'failed': 'failed',
            'expired': 'failed',
        }
        status = body.get('status')
        state = states.get(status, 'unknown') if isinstance(status, str) else 'unknown'
        fact = VideoProviderFact(upstreamState=state)
        VideoPlusResponseService._metadata(body, fact)
        if state == 'unknown':
            fact.issues.append('UPSTREAM_STATUS_UNKNOWN')
        if state == 'failed':
            fact.failure_reason = status
        VideoPlusResponseService._usage(body, fact, native)
        if is_h3:
            usage = dict(body['usage']) if isinstance(body.get('usage'), dict) else {}
            if 'input_image_count' in usage:
                usage['image_count'] = usage['input_image_count']
            elif 'image_count' not in usage and input_image_count is not None:
                usage['image_count'] = input_image_count
            fact.usage_fact = UsageNormalizationService.h3(usage)
        if state == 'succeeded':
            if not is_h3 and ('totalTokens' if native else 'completionTokens') not in fact.usage:
                fact.issues.append('USAGE_MISSING')
            content = body.get('content')
            try:
                url = content.get('url' if is_h3 else 'video_url') if isinstance(content, dict) else None
                output = DiscoveredOutput(ordinal=0, kind='video', sourceUrl=url)
                if 'duration' in fact.actual_parameters:
                    output.actual_metadata.duration_seconds = str(fact.actual_parameters['duration'])
                fact.outputs.append(output)
            except ValueError:
                fact.issues.append('OUTPUT_URL_MISSING_OR_INVALID')
        return fact

    @staticmethod
    def _metadata(body: dict, fact: VideoProviderFact) -> None:
        for name, pattern in (('resolution', r'(?:[1-9][0-9]{1,4}p|2K|4[kK])'), ('ratio', r'[1-9][0-9]{0,3}:[1-9][0-9]{0,3}')):
            value = body.get(name)
            if isinstance(value, str) and re.fullmatch(pattern, value):
                fact.actual_parameters[name] = value
        if type(body.get('duration')) is int and 0 < body['duration'] <= MAX_DURATION_SECONDS:
            fact.actual_parameters['duration'] = body['duration']
        if type(body.get('generate_audio')) is bool:
            fact.actual_parameters['generate_audio'] = body['generate_audio']

    @staticmethod
    def _usage(body: dict, fact: VideoProviderFact, native: bool) -> None:
        usage = body.get('usage')
        fact.usage_fact = UsageNormalizationService.video(usage, native=native)
        if isinstance(usage, dict):
            for source, target in (('completion_tokens', 'completionTokens'), ('total_tokens', 'totalTokens')):
                value = usage.get(source)
                if type(value) is int and 0 <= value <= MAX_TOKEN_COUNT:
                    fact.usage[target] = str(value)
                elif source in usage:
                    fact.issues.append('USAGE_VALUE_INVALID')
