"""按已核实Token语义归一用量，不估算、不乘图片数量、不把缺失记为零。"""

import hashlib
import json
import math
import re
from decimal import Decimal, InvalidOperation

from module_higgsfield.entity.vo.usage_fact_vo import UsageFact

MAX_TOKEN_COUNT = 9223372036854775807
MAX_RAW_INTEGER = 10**100
NUMERIC_EVIDENCE = re.compile(r'[+-]?[0-9]{1,100}(?:\.[0-9]{1,100})?(?:[eE][+-]?[0-9]{1,6})?')


class UsageNormalizationService:
    h3_display_fields = ('input_seconds', 'output_seconds', 'prompt_tokens', 'completion_tokens', 'total_tokens')

    @classmethod
    def h3(cls, raw: object) -> UsageFact:
        values = raw if isinstance(raw, dict) else {}
        result, evidence, issues = {}, {}, []
        for source, target in [('total_seconds', 'output_seconds'), ('image_count', 'image_count')]:
            value = values.get(source)
            if source in values:
                evidence[source] = cls._safe_value(value)
            try:
                if type(value) is bool or value is None:
                    raise ValueError
                number = Decimal(str(value))
                if not number.is_finite() or number < 0 or number > Decimal('999999999999.999999'):
                    raise ValueError
                if source == 'image_count':
                    if number != number.to_integral_value() or number > 2147483647:
                        raise ValueError
                    result[target] = int(number)
                elif number.as_tuple().exponent < -6:
                    raise ValueError
                else:
                    result[target] = number
            except (ValueError, InvalidOperation):
                issues.append(source.upper() + '_MISSING_OR_INVALID')
        payload = dict(source_path='task.usage', parser_version='videoplus-h3-usage-v1', raw_usage=evidence,
                       completeness='available' if len(result) == 2 else 'partial' if result else 'unknown', **result)
        # 分项只用于核对，保持原计费去重键，避免同一总用量因补充分项而重复登记。
        payload_hash = hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()
        for field in cls.h3_display_fields:
            if field in values:
                evidence[field] = cls._safe_value(values[field])
        return UsageFact(**payload, issues=issues, payload_hash=payload_hash)

    @staticmethod
    def h3_display_counts(raw: dict) -> dict[str, str]:
        """仅供展示，不把输入输出分项写入参与计价的字段。"""
        counts = {}
        for key in ('prompt_tokens', 'completion_tokens', 'total_tokens'):
            value = raw.get(key)
            if type(value) is int and 0 <= value <= MAX_TOKEN_COUNT:
                counts[key] = str(value)
        for key in ('input_seconds', 'output_seconds', 'total_seconds'):
            value = raw.get(key)
            if type(value) not in (int, float, str) or not re.fullmatch(r'\d{1,12}(?:\.\d{1,6})?', str(value)):
                continue
            counts[key] = format(Decimal(str(value)), 'f')
        return counts

    @staticmethod
    def _safe_value(value: object) -> object:
        """只保留计数证据；任意字符串、嵌套对象可能含秘密，不进入用量表。"""
        if value is None or type(value) is bool:
            return value
        if type(value) is int and abs(value) < MAX_RAW_INTEGER:
            return value
        if type(value) is float and math.isfinite(value):
            return value
        if isinstance(value, str) and NUMERIC_EVIDENCE.fullmatch(value):
            return value
        return {'invalidType': type(value).__name__}

    @classmethod
    def _normalize(cls, raw: object, mapping: dict[str, str], *, path: str, parser: str) -> UsageFact:
        quantities, evidence, issues = {}, {}, []
        values = raw if isinstance(raw, dict) else {}
        if not isinstance(raw, dict):
            issues.append('USAGE_OBJECT_MISSING_OR_INVALID')
        for source, target in mapping.items():
            value = values.get(source)
            if source in values:
                evidence[source] = cls._safe_value(value)
            if type(value) is int and 0 <= value <= MAX_TOKEN_COUNT:
                quantities[target] = value
            elif source in values:
                issues.append(source.upper() + '_INVALID')
        details = values.get('input_tokens_details')
        if 'input_tokens' in mapping and isinstance(details, dict):
            evidence['input_tokens_details'] = {
                key: cls._safe_value(details[key]) for key in ('text_tokens', 'image_tokens') if key in details
            }
        complete = 'available' if len(quantities) == len(mapping) else 'partial' if quantities else 'unknown'
        payload = {
            'source_path': path,
            'parser_version': parser,
            'is_cumulative': 'N',
            'raw_usage': evidence,
            'completeness': complete,
            **quantities,
        }
        digest = hashlib.sha256(
            json.dumps(payload, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode()
        ).hexdigest()
        return UsageFact(**payload, payload_hash=digest, issues=issues)

    @classmethod
    def image(cls, inner_usage: object) -> UsageFact:
        fact = cls._normalize(
            inner_usage,
            {'input_tokens': 'input_tokens', 'output_tokens': 'output_tokens'},
            path='choices[0].message.content.usage',
            parser='videoplus-image-usage-v1',
        )
        if not isinstance(inner_usage, dict):
            return fact

        # 附加计数仅用于核对，沿用原计费字段生成的去重摘要和完整性状态。
        evidence = dict(fact.raw_usage)
        if 'total_tokens' in inner_usage:
            evidence['total_tokens'] = cls._safe_value(inner_usage['total_tokens'])
        inputs = inner_usage.get('input_tokens_details')
        if isinstance(inputs, dict) and 'cached_tokens' in inputs:
            evidence['input_tokens_details'] = {
                **evidence['input_tokens_details'],
                'cached_tokens': cls._safe_value(inputs['cached_tokens']),
            }
        outputs = inner_usage.get('output_tokens_details')
        if isinstance(outputs, dict):
            counts = {key: cls._safe_value(outputs[key]) for key in ('text_tokens', 'image_tokens') if key in outputs}
            if counts:
                evidence['output_tokens_details'] = counts
        return fact.model_copy(update={'raw_usage': evidence})

    @classmethod
    def video(cls, task_usage: object, *, native=False) -> UsageFact:
        # completion_tokens代表视频生成Token；total_tokens不重复映射到输入或输出。
        return cls._normalize(
            task_usage,
            {'total_tokens' if native else 'completion_tokens': 'video_tokens'},
            path='usage',
            parser='m-seedance-usage-v1' if native else 'videoplus-video-usage-v1',
        )
