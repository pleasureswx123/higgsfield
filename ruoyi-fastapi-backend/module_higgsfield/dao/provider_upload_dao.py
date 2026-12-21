"""按素材版本、账号和原凭据隔离上传复用；事务锁覆盖准备阶段。"""

import hashlib
from datetime import datetime

from sqlalchemy import BigInteger, func, select, text, or_
from sqlalchemy.ext.asyncio import AsyncSession

from module_higgsfield.entity.do.provider_upload_do import HfProviderUpload
from module_higgsfield.entity.do.provider_call_do import HfProviderCall


class ProviderUploadDao:
    @staticmethod
    async def registration(db, asset_version_id, account_id, credential_version_id, project, *, rendition=None):
        """注册身份不随上传地址过期；只取最新记录，不回退复活旧身份。"""
        return await db.scalar(select(HfProviderUpload).join(
            HfProviderCall, HfProviderCall.call_id == HfProviderUpload.provider_call_id,
        ).where(
            HfProviderUpload.asset_version_id == asset_version_id,
            HfProviderUpload.account_id == account_id,
            HfProviderUpload.credential_version_id == credential_version_id,
            HfProviderUpload.state.in_(('1', '4')),
            HfProviderCall.request_metadata['rendition'].astext == rendition,
            HfProviderCall.response_metadata['assetRegistrations'].has_key(project),
        ).order_by(HfProviderCall.response_metadata['assetRegistrations'][project]['callId'].astext.cast(BigInteger).desc()).limit(1))

    @staticmethod
    async def get(db, identity):
        return await db.get(HfProviderUpload, identity)

    @staticmethod
    async def failed_attempts(db, job_id, asset_version_id, rendition):
        """只统计本任务同一文件版本和提交副本的失败上传。"""
        return (await db.execute(select(HfProviderUpload.provider_upload_id, HfProviderCall.response_metadata)
            .join(HfProviderCall, HfProviderCall.call_id == HfProviderUpload.provider_call_id)
            .where(HfProviderUpload.asset_version_id == asset_version_id, HfProviderCall.job_id == job_id,
                   HfProviderUpload.state == '2', HfProviderCall.request_metadata['rendition'].astext == rendition)
            .order_by(HfProviderUpload.provider_upload_id.desc()).limit(2))).all()

    @staticmethod
    async def unresolved(
        db: AsyncSession, asset_version_id: int, account_id: int, credential_version_id: int, *, rendition=None, unknown_job_id=None
    ) -> HfProviderUpload | None:
        pending = await db.scalar(
            select(HfProviderUpload).join(HfProviderCall, HfProviderUpload.provider_call_id == HfProviderCall.call_id)
            .where(
                HfProviderCall.request_metadata['rendition'].astext == rendition,
                HfProviderUpload.asset_version_id == asset_version_id,
                HfProviderUpload.account_id == account_id,
                HfProviderUpload.credential_version_id == credential_version_id,
                HfProviderUpload.state.in_(('0', '3')),
                or_(HfProviderUpload.state == '0', HfProviderCall.job_id == unknown_job_id) if unknown_job_id is not None else True,
            )
            .order_by(HfProviderUpload.provider_upload_id)
            .limit(1)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if pending and pending.state == '0':
            call = await db.get(HfProviderCall, pending.provider_call_id)
            deadline = call.request_metadata.get('preparationDeadline')
            if call.preparation_project_id and deadline:
                now = await db.scalar(select(func.clock_timestamp()))
                if now >= datetime.fromisoformat(deadline):
                    pending.state = call.state = '3'
                    pending.update_time = call.finished_time = call.update_time = now
                    call.response_metadata = {'issue': 'PREPARATION_INTERRUPTED'}
                    await db.flush()
                    return None
        return pending

    @staticmethod
    async def latest_unknown(db, asset_version_id, account_id, credential_version_id, *, rendition=None):
        # 只看同一副本最近一次上传，旧的未知记录不能遮蔽后续明确结果。
        state = await db.scalar(select(HfProviderUpload.state).join(
            HfProviderCall, HfProviderCall.call_id == HfProviderUpload.provider_call_id,
        ).where(
            HfProviderUpload.asset_version_id == asset_version_id,
            HfProviderUpload.account_id == account_id,
            HfProviderUpload.credential_version_id == credential_version_id,
            HfProviderCall.request_metadata['rendition'].astext == rendition,
        ).order_by(HfProviderUpload.provider_upload_id.desc()).limit(1))
        return state == '3'

    @staticmethod
    async def lock_scope(db: AsyncSession, asset_version_id: int, account_id: int, credential_version_id: int) -> None:
        identity = f'hf:provider-upload:{asset_version_id}:{account_id}:{credential_version_id}'.encode('ascii')
        lock_id = int.from_bytes(hashlib.sha256(identity).digest()[:8], 'big', signed=True)
        await db.execute(text('SELECT pg_advisory_xact_lock(:identity)'), {'identity': lock_id})

    @staticmethod
    async def reusable(
        db: AsyncSession, asset_version_id: int, account_id: int, credential_version_id: int, required_until: datetime, *, rendition=None
    ) -> HfProviderUpload | None:
        return await db.scalar(
            select(HfProviderUpload).join(HfProviderCall, HfProviderUpload.provider_call_id == HfProviderCall.call_id)
            .where(
                HfProviderCall.request_metadata['rendition'].astext == rendition,
                HfProviderUpload.asset_version_id == asset_version_id,
                HfProviderUpload.account_id == account_id,
                HfProviderUpload.credential_version_id == credential_version_id,
                HfProviderUpload.state == '1',
                HfProviderUpload.expires_time > required_until,
            )
            .order_by(HfProviderUpload.expires_time.desc(), HfProviderUpload.provider_upload_id.desc())
            .limit(1)
        )

    @staticmethod
    async def locked(db: AsyncSession, identity: int) -> HfProviderUpload | None:
        return await db.scalar(
            select(HfProviderUpload)
            .where(HfProviderUpload.provider_upload_id == identity)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    @staticmethod
    async def add(db: AsyncSession, values: dict) -> HfProviderUpload:
        row = HfProviderUpload(**values)
        db.add(row)
        await db.flush()
        return row
