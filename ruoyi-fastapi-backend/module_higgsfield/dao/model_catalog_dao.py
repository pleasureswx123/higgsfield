"""项目显式路由过滤在分页之前完成，不加载供应商秘密。"""

from sqlalchemy import select, exists, func, or_
from module_higgsfield.entity.do.model_do import (
    HfProviderConnection as Connection,
    HfModelProfile as Model,
    HfModelProfileVersion as Version,
    HfModelVariant as Variant,
)
from module_higgsfield.entity.do.routing_do import HfProjectProviderConfig as Route
from module_higgsfield.entity.do.provider_do import HfProviderAccount as Account, HfProviderConnectionVersion as Config


from module_higgsfield.entity.do.price_do import HfPriceActivation, HfPriceBook, HfPriceRuleItem, HfPriceVersion


class ModelCatalogDao:
    @staticmethod
    async def generation_platform_rates(db, version_ids):
        """批量读取已授权模型当前生效、适合在创作栏展示的平台计费档位。"""
        if not version_ids:
            return {}
        book, activation, version, item = HfPriceBook, HfPriceActivation, HfPriceVersion, HfPriceRuleItem
        statement = (
            select(Variant.variant_id, book.currency, item)
            .join(book, book.model_variant_id == Variant.variant_id)
            .join(activation, activation.price_book_id == book.price_book_id)
            .join(version, version.price_version_id == activation.price_version_id)
            .join(item, item.price_version_id == version.price_version_id)
            .where(Variant.model_version_id.in_(version_ids), book.purpose == 'platform',
                   book.account_id.is_(None), version.status == '1', activation.effective_from <= func.now(),
                   or_(activation.effective_until.is_(None), activation.effective_until > func.now()))
        )
        grouped = {}
        for variant_id, currency, rule in await db.execute(statement):
            grouped.setdefault(variant_id, []).append((currency, rule))
        rates = {}
        for variant_id, rules in grouped.items():
            token_items = {'text_input', 'image_input', 'output'}
            if len(rules) == 3 and {rule.item_code for _, rule in rules} == token_items:
                if (len({rule.price_version_id for _, rule in rules}) == 1 and
                        all(rule.unit == 'token' and rule.formula_template == 'linear' and
                            rule.quantity_from == 0 and rule.quantity_to is None for _, rule in rules)):
                    rates[variant_id] = {'imageTokenPrice': {
                        'currency': rules[0][0],
                        'perToken': {rule.item_code: str(rule.unit_price / rule.unit_quantity) for _, rule in rules},
                    }}
                continue
            if {rule.item_code for _, rule in rules} == {'input_images', 'output_seconds'}:
                # 按总视频秒数和实际图片数量分别套用平台已发布的计费阶梯。
                if len({rule.price_version_id for _, rule in rules}) == 1:
                    rates[variant_id] = {'mediaPrice': {
                        'currency': rules[0][0],
                        'items': [dict(code=rule.item_code, unit=rule.unit, unitPrice=str(rule.unit_price),
                                       unitQuantity=str(rule.unit_quantity), start=str(rule.quantity_from),
                                       end=None if rule.quantity_to is None else str(rule.quantity_to))
                                  for _, rule in rules],
                    }}
                continue
            if len(rules) != 1:
                continue
            currency, rule = rules[0]
            if (rule.item_code == 'video_tokens' and rule.unit == 'token' and rule.formula_template == 'linear'
                    and rule.quantity_from == 0 and rule.quantity_to is None):
                rates[variant_id] = {'platformRate': dict(currency=currency, unitPrice=str(rule.unit_price),
                                                          unitQuantity=str(rule.unit_quantity))}
        return rates

    @staticmethod
    async def sample_connections(db, identities, base_url):
        if not identities:
            return set()
        return set(await db.scalars(select(Connection.connection_id).join(
            Config, Config.connection_version_id == Connection.current_version_id
        ).where(Connection.connection_id.in_(identities), func.rtrim(Config.base_url, '/') == base_url,
                Config.adapter_version == 'videoplus-v1')))

    @staticmethod
    def authorized(project_id):
        platform = exists(select(Route.config_id).where(Route.project_id.is_(None), Route.model_id == Model.model_id))
        platform_active = exists(select(Route.config_id).where(Route.project_id.is_(None), Route.model_id == Model.model_id, Route.status == '0'))
        return (~platform | platform_active) & exists(
            select(Route.config_id)
            .join(Account, Account.account_id == Route.account_id)
            .where(
                or_(Route.project_id == project_id, Route.project_id.is_(None)),
                Route.model_id == Model.model_id,
                Route.status == '0',
                Account.connection_id == Model.connection_id,
                Account.region == Version.region,
            )
        )

    @classmethod
    async def page(cls, db, query):
        statement = (
            select(Model, Version)
            .join(Version, Version.model_id == Model.model_id)
            .where(Version.status == '2', Model.kind == query.kind, cls.authorized(int(query.project_id)))
        )
        if query.version_id:
            statement = statement.where(Version.model_version_id == int(query.version_id))
        if query.q.strip():
            value = query.q.strip().replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
            statement = statement.where(
                or_(Model.display_name.ilike(f'%{value}%', escape='\\'), Model.code.ilike(f'%{value}%', escape='\\'))
            )
        total = await db.scalar(select(func.count()).select_from(statement.subquery()))
        rows = (
            await db.execute(
                statement.order_by(Model.model_id, Version.version_no.desc())
                .offset((query.page_num - 1) * query.page_size)
                .limit(query.page_size)
            )
        ).all()
        ids = [version.model_version_id for _, version in rows]
        variants = (
            (
                await db.scalars(select(Variant).where(Variant.model_version_id.in_(ids)).order_by(Variant.variant_id))
            ).all()
            if ids
            else []
        )
        return rows, variants, total

    @classmethod
    async def version(cls, db, project_id, version_id):
        return (
            await db.execute(
                select(Model, Version)
                .join(Version, Version.model_id == Model.model_id)
                .where(Version.model_version_id == version_id, Version.status == '2', cls.authorized(project_id))
                .with_for_update(of=Version)
            )
        ).first()
