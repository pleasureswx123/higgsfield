"""计价事实访问；调用服务先锁任务，再锁计费对象。"""

from sqlalchemy import select, func, text
from module_higgsfield.dao.budget_dao import BudgetDao

from module_higgsfield.entity.do.billing_do import HfBillingEvent, HfBillingAdjustment, HfBillingLineItem
from module_higgsfield.entity.do.price_do import HfPriceBook, HfPriceVersion, HfPriceRuleItem
from module_higgsfield.entity.do.usage_do import HfBillingSubject, HfUsageRecord
from module_higgsfield.entity.do.job_do import HfCreationJob
from module_higgsfield.entity.do.provider_call_do import HfProviderCall


class BillingDao:
    @staticmethod
    async def video_poll_exchanges(db, job_id, call_id):
        """只读取此任务采用的查询调用，避免混用重试或其他任务的响应。"""
        return await db.scalar(
            select(HfProviderCall.request_metadata['exchanges']).where(
                HfProviderCall.job_id == job_id, HfProviderCall.call_id == call_id,
                HfProviderCall.operation == 'video_poll',
            )
        )

    @staticmethod
    async def consumers(db, actor, roles, keyword):
        """按有效制作平台权限列出用户，不要求已有生成任务。"""
        scope, params = BudgetDao.scope(actor, roles)
        params['keyword'] = keyword.strip()
        return (await db.execute(text(
            'SELECT u.user_id AS actor_id,u.user_name,u.nick_name FROM sys_user u '
            "WHERE u.user_id<>1 AND u.status='0' AND u.del_flag='0' AND " + scope +
            " AND EXISTS (SELECT 1 FROM sys_user_role ur JOIN sys_role r ON r.role_id=ur.role_id "
            "WHERE ur.user_id=u.user_id AND r.status='0' AND r.del_flag='0' "
            "AND (r.role_id=1 OR EXISTS (SELECT 1 FROM sys_role_menu rm "
            "JOIN sys_menu m ON m.menu_id=rm.menu_id WHERE rm.role_id=r.role_id "
            "AND m.status='0' AND m.perms IN ('project:read','*:*:*')))) "
            "AND (:keyword='' OR strpos(lower(coalesce(u.user_name,'')),lower(:keyword))>0 "
            "OR strpos(lower(coalesce(u.nick_name,'')),lower(:keyword))>0) "
            'ORDER BY u.user_id LIMIT 50'
        ), params)).mappings().all()

    @staticmethod
    async def page(db, actor, roles, query):
        scope, params = BudgetDao.scope(actor, roles)
        consumer_id = 'j.actor_id'
        generation_type = 'j.kind'
        sql = (
            ' FROM hf_billing_event e JOIN hf_billing_subject s ON s.subject_id=e.subject_id '
            'JOIN hf_creation_job j ON j.job_id=s.job_id JOIN hf_project p ON p.project_id=j.project_id '
            'LEFT JOIN sys_user consumer ON consumer.user_id=j.actor_id '
            "JOIN sys_user u ON u.user_id=p.create_user_id WHERE p.del_flag='0' AND u.del_flag='0' AND " + scope
        )
        if query.scope == 'cost_center':
            consumer_id = 'origin.actor_id'
            generation_type = 'NULL'
            # 未计价对象以只读投影参与同一次分页，不伪造费用事件或零金额。
            sql = (''' FROM (
                SELECT event_id,subject_id,purpose,currency,amount,state,revision,create_time FROM hf_billing_event
                UNION ALL
                SELECT NULL,s0.subject_id,'procurement',
                    coalesce(c.request_metadata->'procurementPricing'->>'currency',
                             c.request_metadata->'procurementPricing'->'price'->>'currency'),NULL,'4',1,s0.create_time
                FROM hf_billing_subject s0 JOIN hf_provider_call c ON c.call_id=s0.origin_call_id
                WHERE s0.job_id IS NULL AND s0.cost_center_id IS NOT NULL
                AND NOT EXISTS (SELECT 1 FROM hf_billing_event b WHERE b.subject_id=s0.subject_id AND b.purpose='procurement')
                ) e JOIN hf_billing_subject s ON s.subject_id=e.subject_id '''
                'LEFT JOIN hf_provider_call origin ON origin.call_id=s.origin_call_id '
                'LEFT JOIN sys_user consumer ON consumer.user_id=origin.actor_id '
                'WHERE s.job_id IS NULL AND s.cost_center_id IS NOT NULL AND '
                + ('TRUE' if any(role['data_scope'] == '1' for role in roles) else 'FALSE'))
        params['purpose'] = query.purpose
        sql += ' AND e.purpose=:purpose'
        if query.cost_center_id is not None:
            sql += ' AND s.cost_center_id=:cost_center_id'
            params['cost_center_id'] = int(query.cost_center_id)
        for key, column in (
            ('currency', 'e.currency'),
            ('project_id', 'j.project_id'),
            ('job_id', 'j.job_id'),
            ('user_id', 'j.actor_id'),
        ):
            value = getattr(query, key)
            if value is not None:
                sql += f' AND {column}=:{key}'
                params[key] = int(value) if key.endswith('_id') else value
        if query.generation_type is not None:
            sql += ' AND j.kind=:generation_type'
            params['generation_type'] = query.generation_type
        if query.from_time is not None:
            sql += ' AND e.create_time>=:from_time'
            params['from_time'] = query.from_time
        if query.to_time is not None:
            sql += ' AND e.create_time<:to_time'
            params['to_time'] = query.to_time
        if query.state is not None:
            sql += ' AND e.state=:state'
            params['state'] = str(('pending', 'calculated', 'confirmed', 'disputed', 'unpriced').index(query.state))
        total = await db.scalar(text('SELECT count(*)' + sql), params)
        params.update(offset=(query.page_num - 1) * query.page_size, limit=query.page_size)
        rows = (
            (
                await db.execute(
                    text(
                        'SELECT e.*,s.job_id,s.cost_center_id,'
                        f'{generation_type} AS generation_type,'
                        f'NULLIF({consumer_id},1) AS consumer_id,'
                        f'CASE WHEN {consumer_id}=1 THEN NULL ELSE consumer.user_name END AS consumer_username,'
                        f"CASE WHEN {consumer_id}=1 THEN '系统账号' ELSE consumer.nick_name END AS consumer_name,"
                        '(SELECT coalesce(sum(a.delta_amount),0) FROM hf_billing_adjustment a WHERE a.event_id=e.event_id) AS adjustment_total'
                        + sql
                        + ' ORDER BY e.create_time DESC,e.subject_id DESC OFFSET :offset LIMIT :limit'
                    ),
                    params,
                )
            )
            .mappings()
            .all()
        )
        return rows, total

    @staticmethod
    async def unpriced_context(db, identity):
        from module_higgsfield.entity.do.provider_call_do import HfProviderCall
        return (await db.execute(
            select(HfBillingSubject, HfProviderCall.request_metadata)
            .join(HfProviderCall, HfProviderCall.call_id == HfBillingSubject.origin_call_id)
            .where(HfBillingSubject.subject_id == identity,
                   HfBillingSubject.job_id.is_(None), HfBillingSubject.cost_center_id.is_not(None))
        )).first()

    @staticmethod
    async def existing_procurement(db, identity):
        return await db.scalar(select(HfBillingEvent.event_id).where(
            HfBillingEvent.subject_id == identity, HfBillingEvent.purpose == 'procurement'))

    @staticmethod
    async def lines(db, identity):
        return (
            await db.scalars(
                select(HfBillingLineItem)
                .where(HfBillingLineItem.event_id == identity)
                .order_by(HfBillingLineItem.line_item_id)
            )
        ).all()

    @staticmethod
    async def refresh(db, row):
        await db.refresh(row)

    @staticmethod
    async def context(db, identity):
        return (
            await db.execute(
                select(HfBillingEvent, HfBillingSubject)
                .join(HfBillingSubject, HfBillingSubject.subject_id == HfBillingEvent.subject_id)
                .where(HfBillingEvent.event_id == identity)
            )
        ).first()

    @staticmethod
    async def event_by_id(db, identity):
        return await db.scalar(
            select(HfBillingEvent)
            .where(HfBillingEvent.event_id == identity)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    @staticmethod
    async def adjustment_by_key(db, identity, key):
        return await db.scalar(
            select(HfBillingAdjustment).where(
                HfBillingAdjustment.event_id == identity, HfBillingAdjustment.adjustment_key == key
            )
        )

    @staticmethod
    async def adjustments(db, identity):
        return (
            await db.scalars(
                select(HfBillingAdjustment)
                .where(HfBillingAdjustment.event_id == identity)
                .order_by(HfBillingAdjustment.adjustment_id)
            )
        ).all()

    @staticmethod
    async def adjustment_total(db, identity):
        return await db.scalar(
            select(func.coalesce(func.sum(HfBillingAdjustment.delta_amount), 0)).where(
                HfBillingAdjustment.event_id == identity
            )
        )

    @staticmethod
    async def adopted_usage(db, identity):
        return await db.get(HfUsageRecord, identity) if identity is not None else None

    @staticmethod
    async def now(db):
        return await db.scalar(select(func.clock_timestamp()))

    @staticmethod
    async def candidates(db, after, limit):
        return (
            await db.scalars(
                select(HfBillingSubject.job_id)
                .where(HfBillingSubject.job_id > after, HfBillingSubject.subject_kind == 'generation')
                .distinct()
                .order_by(HfBillingSubject.job_id)
                .limit(limit)
            )
        ).all()

    @staticmethod
    async def job(db, identity, skip_locked=True):
        return await db.scalar(
            select(HfCreationJob)
            .where(HfCreationJob.job_id == identity)
            .with_for_update(skip_locked=skip_locked)
            .execution_options(populate_existing=True)
        )

    @staticmethod
    async def subjects(db, identity):
        return (
            await db.scalars(
                select(HfBillingSubject.subject_id)
                .where(HfBillingSubject.job_id == identity, HfBillingSubject.subject_kind == 'generation')
                .order_by(HfBillingSubject.subject_id)
            )
        ).all()

    @staticmethod
    async def subject(db, identity):
        return await db.scalar(
            select(HfBillingSubject).where(HfBillingSubject.subject_id == identity).with_for_update()
        )

    @staticmethod
    async def evidence(db, identity):
        return (
            await db.scalars(
                select(HfUsageRecord).where(HfUsageRecord.subject_id == identity).order_by(HfUsageRecord.revision_no)
            )
        ).all()

    @staticmethod
    async def event(db, identity, purpose):
        return await db.scalar(
            select(HfBillingEvent)
            .where(HfBillingEvent.subject_id == identity, HfBillingEvent.purpose == purpose)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    @staticmethod
    async def price(db, identity):
        scope = (
            await db.execute(
                select(HfPriceVersion, HfPriceBook)
                .join(HfPriceBook, HfPriceBook.price_book_id == HfPriceVersion.price_book_id)
                .where(HfPriceVersion.price_version_id == identity)
            )
        ).first()
        items = (
            await db.scalars(
                select(HfPriceRuleItem)
                .where(HfPriceRuleItem.price_version_id == identity)
                .order_by(HfPriceRuleItem.item_id)
            )
        ).all()
        return scope, items

    @staticmethod
    async def add(db, model, values):
        row = model(**values)
        db.add(row)
        await db.flush()
        return row
