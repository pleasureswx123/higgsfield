"""复制供应商密钥的权限与版本绑定。"""
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from exceptions.exception import PermissionException
from module_higgsfield.service.provider_service import ProviderService


class ProviderKeyCopyTests(IsolatedAsyncioTestCase):
    async def test_wildcard_permission_does_not_grant_key_copy(self):
        user = SimpleNamespace(user=SimpleNamespace(admin=False), permissions=['*:*:*'])
        with self.assertRaises(PermissionException):
            await ProviderService.copy_key(None, user, '1', '9')

    async def test_copy_uses_selected_key_of_current_connection(self):
        user = SimpleNamespace(user=SimpleNamespace(admin=True))
        version = SimpleNamespace(credential_id=2, connection_version_id=3, version_no=4)
        service = 'module_higgsfield.service.provider_service.'
        with patch(service + 'ProviderDao.connection', AsyncMock(return_value=SimpleNamespace(current_version_id=3))), \
             patch(service + 'ProviderDao.catalog_key', AsyncMock(return_value=version)) as lookup, \
             patch(service + 'CredentialCryptoService') as crypto:
            crypto.return_value.decrypt.return_value = b'test-only'
            self.assertEqual(await ProviderService.copy_key(None, user, '1', '9'), 'test-only')
            lookup.assert_awaited_once_with(None, 1, 3, credential_version_id=9)
            crypto.return_value.decrypt.assert_called_once_with(version, 2, 3, 4)
