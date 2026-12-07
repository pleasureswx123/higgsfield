"""仅验证素材接口编译，不发起外部请求。"""

import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from module_higgsfield.service.provider_http_service import ProviderHttpService


class VideoAssetTransportTests(unittest.IsolatedAsyncioTestCase):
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
