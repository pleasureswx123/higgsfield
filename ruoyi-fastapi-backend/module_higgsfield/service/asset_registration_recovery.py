"""仅对可追踪的新网关注册核查原素材组，不重放生成请求。"""

import asyncio
import re
from datetime import datetime, timedelta
from http import HTTPStatus
from typing import NoReturn
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from module_higgsfield.dao.provider_call_dao import ProviderCallDao
from module_higgsfield.entity.do.provider_call_do import HfProviderCall
from module_higgsfield.entity.do.provider_upload_do import HfProviderUpload
from module_higgsfield.service.project_workspace_service import WorkspaceService
from module_higgsfield.service.provider_http_service import ProviderHttpService


class AssetRegistrationRecovery:
    MAX_CHECKS = 4
    CHECK_INTERVAL = 30
    MAX_IN_FLIGHT_SECONDS = 600
    RETRYABLE_HTTP = {HTTPStatus.BAD_GATEWAY, HTTPStatus.GATEWAY_TIMEOUT, HTTPStatus.REQUEST_TIMEOUT}

    @staticmethod
    def pending(call_id: int, asset_type: str, group_id: int | None, previous: dict | None = None) -> dict:
        """标记跨一次补注册保持不变，不能凭通用名称认领别人的素材。"""
        label = '人物参考视频' if asset_type == 'Video' else '人物参考图'
        entry = {'state': 'registering', 'callId': str(call_id), 'name': label}
        if group_id is not None:
            entry.update(
                groupId=group_id,
                name=previous['name'] if previous else f'{label}-{uuid4().hex[:20]}',
                retries=1 if previous else 0,
            )
        return entry

    @staticmethod
    async def finish_group(db: AsyncSession, call_id: int, now: datetime, outcome: str) -> None:
        call = await ProviderCallDao.locked(db, call_id)
        exchanges = call.request_metadata.get('exchanges', {}).values()
        latest = max(exchanges, key=lambda row: row.get('startedAt', ''), default={})
        call.state = '2' if latest.get('transport') == 'response' else '3'
        call.acceptance = 'not_applicable' if call.state == '2' else 'unknown'
        call.finished_time = call.update_time = now
        call.http_status = latest.get('httpStatus')
        call.response_metadata = {'outcome': outcome}
        await db.commit()

    @staticmethod
    def needs_refresh(upload: HfProviderUpload, call: HfProviderCall, now: datetime) -> bool:
        return (
            upload.state != '1'
            or not upload.expires_time
            or upload.expires_time <= now + timedelta(seconds=call.request_metadata.get('requiredSeconds', 1))
        )

    @staticmethod
    def failure(body: object, status: int | None) -> dict:
        """只有明确的链接过期拒绝才可废弃地址。成功但漏回 ID 时先按组核查。"""
        if not isinstance(body, dict):
            return {}
        base = body.get('base_resp') or {}
        if not isinstance(base, dict):
            return {}
        if status == HTTPStatus.OK and base.get('status_code') == 0 and not body.get('Id'):
            return {'missingId': True}
        message = str(base.get('status_msg') or body.get('message') or '').lower()
        rejected = status in {HTTPStatus.BAD_REQUEST, HTTPStatus.GONE, HTTPStatus.UNPROCESSABLE_ENTITY} or (
            status == HTTPStatus.OK and type(base.get('status_code')) is int and base['status_code'] != 0
        )
        expired = any(
            token in message
            for token in ('url expired', 'url has expired', 'url is expired', 'url已过期', '链接已过期', '地址已过期')
        )
        return {'urlExpired': True} if rejected and expired and not body.get('Id') else {}

    @staticmethod
    def wait() -> NoReturn:
        WorkspaceService.conflict('ASSET_REGISTRATION_CHECKING', '正在核查人物素材注册结果')

    @staticmethod
    def block() -> NoReturn:
        WorkspaceService.conflict('ASSET_REGISTRATION_BLOCKED', '无法确认注册结果，已停止自动重试')

    @classmethod
    async def reserve(
        cls, db: AsyncSession, call: HfProviderCall, entry: dict, project: str, now: datetime, worker: str
    ) -> dict:
        """持有上传锁时预约核查，计数先提交，避免进程中断或多任务并发无限重试。"""
        registration = await ProviderCallDao.get(db, int(entry['callId']))
        if not registration or registration.operation != 'register':
            cls.block()
        if not registration.finished_time:
            if (now - registration.started_time).total_seconds() < cls.MAX_IN_FLIGHT_SECONDS:
                cls.wait()
            cls.block()
        if (
            registration.http_status not in cls.RETRYABLE_HTTP
            and (registration.response_metadata or {}).get('transport') != 'timeout'
            and not (registration.response_metadata or {}).get('missingId')
        ):
            cls.block()
        if (
            not entry.get('groupId')
            or not entry.get('name')
            or registration.credential_version_id != call.credential_version_id
            or registration.account_id != call.account_id
            or registration.request_metadata.get('project') != project
        ):
            cls.block()
        if now.timestamp() < entry.get('nextCheck', 0):
            cls.wait()
        if entry.get('checks', 0) >= cls.MAX_CHECKS:
            cls.block()
        reserved = dict(entry, checks=entry.get('checks', 0) + 1, nextCheck=now.timestamp() + cls.CHECK_INTERVAL)
        cls.save(call, project, reserved, now, worker)
        return reserved

    @staticmethod
    def save(call: HfProviderCall, project: str, entry: dict, now: datetime, worker: str) -> None:
        registry = {**call.response_metadata.get('assetRegistrations', {}), project: entry}
        call.response_metadata = {**call.response_metadata, 'assetRegistrations': registry}
        call.update_time, call.update_by = now, worker

    @staticmethod
    async def lookup(
        transport: ProviderHttpService, entry: dict, project: str, asset_type: str
    ) -> tuple[str, str | None]:
        # 交换证据层会过滤整组素材，仅保留查询摘要。
        try:
            async with asyncio.timeout(25):
                result = await transport.group_assets(project, entry['groupId'])
        except (TimeoutError, ValueError):
            return 'unknown', None
        body = result.body
        if (
            result.transport != 'response'
            or result.http_status != HTTPStatus.OK
            or not isinstance(body, dict)
            or type(body.get('code')) is not int
            or body['code'] != 0
            or not isinstance(body.get('data'), list)
        ):
            return 'unknown', None
        matches = []
        for row in body['data']:
            if (
                not isinstance(row, dict)
                or not isinstance(row.get('name'), str)
                or not row['name']
                or not isinstance(row.get('assetId'), str)
                or not row['assetId']
                or row.get('projectName') != project
                or str(row.get('groupId')) != str(entry['groupId'])
            ):
                return 'unknown', None
            if row['name'] == entry['name']:
                if row.get('assetType') != asset_type:
                    return 'ambiguous', None
                matches.append(row['assetId'])
        if not matches:
            return 'missing', None
        if len(matches) != 1 or not re.fullmatch(r'asset-[A-Za-z0-9_-]{1,128}', matches[0]):
            return 'ambiguous', None
        # 只恢复身份，真正可用仍需通过单素材查询核对类型、ID 和 Active 状态。
        return 'found', matches[0]
