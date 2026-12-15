"""仅验证素材接口编译，不发起外部请求。"""

import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from module_higgsfield.service.provider_http_service import ProviderHttpService


class VideoAssetTransportTests(unittest.IsolatedAsyncioTestCase):
    async def test_group_lookup_does_not_treat_uncertainty_as_absence(self):
        from module_higgsfield.service.asset_registration_recovery import AssetRegistrationRecovery
        from module_higgsfield.service.provider_http_service import ProviderHttpResult

        transport = object.__new__(ProviderHttpService)
        transport.connection = SimpleNamespace(base_url='https://mode-gw.videoplus.cc/gw')
        entry = AssetRegistrationRecovery.pending(1, 'Video', 2128716887477284866)
        row = dict(name=entry['name'], assetId='asset-test', assetType='Video', projectName='eva',
                   groupId=str(entry['groupId']))
        for data, expected in [
            (None, 'unknown'), ({}, 'unknown'), ([{}], 'unknown'),
            ([dict(row, projectName='nova')], 'unknown'), ([dict(row, groupId='1')], 'unknown'),
            ([dict(row, assetType='Image')], 'ambiguous'), ([row, row], 'ambiguous'),
            ([dict(row, assetId='invalid')], 'ambiguous'), ([], 'missing'), ([row], 'found'),
        ]:
            with self.subTest(data=data):
                transport._request = AsyncMock(return_value=ProviderHttpResult('response', 200, {'code': 0, 'data': data}))
                actual, identity = await AssetRegistrationRecovery.lookup(transport, entry, 'eva', 'Video')
                self.assertEqual(actual, expected)
                self.assertEqual(identity, 'asset-test' if expected == 'found' else None)
                transport._request.assert_awaited_once_with('GET', 'v1/assets/group/2128716887477284866?projectName=eva', None)
        transport._request = AsyncMock(side_effect=TimeoutError)
        self.assertEqual(await AssetRegistrationRecovery.lookup(transport, entry, 'eva', 'Video'), ('unknown', None))

    async def test_reuse_group_with_decimal_string_id(self):
        from module_higgsfield.service.provider_http_service import ProviderHttpResult
        transport = object.__new__(ProviderHttpService)
        group = {'id': '2128716756199763969', 'name': '虚拟人像-eva', 'projectName': 'eva', 'groupType': 'AIGC'}
        transport._request = AsyncMock(return_value=ProviderHttpResult('response', 200, {
            'code': 0, 'data': {'records': [group]},
        }))
        self.assertEqual(await transport.virtual_asset_group('eva'), int(group['id']))
        transport._request.assert_awaited_once()

    async def test_register_and_get_use_exact_supplier_fields(self):
        transport = object.__new__(ProviderHttpService)
        transport.connection = SimpleNamespace(base_url='https://example.com')
        transport._request = AsyncMock()
        await transport.register_asset('https://example.com/person.png', project='eva', asset_type='Image', name='人物')
        method, path, raw = transport._request.call_args.args
        self.assertEqual((method, path), ('POST', 'v1/mm/assets'))
        self.assertEqual(json.loads(raw), {'URL': 'https://example.com/person.png', 'AssetType': 'Image', 'ProjectName': 'eva', 'Name': '人物'})
        await transport.get_asset('asset-20261023155807-t6lpb')
        method, path, raw = transport._request.call_args.args
        self.assertEqual((method, path), ('POST', 'v1/mm/assets/get'))
        self.assertEqual(json.loads(raw), {'Id': 'asset-20261023155807-t6lpb'})

    async def test_invalid_registration_is_rejected_before_transport(self):
        transport = object.__new__(ProviderHttpService)
        transport.connection = SimpleNamespace(base_url='https://example.com')
        transport._request = AsyncMock()
        for project, kind in [('default', 'Image'), ('eva', 'image')]:
            with self.assertRaises(ValueError):
                await transport.register_asset('https://example.com/person.png', project=project, asset_type=kind)
        with self.assertRaises(ValueError):
            await transport.get_asset('asset-good/../bad')
        transport._request.assert_not_called()

    async def test_native_virtual_group_register_and_query(self):
        from module_higgsfield.service.gateway_image_test import BASE
        from module_higgsfield.service.provider_http_service import ProviderHttpResult
        transport = object.__new__(ProviderHttpService)
        transport.connection = SimpleNamespace(base_url=BASE)
        transport._request = AsyncMock(side_effect=[
            ProviderHttpResult('response', 200, {'code': 0, 'data': {'records': []}}),
            ProviderHttpResult('response', 200, {'code': 0, 'data': {'id': 123}}),
            ProviderHttpResult('response', 200, {'Id': 'asset-test'}),
            ProviderHttpResult('response', 200, {'Id': 'asset-test', 'Status': 'Active'}),
        ])
        identity = await transport.virtual_asset_group('nova')
        await transport.register_asset('https://example.com/a.png', project='nova', asset_type='Image', group_id=identity)
        await transport.get_asset('asset-test')
        calls = transport._request.call_args_list
        self.assertEqual([call.args[1] for call in calls], [
            'v1/asset-groups/page', 'v1/asset-groups', 'v1/register/assets', 'v1/assets/get'])
        self.assertEqual(json.loads(calls[2].args[2])['GroupId'], 123)
