"""制作端仅在单次任务详情中展示已授权的平台费用。"""

from decimal import Decimal

from module_higgsfield.dao.billing_dao import BillingDao
from module_higgsfield.dao.budget_reservation_dao import BudgetReservationDao
from module_higgsfield.service.usage_normalization_service import UsageNormalizationService
from module_higgsfield.service.videoplus_response_service import VIDEO_SUCCESS_STATES


class TaskBillingReadService:
    @staticmethod
    async def h3_counts(db, job, usage):
        """旧记录只从同一笔成功响应补齐展示值，不修订账本。"""
        counts = UsageNormalizationService.h3_display_counts(usage.raw_usage or {})
        if all(key in counts for key in UsageNormalizationService.h3_display_fields) or not job.upstream_task_id:
            return counts
        exchanges = await BillingDao.video_poll_exchanges(db, job.job_id, usage.call_id)
        if not isinstance(exchanges, dict):
            return counts
        for row in exchanges.values():
            if not isinstance(row, dict) or row.get('httpStatus') != 200:
                continue
            response = row.get('response')
            task = response.get('task') if isinstance(response, dict) else None
            if (not isinstance(task, dict) or task.get('id') != job.upstream_task_id
                    or task.get('status') not in VIDEO_SUCCESS_STATES or not isinstance(task.get('usage'), dict)):
                continue
            extra = UsageNormalizationService.h3_display_counts(task['usage'])
            if usage.output_seconds is not None and (
                'total_seconds' not in extra or Decimal(extra['total_seconds']) != usage.output_seconds
            ):
                continue
            return {**extra, **counts}
        return counts

    @staticmethod
    async def read(db, job, allowed):
        """列表不展示财务数据。"""
        return {'billingVisibility': 'hidden'}

    @staticmethod
    async def detail(db, job, user, role):
        # 调用方已校验项目及任务读取权限。本人查看单次平台费用无需项目用量权限。
        own_task = job.actor_id == user.user.user_id
        can_view_others = role == 'owner' and bool({'project:usage:read', '*:*:*'}.intersection(user.permissions))
        if not own_task and not can_view_others:
            return {'billingVisibility': 'hidden'}
        snapshot = job.input_snapshot or {}
        platform = (snapshot.get('prices') or {}).get('platform') or {}
        rules = {str(item['id']): item for item in platform.get('items') or [] if isinstance(item, dict) and 'id' in item}
        parameters = snapshot.get('parameters') or {}
        media = (snapshot.get('compiled') or {}).get('media', snapshot.get('references'))
        facts = await BudgetReservationDao.billing_facts(db, job.job_id, 'platform')
        subjects, lines, currencies = [], [], set()
        total, adjustment = Decimal(0), Decimal(0)
        complete = bool(facts)
        token_total = 0
        known_tokens = bool(facts)
        for subject_id, event in facts:
            usage = None
            if event and event.usage_record_id is not None:
                usage = await BillingDao.adopted_usage(db, event.usage_record_id)
                if usage is None or usage.subject_id != subject_id:
                    return {'billingVisibility': 'unavailable'}
            else:
                evidence = await BillingDao.evidence(db, subject_id)
                if len(evidence) == 1:
                    usage = evidence[0]
            fields = {'inputTokens': 'input_tokens', 'outputTokens': 'output_tokens',
                      'videoTokens': 'video_tokens', 'outputSeconds': 'output_seconds',
                      'referenceSeconds': 'reference_seconds'}
            quantities = {name: format(value, 'f') if isinstance(value, Decimal) else str(value) if value is not None else None
                          for name, column in fields.items() for value in [getattr(usage, column, None)]}
            tokens = quantities['videoTokens']
            if usage and usage.parser_version == 'videoplus-h3-usage-v1':
                counts = await TaskBillingReadService.h3_counts(db, job, usage)
                quantities.update(
                    inputTokens=counts.get('prompt_tokens'), outputTokens=counts.get('completion_tokens'),
                    inputSeconds=counts.get('input_seconds'), generatedSeconds=counts.get('output_seconds'),
                )
                tokens = counts.get('total_tokens')
            subjects.append({'subjectId': str(subject_id), 'imageCount': getattr(usage, 'image_count', None), **quantities})
            if tokens is not None:
                token_total += int(tokens)
            elif quantities['inputTokens'] is not None and quantities['outputTokens'] is not None:
                token_total += int(quantities['inputTokens']) + int(quantities['outputTokens'])
            else:
                known_tokens = False
            if event is None:
                complete = False
                continue
            currencies.add(event.currency)
            if event.amount is None or event.state == '0':
                complete = False
            else:
                total += event.amount
                adjustment += await BillingDao.adjustment_total(db, event.event_id)
            for row in await BillingDao.lines(db, event.event_id):
                line = {
                    'id': str(row.line_item_id), 'itemCode': row.calculation_snapshot.get('itemCode'),
                    'quantity': format(row.quantity, 'f'), 'unitQuantity': format(row.unit_quantity, 'f'),
                    'unitPrice': format(row.unit_price, 'f'), 'amount': format(row.amount, 'f'),
                }
                # 仅补充本次平台账单匹配的历史区间，不回查当前价格或透出采购配置。
                rule = rules.get(str(row.rule_item_id))
                if (rule and rule.get('itemCode') == line['itemCode']
                        and str(event.price_version_id) == str(platform.get('priceVersionId'))
                        and rule.get('formulaTemplate') in ('linear', 'tiered')
                        and 'quantityFrom' in rule and 'quantityTo' in rule):
                    line.update({key: rule[key] for key in ('formulaTemplate', 'quantityFrom', 'quantityTo')})
                lines.append(line)
        if len(currencies) > 1:
            return {'billingVisibility': 'unavailable'}
        currency = next(iter(currencies), platform.get('currency', ''))
        return {'billingVisibility': 'visible', 'billing': {
            'platform': {'amount': format(total + adjustment, 'f') if complete else None, 'currency': currency,
                         'state': ('pending', 'calculated', 'confirmed', 'disputed')[int(job.billing_state)]},
            'resolution': parameters.get('resolution') or parameters.get('size'),
            'requestedSeconds': parameters.get('duration'),
            'hasReferenceVideo': any(item.get('mediaRole') == 'reference_video' for item in media)
                                 if isinstance(media, list) else None,
            'totalTokens': str(token_total) if known_tokens else None,
            'adjustment': format(adjustment, 'f'), 'lines': lines, 'usage': {'subjects': subjects},
        }}
