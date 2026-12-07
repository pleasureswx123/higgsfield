"""测试受理只保存待执行事实，不解密秘密或发起供应商消费。"""
from module_higgsfield.dao.credential_test_dao import CredentialTestDao
from module_higgsfield.dao.price_source_dao import PriceSourceDao
from module_higgsfield.service.credential_test_binding_service import CredentialTestBindingService
from module_higgsfield.service.admin_scope_service import AdminScopeService
from module_higgsfield.service.project_workspace_service import WorkspaceService
from module_higgsfield.service.write_service import WriteService
from module_higgsfield.entity.vo.credential_test_result_vo import CredentialTestResult
from module_higgsfield.dao.credential_dao import CredentialDao
from common.vo import PageModel
from module_higgsfield.service.credential_test_cost_service import CredentialTestCostService


class CredentialTestService:
    @classmethod
    async def listing(cls, db, user, version_id, query):
        await AdminScopeService.global_access(db, user, 'credential:read')
        if await CredentialDao.version(db, version_id) is None:
            WorkspaceService.conflict('RESOURCE_NOT_FOUND', '凭据版本不存在')
        rows, total = await CredentialTestDao.page(db, version_id, query)
        records = await CredentialTestCostService.attach(db, user, [cls.result(row) for row in rows])
        return PageModel(rows=records, total=total, pageNum=query.page_num,
            pageSize=query.page_size, hasNext=query.page_num * query.page_size < total)

    @staticmethod
    def result(row):
        # 仅按固定诊断契约投影；历史异常载荷不整体透传。
        diagnostic = {}
        if row.state != '0':
            try:
                diagnostic = CredentialTestResult.model_validate({k: v for k, v in row.result.items() if k != 'blockingTestId'}).model_dump(by_alias=True)
            except ValueError:
                diagnostic = {'issue': 'RESPONSE_INVALID'}
        return {'id': str(row.test_id), 'credentialVersionId': str(row.credential_version_id),
                'connectionVersionId': str(row.connection_version_id), 'configHash': row.config_hash,
                'modelVersionId': str(row.model_version_id) if row.model_version_id else None,
                'costCenterId': str(row.cost_center_id), 'requestedBy': str(row.requested_by),
                'state': ('pending', 'passed', 'failed')[int(row.state)],
                'providerCallId': str(row.provider_call_id) if row.provider_call_id else None,
                'finishedAt': row.finished_time.isoformat() if row.finished_time else None,
                'createTime': row.create_time.isoformat(), 'result': diagnostic}

    @classmethod
    async def get(cls, db, user, identity):
        await AdminScopeService.global_access(db, user, 'credential:read')
        row = await CredentialTestDao.get(db, identity)
        if row is None:
            WorkspaceService.conflict('RESOURCE_NOT_FOUND', '测试记录不存在')
        result = (await CredentialTestCostService.attach(db, user, [cls.result(row)]))[0]
        if row.state == '0' and row.provider_call_id:
            from module_higgsfield.dao.provider_call_dao import ProviderCallDao
            call = await ProviderCallDao.get(db, row.provider_call_id)
            metadata = (call.request_metadata or {}) if call else {}
            poll = (metadata.get('videoLatestPoll') or {}).get('response') or {}
            task = poll.get('task', poll) if isinstance(poll, dict) else None
            upstream = task.get('status') if isinstance(task, dict) else None
            if upstream in ('succeeded', 'completed'):
                result['progress'] = {'stage': 'archiving', 'message': '视频已生成，正在下载并保存；保存完成后即可启用模型。无需重新测试。'}
                if metadata.get('videoArchiveIssue') == 'DOWNLOAD_HOST_UNCONFIRMED':
                    result['progress'] = {'stage': 'archive_retry', 'message': '视频已生成，待确认下载域名。请打开测试详情查看域名。'}
                elif metadata.get('videoArchiveIssue'):
                    result['progress'] = {'stage': 'archive_retry', 'message': '视频已生成，但下载保存暂未完成，后台会单独重试归档，不会重新生成或重复收费。'}
        return result

    @staticmethod
    async def cancel_queued(db, user, identity):
        from module_higgsfield.dao.job_lease_dao import JobLeaseDao
        from module_higgsfield.service.credential_test_completion_service import CredentialTestCompletionService
        await AdminScopeService.global_access(db, user, 'credential:test')
        row = await CredentialTestDao.locked(db, identity)
        if row is None:
            WorkspaceService.conflict('RESOURCE_NOT_FOUND', '测试记录不存在')
        if row.state != '0' and row.result.get('issue') == 'QUEUE_CANCELLED':
            return {'cancelled': True}
        if row.provider_call_id or row.state != '0':
            WorkspaceService.conflict('TEST_ALREADY_STARTED', '测试状态已变化，请刷新查看')
        CredentialTestCompletionService.end_queued(row, 'QUEUE_CANCELLED', await JobLeaseDao.now(db), user.user.user_name)
        await db.commit()
        return {'cancelled': True}

    @classmethod
    async def create(cls, db, user, identity, payload, key):
        path, prefix = f'/credential-versions/{identity}/tests', '/api/admin/v1'
        data = payload.model_dump(by_alias=True)
        if payload.image_test is None:
            data.pop('imageTest', None)
        try:
            await AdminScopeService.global_access(db, user, 'credential:test')
            await WriteService.lock(db, user, path, key, api_prefix=prefix)
            replay = await WriteService.replay(db, user, path, key, data, api_prefix=prefix)
            if replay:
                await db.commit()
                return replay, True
            binding = await CredentialTestBindingService.require(db, identity, int(payload.cost_center_id),
                int(payload.model_version_id) if payload.model_version_id else None)
            config, center, config_hash = binding.config, binding.center, binding.config_hash
            pending_options = {}
            if payload.image_test:
                from module_higgsfield.service.credential_test_image_probe_service import CredentialTestImageProbeService
                options = payload.image_test.model_dump()
                try:
                    CredentialTestImageProbeService.compile(binding, options)
                except ValueError:
                    WorkspaceService.conflict('TEST_PARAMETER_INVALID', '测试参数组合无效，请重新预览并核对图片尺寸和格式')
                pending_options['imageTest'] = options
            audit = WriteService.audit(user)
            row = await CredentialTestDao.add(db, dict(credential_version_id=identity,
                connection_version_id=config.connection_version_id, config_hash=config_hash,
                model_version_id=int(payload.model_version_id) if payload.model_version_id else None,
                cost_center_id=center.cost_center_id, requested_by=user.user.user_id, state='0', result=pending_options, **audit))
            receipt = {'id': str(row.test_id), 'accepted': True, 'state': 'pending'}
            await PriceSourceDao.audit(db, dict(actor_id=user.user.user_id, actor_kind='user',
                object_type='credential_test', object_id=str(row.test_id), action='request_test',
                request_id=WriteService.digest({'path': path, 'key': key}),
                before_after={'after': cls.result(row), 'acknowledgePotentialCharge': True}, **audit))
            return await WriteService.finish(db, user, path, key, data, receipt, 'credential_test', row.test_id, api_prefix=prefix)
        except Exception:
            await db.rollback()
            raise
