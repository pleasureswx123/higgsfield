from hashlib import sha256
from sqlalchemy import select, func, text
from module_higgsfield.entity.do.credential_do import HfCredentialVersion, HfProviderCredential
from module_higgsfield.entity.do.model_do import HfProviderConnection
from module_higgsfield.entity.do.provider_do import HfProviderConnectionVersion, HfProviderAccount


class ProviderDao:
    @staticmethod
    async def key_summaries(db, version_ids):
        """只读连接卡片需要的密钥尾号和状态，不读取密文。"""
        v, c, a = HfCredentialVersion, HfProviderCredential, HfProviderAccount
        valid = (v.valid_from <= func.now()) & (v.valid_until.is_(None) | (v.valid_until > func.now()))
        query = select(v.connection_version_id, v.credential_version_id, v.masked_suffix, v.state, valid.label('valid')).join(
            c, c.credential_id == v.credential_id
        ).join(a, a.account_id == c.account_id).where(
            v.connection_version_id.in_(version_ids), a.status == '0', c.status.in_(['0', '1']),
            v.state.in_(['0', '1']), v.revoked_time.is_(None),
        ).order_by(v.state.desc(), v.credential_version_id.desc())
        grouped = {}
        for version_id, key_id, suffix, state, is_valid in await db.execute(query):
            grouped.setdefault(version_id, []).append({
                'versionId': str(key_id),
                'maskedSuffix': suffix, 'status': ('active' if state == '1' else 'draft') if is_valid else 'invalid',
            })
        return grouped

    @staticmethod
    async def active_gateway_versions(db, base_url):
        version, connection = HfProviderConnectionVersion, HfProviderConnection
        return (await db.scalars(select(version).join(
            connection, connection.current_version_id == version.connection_version_id
        ).where(connection.status == '1', version.base_url.in_((base_url, base_url + '/'))).limit(2))).all()

    @staticmethod
    async def catalog_key(db, connection_id, version_id, *, credential_version_id=None):
        """目录是网关级只读数据，优先使用当前连接有效的启用密钥，其次用草稿密钥。"""
        v, c, a = HfCredentialVersion, HfProviderCredential, HfProviderAccount
        query = select(v).join(c, c.credential_id == v.credential_id)
        if credential_version_id is not None:
            query = query.where(v.credential_version_id == credential_version_id)
        return await db.scalar(query
            .join(a, a.account_id == c.account_id).where(
                a.connection_id == connection_id, a.status == '0', c.status.in_(['0', '1']),
                v.connection_version_id == version_id, v.state.in_(['0', '1']),
                v.valid_from <= func.now(), (v.valid_until.is_(None) | (v.valid_until > func.now())),
                v.revoked_time.is_(None),
            ).order_by(v.state.desc(), v.credential_version_id.desc()).limit(1))

    @staticmethod
    async def account_exists(db, payload):
        return await db.scalar(
            select(HfProviderAccount.account_id).where(
                HfProviderAccount.connection_id == int(payload.connection_id),
                HfProviderAccount.account_code == payload.account_code,
                HfProviderAccount.region == payload.region,
                HfProviderAccount.upstream_project == payload.upstream_project,
            )
        )

    @staticmethod
    async def accounts(db, query):
        statement = select(HfProviderAccount)
        if query.account_id:
            statement = statement.where(HfProviderAccount.account_id == int(query.account_id))
        if query.connection_id:
            statement = statement.where(HfProviderAccount.connection_id == int(query.connection_id))
        if query.region:
            statement = statement.where(HfProviderAccount.region == query.region)
        total = await db.scalar(select(func.count()).select_from(statement.subquery()))
        rows = (
            await db.scalars(
                statement.order_by(HfProviderAccount.account_id.desc())
                .offset((query.page_num - 1) * query.page_size)
                .limit(query.page_size)
            )
        ).all()
        return rows, total

    @staticmethod
    async def connection(db, connection_id, lock=False):
        query = (
            select(HfProviderConnection)
            .where(HfProviderConnection.connection_id == connection_id)
            .execution_options(populate_existing=True)
        )
        return await db.scalar(query.with_for_update() if lock else query)

    @staticmethod
    async def version(db, version_id):
        return await db.get(HfProviderConnectionVersion, version_id) if version_id else None

    @staticmethod
    async def unique_name(db, environment, name, excluding=None):
        token = int.from_bytes(sha256(f'provider:{environment}:{name}'.encode()).digest()[:8], signed=True)
        await db.execute(text('SELECT pg_advisory_xact_lock(:token)'), {'token': token})
        query = select(HfProviderConnection.connection_id).where(
            HfProviderConnection.environment == environment, HfProviderConnection.connection_name == name
        )
        if excluding is not None:
            query = query.where(HfProviderConnection.connection_id != excluding)
        return await db.scalar(query)

    @staticmethod
    async def page(db, query):
        statement = select(HfProviderConnection)
        if query.environment:
            statement = statement.where(HfProviderConnection.environment == query.environment)
        if query.status:
            statement = statement.where(
                HfProviderConnection.status == {'draft': '0', 'active': '1', 'disabled': '2'}[query.status]
            )
        total = await db.scalar(select(func.count()).select_from(statement.subquery()))
        rows = (
            await db.scalars(
                statement.order_by(HfProviderConnection.connection_id.desc())
                .offset((query.page_num - 1) * query.page_size)
                .limit(query.page_size)
            )
        ).all()
        return rows, total

    @staticmethod
    async def add(db, model, **values):
        row = model(**values)
        db.add(row)
        await db.flush()
        return row
