"""制作端仅在单次任务详情中展示已授权的平台费用。"""

from decimal import Decimal

from module_higgsfield.dao.billing_dao import BillingDao
from module_higgsfield.dao.budget_reservation_dao import BudgetReservationDao


class TaskBillingReadService:
    @staticmethod
    async def read(db, job, allowed):
        """列表不展示财务数据。"""
        return {'billingVisibility': 'hidden'}

    @staticmethod
    async def detail(db, job, user, role):
        permissions = set(user.permissions)
        if (not permissions.intersection({'project:usage:read', '*:*:*'})
                or (role != 'owner' and job.actor_id != user.user.user_id)):
            return {'billingVisibility': 'hidden'}
        snapshot = job.input_snapshot or {}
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
            subjects.append({'subjectId': str(subject_id), 'imageCount': getattr(usage, 'image_count', None), **quantities})
            if usage and usage.video_tokens is not None:
                token_total += usage.video_tokens
            elif usage and usage.input_tokens is not None and usage.output_tokens is not None:
                token_total += usage.input_tokens + usage.output_tokens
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
                lines.append({'id': str(row.line_item_id), 'itemCode': row.calculation_snapshot.get('itemCode'),
                              'quantity': format(row.quantity, 'f'), 'unitQuantity': format(row.unit_quantity, 'f'),
                              'unitPrice': format(row.unit_price, 'f'), 'amount': format(row.amount, 'f')})
        if len(currencies) > 1:
            return {'billingVisibility': 'unavailable'}
        currency = next(iter(currencies), (snapshot.get('prices') or {}).get('platform', {}).get('currency', ''))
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
