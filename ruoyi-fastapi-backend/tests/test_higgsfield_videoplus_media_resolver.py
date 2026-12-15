"""真实文件、上传HTTP与引用生成提交链路，使用隔离数据库及回环服务。"""

import asyncio
import hashlib
import json
import os
import tempfile
import unittest
from io import BytesIO
from PIL import Image

from sqlalchemy import text

from exceptions.exception import ServiceWarning
from module_higgsfield.entity.vo.provider_media_policy_vo import ProviderMediaPolicies
from module_higgsfield.service.generation_worker_service import GenerationWorkerService
from module_higgsfield.service.job_lease_service import JobLeaseService
from module_higgsfield.service.storage_service import StoragePolicy, StorageService
from module_higgsfield.service.videoplus_media_resolver import VideoPlusMediaResolver
from module_higgsfield.service.videoplus_submit_handler import VideoPlusSubmitHandler
from module_higgsfield.service.asset_service import AssetService
from module_higgsfield.entity.vo.generation_input_vo import VideoReferenceCheck
from module_higgsfield.service.video_reference_check_service import VideoReferenceCheckService
from tests import test_higgsfield_provider_upload_service as uploads


@unittest.skipUnless(os.getenv('HF_RUN_DB_TESTS') == '1', '需要显式启用隔离数据库测试')
class MediaResolverTests(unittest.IsolatedAsyncioTestCase):
    cleanup_schema = uploads.ProviderUploadServiceTests.cleanup_schema
    migrate = uploads.ProviderUploadServiceTests.migrate
    job = uploads.ProviderUploadServiceTests.job

    async def asyncSetUp(self) -> None:
        await uploads.ProviderUploadServiceTests.asyncSetUp(self)
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.storage = StorageService(StoragePolicy(self.temporary.name, 'local-test', '', 100000, 1000000))
        from pathlib import Path
        from unittest.mock import patch
        self.enterContext(patch('module_higgsfield.service.reference_png_cache.CACHE_ROOT', Path(self.temporary.name) / 'cache'))
        self.enterContext(patch('module_higgsfield.service.reference_rendition_cache.CACHE_ROOT', Path(self.temporary.name) / 'renditions'))
        source = BytesIO()
        Image.new('RGB', (400, 400), 'blue').save(source, 'PNG')
        self.data = source.getvalue()
        self.key = 'media/' + 'a' * 32
        await asyncio.to_thread(self.write_source)
        self.requests, self.errors = [], []
        self.mode = 'success'
        self.server = await asyncio.start_server(self.respond, '127.0.0.1', 0)
        self.addAsyncCleanup(self.close_server)
        port = self.server.sockets[0].getsockname()[1]
        async with self.sessions() as db:
            await db.execute(text("UPDATE hf_creation_job SET kind='video'"))
            await db.execute(text("UPDATE hf_model_profile SET kind='video'"))
            await db.execute(
                text(
                    "UPDATE hf_model_profile_version SET capabilities=jsonb_set(capabilities,'{referenceRules}',CAST(:rules AS jsonb))"
                ),
                {
                    'rules': json.dumps(
                        {
                            'maxTotal': 1,
                            'roles': {'first_frame': {'mediaTypes': ['image'], 'minCount': 1, 'maxCount': 1}},
                        }
                    )
                },
            )
            await db.execute(
                text('UPDATE hf_stored_file SET storage_key=:key,sha256=:sha,byte_size=:size'),
                {'key': self.key, 'sha': hashlib.sha256(self.data).hexdigest(), 'size': len(self.data)},
            )
            snapshot = await db.scalar(text('SELECT input_snapshot FROM hf_creation_job'))
            item = snapshot['compiled']['media'][0]
            item.update(
                ordinal=0,
                mediaRole='first_frame',
                sha256=hashlib.sha256(self.data).hexdigest(),
                byteSize=str(len(self.data)),
            )
            snapshot['compiled']['promptParagraphs'] = [
                [{'type': 'text', 'text': '参考'}, {'type': 'reference', 'ordinals': [0]}]
            ]
            await db.execute(
                text('UPDATE hf_creation_job SET input_snapshot=CAST(:snapshot AS jsonb)'),
                {'snapshot': json.dumps(snapshot)},
            )
            await db.execute(
                text(
                    "UPDATE hf_provider_connection_version SET base_url=:url,adapter_version='videoplus-v1',config=CAST(:config AS jsonb)"
                ),
                {
                    'url': f'http://127.0.0.1:{port}/',
                    'config': json.dumps(
                        {
                            'allowedHosts': ['127.0.0.1'],
                            'connectTimeoutSeconds': 1,
                            'readTimeoutSeconds': 2,
                            'operationTimeoutSeconds': 3,
                            'taskTimeoutSeconds': 60,
                        }
                    ),
                },
            )
            await db.commit()
            await JobLeaseService.release(db, self.lease, retry_after_seconds=0)
        policies = ProviderMediaPolicies(
            modelVersions={
                str(self.model_version_id): {
                    'roles': ['first_frame', 'last_frame'],
                    'mimeLimits': {'image/png': 100000},
                    'requiredSeconds': 60,
                    'evidenceRef': 'test-only',
                }
            }
        )
        resolver = VideoPlusMediaResolver(credential_crypto=self.crypto, policies=policies, storage=self.storage)
        self.worker = GenerationWorkerService(
            self.sessions,
            'reference-worker',
            {
                'prepare': VideoPlusSubmitHandler(credential_crypto=self.crypto, media_resolver=resolver),
            },
        )

    def write_source(self) -> None:
        with self.storage.open_key(self.key, write=True) as handle:
            handle.write(self.data)

    async def close_server(self) -> None:
        self.server.close()
        await self.server.wait_closed()

    async def respond(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            http_status = 200
            header = await reader.readuntil(b'\r\n\r\n')
            lines = header.decode().split('\r\n')
            headers = dict(line.split(': ', 1) for line in lines[1:] if ': ' in line)
            body = await reader.readexactly(int(headers.get('Content-Length', '0')))
            self.requests.append((lines[0], body))
            async with self.sessions() as db:
                # 允许发送节点的短事务；若网络等待持有锁，仍会在返回响应前超时。
                await db.execute(text("SET LOCAL lock_timeout = '1s'"))
                await db.execute(text('SELECT job_id FROM hf_creation_job FOR UPDATE'))
            if hasattr(self, 'sample_requests'):
                if lines[0] == 'POST /v1/assets/upload HTTP/1.1':
                    boundary = body.split(b'\r\n', 1)[0]
                    data = body.split(b'\r\n\r\n', 1)[1].removesuffix(b'\r\n' + boundary + b'--\r\n')
                    image = data.startswith(b'\x89PNG')
                    audio = data.startswith(b'RIFF') and data[8:12] == b'WAVE'
                    if not image and not audio:
                        self.assertEqual(data[4:8], b'ftyp')
                    response = {'code': 0, 'data': {'fileName': 'input.wav' if audio else 'input.png' if image else 'input.mp4',
                        'url': 'https://example.com/' + hashlib.sha256(data).hexdigest(), 'expiresIn': 86400,
                        'assetType': 'audio' if audio else 'image' if image else 'video',
                        'contentType': 'audio/wav' if audio else 'image/png' if image else 'video/mp4',
                        'size': str(len(data))}}
                elif lines[0] == 'POST /v1/contents/generations/tasks HTTP/1.1':
                    self.sample_requests.append(json.loads(body))
                    response = {'id': 'query-' + str(len(self.sample_requests))}
                else:
                    task = 'query-' + str(len(self.sample_requests))
                    self.assertEqual(lines[0], 'GET /v1/contents/generations/get/tasks/' + task + ' HTTP/1.1')
                    response = {'id': task, 'status': 'succeeded', 'content': {'video_url': self.output_url},
                                'usage': {'total_tokens': 123, 'completion_tokens': 100}}
                    if self.sample_requests[-1].get('draft'):
                        field = 'draft_task_id' if self.sample_requests[-1]['model'] == 'mm-nova-sd-2.5' else 'cgtid'
                        response[field] = 'reference-' + str(len(self.sample_requests))
            elif lines[0] == 'POST /v2/video_generation HTTP/1.1':
                response = {'task_id': 'task'}
            elif lines[0] == 'POST /v1/contents/generations/tasks HTTP/1.1':
                payload = json.loads(body)
                self.assertNotIn('X-Biz-Id', headers)
                self.assertNotIn('messages', payload)
                self.assertEqual(payload['model'], 'mm-eva-sd-2.5')
                self.assertEqual(payload['content'][1]['role'], getattr(self, 'expected_native_role', 'first_frame'))
                response = {'id': 'task', 'status': 'queued'}
            elif lines[0] == 'GET /v1/contents/generations/get/tasks/task HTTP/1.1':
                self.assertNotIn('X-Biz-Id', headers)
                response = {'id': 'task', 'status': 'succeeded', 'content': {'video_url': self.output_url},
                            'usage': {'total_tokens': 123, 'completion_tokens': 100}}
            elif lines[0] == 'GET /v1/video/tasks/task HTTP/1.1':
                response = {'id': 'task', 'status': 'succeeded',
                    'content': {'video_url': getattr(self, 'output_url', 'https://example.com/video?signature=secret')},
                    'usage': {'completion_tokens': 123}}
            elif lines[0] == 'GET /v1/assets/group/7?projectName=eva HTTP/1.1':
                response = self.group_response
            elif lines[0] == 'POST /v1/asset-groups/page HTTP/1.1':
                response = {'code': 0, 'data': {'records': [{'id': 7, 'name': '虚拟人像-eva',
                                                            'groupType': 'AIGC', 'projectName': 'eva'}]}}
            elif lines[0] in ('POST /v1/mm/assets HTTP/1.1', 'POST /v1/register/assets HTTP/1.1'):
                payload = json.loads(body)
                self.assertEqual(payload['ProjectName'], getattr(self, 'register_project', 'eva'))
                self.assertEqual(payload['AssetType'], getattr(self, 'registered_type', 'Image'))
                self.assertEqual(payload['URL'], 'https://example.com/reference?signature=secret')
                http_status = getattr(self, 'registration_status', 200)
                response = {'Id': getattr(self, 'registered_identity', 'asset-20261102155631-test'), 'base_resp': {'status_code': 0}}
                if getattr(self, 'registration_expired', False):
                    response = {'Id': '', 'base_resp': {'status_code': 2013, 'status_msg': 'URL has expired'}}
            elif lines[0] in ('POST /v1/mm/assets/get HTTP/1.1', 'POST /v1/assets/get HTTP/1.1'):
                if getattr(self, 'asset_disconnect', False):
                    return  # 模拟查询响应前连接断开，客户端必须保留原素材身份。
                queried_id = json.loads(body)['Id']
                self.assertIn(queried_id, {'asset-20261102155631-test', 'asset-renewed'})
                response = {'Id': queried_id, 'AssetType': getattr(self, 'registered_type', 'Image'),
                    'Status': getattr(self, 'asset_status', 'Processing' if self.mode == 'two_people' else 'Active'),
                    'URL': 'https://example.com/expired-download?expires=1', 'base_resp': {'status_code': 0}}
                response.update(getattr(self, 'asset_response_patch', {}))
                http_status = getattr(self, 'asset_http_status', 200)
            elif '/assets/upload ' in lines[0]:
                expected = self.frame_previews.pop(0) if self.mode == 'frame_pair' else self.data
                boundary = body.split(b'\r\n', 1)[0]
                received = body.split(b'\r\n\r\n', 1)[1].removesuffix(b'\r\n' + boundary + b'--\r\n')
                if received != expected:
                    self.assertLess(len(received), len(expected))
                    with Image.open(BytesIO(expected)) as source, Image.open(BytesIO(received)) as upload:
                        self.assertEqual((source.size, source.mode, source.info, source.tobytes()),
                                         (upload.size, upload.mode, upload.info, upload.tobytes()))
                response = {
                    'success': True,
                    'file_name': 'reference',
                    'asset_type': 'image',
                    'content_type': 'image/png',
                    'size': len(received),
                    'url': 'https://example.com/reference?signature=secret',
                    'expires_in': 3600,
                }
                if self.mode in ('image_edit', 'native_video'):
                    self.assertNotIn('X-Biz-Id', headers)
                    response = {'code': 0, 'data': {'fileName': 'reference.png', 'url': response['url'], 'expiresIn': 3600,
                                'assetType': 'image', 'contentType': 'image/png', 'size': str(len(received))}}
                    if getattr(self, 'registered_type', None) == 'Video':
                        response['data'].update(fileName='video.mp4', assetType='video', contentType='video/mp4')
                    if getattr(self, 'upload_responses', []):
                        response = self.upload_responses.pop(0)
                if self.mode == 'unknown':
                    response.pop('expires_in')
                if self.mode == 'revoke_after_upload':
                    async with self.sessions() as db:
                        await db.execute(text("UPDATE sys_role SET status='1'"))
                        await db.commit()
            elif lines[0] == 'POST /v1/content/models/image/edits HTTP/1.1':
                self.assertEqual(json.loads(body)['images'], ['https://example.com/reference?signature=secret'])
                http_status, response = 400, {'error': '测试在确认编辑请求后结束'}
            else:
                payload = json.loads(body)
                content = payload['messages'][0]['content']
                self.assertEqual(content[0]['text'], '参考图片 1')
                self.assertEqual(content[1]['image_url']['url'], 'asset://' + getattr(self, 'expected_person_id', 'asset-20261102155631-test') if self.mode == 'person' else 'https://example.com/reference?signature=secret')
                response = {'id': 'outer', 'choices': [{'message': {'content': '{"id":"task"}'}}]}
            encoded = json.dumps(response).encode()
            writer.write(
                f'HTTP/1.1 {http_status} Response\r\nGw-Session-Id: gw-test-123\r\nContent-Length: {len(encoded)}\r\nConnection: close\r\n\r\n'.encode() + encoded
            )
            await writer.drain()
        except Exception as error:
            self.errors.append(type(error).__name__)
        finally:
            writer.close()
            await writer.wait_closed()

    async def run_native_image_edits(self, responses, rounds):
        from unittest.mock import patch
        from module_higgsfield.service.image_worker_runtime import create_image_worker
        from tests.test_higgsfield_image_request import capability

        self.mode = 'image_edit'
        self.upload_responses = list(responses)
        async with self.sessions() as db:
            snapshot = await db.scalar(text('SELECT input_snapshot FROM hf_creation_job'))
            snapshot['compiled']['media'][0]['mediaRole'] = 'reference_image'
            snapshot['parameters'] = {}
            await db.execute(text("UPDATE hf_creation_job SET kind='image', input_snapshot=CAST(:s AS jsonb)"),
                             {'s': json.dumps(snapshot)})
            await db.execute(text("UPDATE hf_model_profile SET kind='image'"))
            await db.execute(text("UPDATE hf_model_profile_version SET gateway_alias='mm-imagen2', capabilities=CAST(:c AS jsonb)"),
                             {'c': capability().model_dump_json(by_alias=True)})
            await db.commit()
        worker = create_image_worker(self.sessions, 'image-edit-test', storage=self.storage,
                                     credential_crypto=self.crypto, max_decoded_bytes=100000)
        port = self.server.sockets[0].getsockname()[1]
        with patch('module_higgsfield.service.gateway_image_test.BASE', f'http://127.0.0.1:{port}'):
            for _ in range(rounds):
                async with self.sessions() as db:
                    await db.execute(text("UPDATE hf_creation_job SET next_action_time=clock_timestamp() WHERE orchestration_state IN ('0','1')"))
                    await db.commit()
                await worker.run_once()
        self.assertEqual(self.errors, [])
        async with self.sessions() as db:
            trace = await db.scalar(text("SELECT request_metadata->'exchanges' FROM hf_provider_call WHERE operation='upload' ORDER BY call_id LIMIT 1"))
            exchange = next(iter(trace.values()))
            self.assertEqual(exchange['diagnostic']['responseHeaders']['gw-session-id'], 'gw-test-123')
            self.assertNotIn('X-Biz-Id', exchange['request']['headers'])
            return await db.scalar(text('SELECT orchestration_state FROM hf_creation_job'))

    async def test_corrupt_png_copy_uploads_original_bytes(self):
        from module_higgsfield.service import reference_png_cache as cache

        digest = hashlib.sha256(self.data).hexdigest()
        path = cache.prepare_copy(BytesIO(self.data), self.asset_version_id, digest, len(self.data))
        corrupted = bytearray(path.read_bytes())
        corrupted[-1] ^= 1
        path.write_bytes(corrupted)
        await self.run_native_image_edits([], 1)
        self.assertEqual(len(self.requests), 2)
        multipart = self.requests[0][1]
        boundary = multipart.split(b'\r\n', 1)[0]
        uploaded = multipart.split(b'\r\n\r\n', 1)[1].removesuffix(b'\r\n' + boundary + b'--\r\n')
        self.assertEqual(uploaded, self.data)
        self.assertIsNone(cache.prepare_copy(BytesIO(self.data), self.asset_version_id, digest, len(self.data)))
        self.assertFalse(path.exists())

    async def test_native_upload_rejected_stops_before_edit(self):
        state = await self.run_native_image_edits([{'code': 409, 'msg': '文件类型错误'}], 2)
        self.assertEqual(state, '6')
        self.assertEqual(len(self.requests), 1)

    async def test_native_upload_retries_only_once(self):
        state = await self.run_native_image_edits([{'code': 0, 'data': {}}] * 2, 4)
        self.assertEqual(state, '6')
        self.assertEqual([line.split()[1] for line, _ in self.requests], ['/v1/assets/upload'] * 2)

    async def test_native_upload_recovers_and_submits_edit_once(self):
        await self.run_native_image_edits([{'code': 0, 'data': {}}], 2)
        self.assertEqual([line.split()[1] for line, _ in self.requests],
                         ['/v1/assets/upload', '/v1/assets/upload', '/v1/content/models/image/edits'])

    async def test_native_image_edits_use_uploaded_url(self):
        await self.run_native_image_edits([], 1)

        self.assertEqual([line.split()[1] for line, _ in self.requests],
                         ['/v1/assets/upload', '/v1/content/models/image/edits'])
        async with self.sessions() as db:
            meta = await db.scalar(text("SELECT request_metadata FROM hf_provider_call WHERE operation='upload'"))
            self.assertTrue(meta['losslessPng'])
            self.assertEqual(meta['sourceSha256'], hashlib.sha256(self.data).hexdigest())
            self.assertLess(int(meta['byteSize']), int(meta['sourceByteSize']))

    async def test_native_image_edit_adapts_oversized_transparent_png(self):
        self.storage = StorageService(StoragePolicy(self.temporary.name, 'local-test', '', 30_000_000, 8_000_000))
        stream = BytesIO()
        Image.new('RGBA', (2500, 2100), (20, 40, 60, 100)).save(stream, 'PNG', compress_level=0)
        self.data = stream.getvalue()
        self.assertGreater(len(self.data), 20_000_000)
        digest = hashlib.sha256(self.data).hexdigest()
        async with self.sessions() as db:
            key = 'media/' + 'e' * 32
            with self.storage.open_key(key, write=True) as handle:
                handle.write(self.data)
            snapshot = await db.scalar(text('SELECT input_snapshot FROM hf_creation_job'))
            snapshot['compiled']['media'][0].update(width=2500, height=2100, sha256=digest, byteSize=str(len(self.data)))
            await db.execute(text('UPDATE hf_creation_job SET input_snapshot=CAST(:s AS jsonb)'), {'s': json.dumps(snapshot)})
            await db.execute(text('UPDATE hf_stored_file SET storage_key=:k,width=2500,height=2100,sha256=:d,byte_size=:n'),
                             {'k': key, 'd': digest, 'n': len(self.data)})
            await db.commit()
        await self.run_native_image_edits([], 1)
        self.assertEqual([line.split()[1] for line, _ in self.requests],
                         ['/v1/assets/upload', '/v1/content/models/image/edits'])
        with self.storage.open_key(key) as handle:
            self.assertEqual(hashlib.file_digest(handle, 'sha256').hexdigest(), digest)

    async def test_access_revoked_before_upload_sends_no_media(self):
        changes = (
            ("UPDATE hf_project SET status='1'", "UPDATE hf_project SET status='0'"),
            ("UPDATE sys_user SET status='1'", "UPDATE sys_user SET status='0'"),
            ("UPDATE sys_role SET status='1'", "UPDATE sys_role SET status='0'"),
        )
        for revoke, restore in changes:
            with self.subTest(revoke=revoke):
                async with self.sessions() as db:
                    await db.execute(text(revoke))
                    await db.execute(text("UPDATE hf_creation_job SET next_action_time=clock_timestamp()-interval '1 second'"))
                    await db.commit()

                self.assertEqual((await self.worker.run_once())[0]['status'], 'handler_failed')
                self.assertEqual(self.requests, [])
                async with self.sessions() as db:
                    self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_provider_call')), 0)
                    self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_provider_upload')), 0)
                    self.assertEqual(await db.scalar(text('SELECT orchestration_state FROM hf_creation_job')), '1')
                    await db.execute(text(restore))
                    await db.commit()

    async def test_virtual_person_uses_registered_id_after_active(self):
        # 先保留一次成功上传，再模拟它属于历史任务；注册证据必须另建当前任务调用。
        self.mode = 'revoke_after_upload'
        self.assertEqual((await self.worker.run_once())[0]['status'], 'handler_failed')
        async with self.sessions() as db:
            await db.execute(text("UPDATE sys_role SET status='0'"))
            await db.execute(text("UPDATE hf_creation_job SET next_action_time=clock_timestamp()-interval '1 second'"))
            await db.execute(text('UPDATE hf_provider_call SET job_id=job_id+10000'))
            await db.commit()
        self.mode = 'person'
        async with self.sessions() as db:
            cap = await db.scalar(text('SELECT capabilities FROM hf_model_profile_version'))
            cap['referenceRules'] = {'maxTotal': 1, 'roles': {'reference_person': {'mediaTypes': ['image'], 'maxCount': 1}}}
            snapshot = await db.scalar(text('SELECT input_snapshot FROM hf_creation_job'))
            snapshot['compiled']['media'][0]['mediaRole'] = 'reference_person'
            await db.execute(text("UPDATE hf_model_profile_version SET gateway_alias='mm-eva-sd-2.5',capabilities=CAST(:cap AS jsonb)"), {'cap': json.dumps(cap)})
            await db.execute(text('UPDATE hf_creation_job SET input_snapshot=CAST(:snapshot AS jsonb)'), {'snapshot': json.dumps(snapshot)})
            await db.commit()
        policy = ProviderMediaPolicies(modelVersions={str(self.model_version_id): {
            'roles': ['reference_person'], 'mimeLimits': {'image/png': 100000}, 'requiredSeconds': 60, 'evidenceRef': 'test-only'}})
        self.worker.handlers['prepare'] = VideoPlusSubmitHandler(credential_crypto=self.crypto,
            media_resolver=VideoPlusMediaResolver(credential_crypto=self.crypto, policies=policy, storage=self.storage))
        self.assertEqual((await self.worker.run_once())[0]['status'], 'handled')
        self.assertEqual(self.errors, [])
        self.assertEqual([row[0].split(' ')[1] for row in self.requests],
            ['/v1/assets/upload', '/v1/mm/assets', '/v1/mm/assets/get', '/v1/chat/completions'])
        async with self.sessions() as db:
            calls = (await db.execute(text('SELECT job_id,operation,request_metadata FROM hf_provider_call ORDER BY call_id'))).mappings().all()
            job_id = await db.scalar(text('SELECT job_id FROM hf_creation_job'))
            self.assertNotEqual(calls[0]['job_id'], job_id)
            self.assertEqual([row['operation'] for row in calls[1:]], ['register', 'asset_get', 'video_submit'])
            self.assertTrue(all(row['job_id'] == job_id for row in calls[1:]))
            self.assertTrue(all(row['request_metadata'].get('exchanges') for row in calls[1:]))

    async def test_h3_marked_frame_uses_upload_url_without_registration(self):
        from unittest.mock import patch
        self.mode = 'native_video'
        port = self.server.sockets[0].getsockname()[1]
        self.enterContext(patch('module_higgsfield.service.gateway_image_test.BASE', f'http://127.0.0.1:{port}'))
        async with self.sessions() as db:
            await db.execute(text("UPDATE hf_model_profile_version SET gateway_alias='mm-h3'"))
            snapshot = await db.scalar(text('SELECT input_snapshot FROM hf_creation_job'))
            snapshot['compiled']['media'][0].update(virtualPortrait=True, width=400, height=400, mimeType='image/png')
            await db.execute(text('UPDATE hf_creation_job SET input_snapshot=CAST(:snapshot AS jsonb)'),
                             {'snapshot': json.dumps(snapshot)})
            await db.commit()
        self.assertEqual((await self.worker.run_once())[0]['status'], 'handled')
        self.assertEqual(self.errors, [])
        self.assertEqual([row[0].split(' ')[1] for row in self.requests], ['/v1/assets/upload', '/v2/video_generation'])
        frame = json.loads(self.requests[-1][1])['content'][1]
        self.assertEqual(frame['role'], 'first_frame')
        self.assertEqual(frame['image_url']['url'], 'https://example.com/reference?signature=secret')

    async def test_virtual_first_frame_submits_registered_id(self):
        await self.check_native_portrait('first_frame')

    async def test_virtual_last_frame_submits_registered_id_with_ordinary_first(self):
        await self.check_native_portrait('last_frame')

    async def test_virtual_reference_submits_registered_id(self):
        await self.check_native_portrait('reference_person')

    async def test_selected_portrait_reused_at_both_frame_positions(self):
        await self.check_native_portrait('first_frame', prewarm=True)

    async def test_native_video_portrait_prewarm_and_reuse(self):
        await self.check_native_portrait('reference_video', prewarm=True)

    async def test_native_video_portrait_worker_registration(self):
        await self.check_native_portrait('reference_video')

    async def recovery_step(self):
        async with self.sessions() as db:
            await db.execute(text("UPDATE hf_creation_job SET next_action_time=clock_timestamp()"))
            await db.execute(text("UPDATE hf_provider_call SET response_metadata=response_metadata #- "
                                  "'{assetRegistrations,eva,nextCheck}' WHERE operation='upload'"))
            await db.commit()
        await self.worker.run_once()
        self.assertEqual(self.errors, [])

    async def test_recovery_prewarm_502_finds_video(self):
        self.registration_status = 502
        await self.prepare_native_portrait('reference_video', prewarm=True)
        name = json.loads(self.requests[-1][1])['Name']
        self.assertTrue(name.startswith('人物参考视频-'))
        self.group_response = {'code': 0, 'data': [
            dict(groupId='7', projectName='eva', assetType='Video', name='人物参考视频', assetId='asset-other'),
            dict(groupId='7', projectName='eva', assetType='Video', name=name, assetId='asset-20261102155631-test')]}
        await self.recovery_step()
        self.assertEqual([line.split()[1] for line, _ in self.requests], [
            '/v1/assets/upload', '/v1/asset-groups/page', '/v1/register/assets',
            '/v1/assets/group/7?projectName=eva', '/v1/assets/get', '/v1/contents/generations/tasks'])

        from module_higgsfield.entity.do.job_do import HfCreationJob
        from module_higgsfield.service.generation_trace_service import GenerationTraceService
        from unittest.mock import patch
        async with self.sessions() as db:
            job = await db.get(HfCreationJob, self.lease.job_id)
            with patch('module_higgsfield.service.generation_trace_service.ProviderUploadCryptoService',
                       return_value=self.upload_crypto):
                trace = await GenerationTraceService.read(db, job, include_media_urls=True)
            hidden = await GenerationTraceService.read(db, job, include_body=False)
        self.assertTrue(trace['references'][0]['portrait'])
        self.assertEqual(len(trace['calls']), 6)
        self.assertTrue(all(call['exchanges'][0]['curl'] for call in trace['calls']))
        self.assertTrue(trace['calls'][2]['preparation'])
        self.assertEqual(trace['calls'][2]['httpStatus'], 502)
        self.assertIn('https://example.com/reference?signature=secret', trace['calls'][2]['exchanges'][0]['curl'])
        self.assertNotIn('asset-other', str(trace))
        self.assertTrue(all(not c['exchanges'][0]['curl'] for c in hidden['calls']))

    async def test_recovery_timeout_requires_two_misses_before_retry(self):
        from unittest.mock import patch, AsyncMock
        from module_higgsfield.service.provider_http_service import ProviderHttpResult, ProviderHttpService
        await self.prepare_native_portrait('reference_person')
        with patch.object(ProviderHttpService, 'register_asset', AsyncMock(return_value=ProviderHttpResult('timeout'))) as mock:
            await self.worker.run_once()
            name = mock.await_args.kwargs['name']
        self.group_response = {'code': 0, 'data': []}
        await self.recovery_step()
        self.assertEqual(self.requests[-1][0].split()[1], '/v1/assets/group/7?projectName=eva')
        await self.recovery_step()
        self.assertEqual([line.split()[1] for line, _ in self.requests][-5:], [
            '/v1/assets/group/7?projectName=eva', '/v1/assets/group/7?projectName=eva',
            '/v1/register/assets', '/v1/assets/get', '/v1/contents/generations/tasks'])
        self.assertEqual(json.loads(self.requests[-3][1])['Name'], name)

    async def test_recovery_upload_timeout_retries_once_then_diagnoses(self):
        from unittest.mock import patch, AsyncMock
        from module_higgsfield.service.provider_http_service import ProviderHttpResult, ProviderHttpService
        from module_higgsfield.entity.do.job_do import HfCreationJob
        from module_higgsfield.service.generation_diagnostic_service import GenerationDiagnosticService

        await self.prepare_native_portrait('first_frame')
        with patch.object(ProviderHttpService, 'upload', AsyncMock(return_value=ProviderHttpResult('timeout'))) as mock:
            for _ in range(3):
                await self.recovery_step()
            self.assertEqual(mock.await_count, 2)
        self.assertFalse(self.requests)
        async with self.sessions() as db:
            job = await db.get(HfCreationJob, self.lease.job_id)
            self.assertEqual(job.orchestration_state, '6')
            self.assertEqual((await GenerationDiagnosticService.read(db, job))['code'], 'UPLOAD_ADDRESS_UNUSABLE')

    async def test_recovery_expired_url_refreshes_before_registering(self):
        await self.prepare_native_portrait('first_frame')
        self.registration_expired = True
        await self.worker.run_once()
        self.registration_expired = False
        await self.recovery_step()
        self.assertEqual([line.split()[1] for line, _ in self.requests], [
            '/v1/assets/upload', '/v1/asset-groups/page', '/v1/register/assets',
            '/v1/assets/upload', '/v1/register/assets', '/v1/assets/get', '/v1/contents/generations/tasks'])

    async def test_recovery_processing_stops_at_wait_limit(self):
        await self.prepare_native_portrait('first_frame')
        self.asset_status = 'Processing'
        await self.worker.run_once()
        async with self.sessions() as db:
            await db.execute(text("UPDATE hf_creation_job SET attempt_count=120"))
            await db.commit()
        await self.recovery_step()
        async with self.sessions() as db:
            self.assertEqual(await db.scalar(text("SELECT orchestration_state FROM hf_creation_job")), '6')
        self.assertEqual([line.split()[1] for line, _ in self.requests].count('/v1/register/assets'), 1)
        self.assertNotIn('/v1/contents/generations/tasks', [line.split()[1] for line, _ in self.requests])

    async def test_recovery_repeated_502_has_only_one_retry(self):
        self.registration_status = 502
        await self.prepare_native_portrait('first_frame')
        await self.worker.run_once()
        self.group_response = {'code': 0, 'data': []}
        for _ in range(6):
            await self.recovery_step()
        paths = [line.split()[1] for line, _ in self.requests]
        self.assertEqual(paths.count('/v1/register/assets'), 2)
        self.assertNotIn('/v1/contents/generations/tasks', paths)
        async with self.sessions() as db:
            self.assertEqual(await db.scalar(text("SELECT orchestration_state FROM hf_creation_job")), '6')

    async def test_recovery_group_error_stops_without_resend(self):
        self.registration_status = 502
        await self.prepare_native_portrait('first_frame')
        await self.worker.run_once()
        self.group_response = {'code': 404, 'data': None}
        for _ in range(4):
            await self.recovery_step()
        self.assertEqual(await self.worker.run_once(), [])
        paths = [line.split()[1] for line, _ in self.requests]
        self.assertEqual(paths.count('/v1/register/assets'), 1)
        self.assertEqual(paths.count('/v1/assets/group/7?projectName=eva'), 4)
        self.assertNotIn('/v1/contents/generations/tasks', paths)
        async with self.sessions() as db:
            row = (await db.execute(text("SELECT orchestration_state,upstream_state,next_action_time FROM hf_creation_job"))).one()
            self.assertEqual(tuple(row), ('6', '0', None))
            from module_higgsfield.service.generation_diagnostic_service import GenerationDiagnosticService
            from module_higgsfield.entity.do.job_do import HfCreationJob
            from sqlalchemy import select
            job = await db.scalar(select(HfCreationJob))
            diagnostic = await GenerationDiagnosticService.read(db, job)
            self.assertEqual(diagnostic['code'], 'ASSET_REGISTRATION_BLOCKED')

    async def prepare_native_portrait(self, role, prewarm=False):
        from unittest.mock import patch
        self.mode = 'native_video'
        port = self.server.sockets[0].getsockname()[1]
        self.enterContext(patch('module_higgsfield.service.gateway_image_test.BASE', f'http://127.0.0.1:{port}'))
        async with self.sessions() as db:
            rules = {name: {'mediaTypes': ['image'], 'maxCount': 1} for name in ('first_frame', 'last_frame', 'reference_person')}
            if role == 'reference_video':
                import subprocess
                from pathlib import Path
                self.registered_type = 'Video'
                self.expected_native_role = role
                rules[role] = {'mediaTypes': ['video'], 'maxCount': 1}
                clip = Path(self.temporary.name) / 'clip.mp4'
                await asyncio.to_thread(subprocess.run, ['ffmpeg', '-loglevel', 'error', '-f', 'lavfi', '-i',
                    'color=blue:size=960x540:rate=24', '-t', '5', '-c:v', 'libx264', str(clip)], check=True)
                self.data = clip.read_bytes()
                self.key = 'media/' + 'b' * 32
                await asyncio.to_thread(self.write_source)
                await db.execute(text("UPDATE hf_asset SET media_type='video', is_fictional_person=true"))
                await db.execute(text("UPDATE hf_stored_file SET storage_key=:k,sha256=:sha,byte_size=:n,mime_type='video/mp4',width=960,height=540,seconds=5"),
                                 {'k': self.key, 'sha': hashlib.sha256(self.data).hexdigest(), 'n': len(self.data)})
            await db.execute(text("UPDATE hf_model_profile_version SET gateway_alias='mm-eva-sd-2.5', "
                                  "capabilities=jsonb_set(capabilities,'{referenceRules}',CAST(:rules AS jsonb))"),
                             {'rules': json.dumps({'maxTotal': 2, 'roles': rules})})
            snapshot = await db.scalar(text('SELECT input_snapshot FROM hf_creation_job'))
            media = snapshot['compiled']['media']
            if role == 'last_frame':
                media.append({**media[0], 'ordinal': 1})
            media[-1]['mediaRole'] = role
            if role != 'reference_person':
                media[-1]['virtualPortrait'] = True
            else:
                self.expected_native_role = 'reference_image'
            if role == 'reference_video':
                media[0].update(mediaType='video', mimeType='video/mp4', seconds='5', width=960, height=540,
                                sha256=hashlib.sha256(self.data).hexdigest(), byteSize=str(len(self.data)))
                snapshot['compiled']['videoAdaptation'] = 1
            elif prewarm:
                await db.execute(text('UPDATE hf_stored_file SET width=400,height=400'))
                media.append({**media[0], 'ordinal': 1, 'mediaRole': 'last_frame'})
            await db.execute(text('UPDATE hf_creation_job SET input_snapshot=CAST(:snapshot AS jsonb)'),
                             {'snapshot': json.dumps(snapshot)})
            await db.commit()
        policy = ProviderMediaPolicies(modelVersions={str(self.model_version_id): {
            'roles': list(rules), 'mimeLimits': {'image/png': 100000, 'video/mp4': 100000}, 'requiredSeconds': 60,
            'evidenceRef': 'test-only'}})
        self.worker.handlers['prepare'] = VideoPlusSubmitHandler(credential_crypto=self.crypto,
            media_resolver=VideoPlusMediaResolver(credential_crypto=self.crypto, policies=policy, storage=self.storage))
        if prewarm:
            from unittest.mock import AsyncMock
            from module_higgsfield.service.reference_preparation_service import ReferencePreparationService
            payload = VideoReferenceCheck(projectId=str(self.project_id), modelVersionId=str(self.model_version_id),
                references=[dict(referenceKey='1', assetVersionId=str(self.asset_version_id), mediaRole=role if role == 'reference_video' else 'reference_person', ordinal=0)])
            with patch('module_higgsfield.service.reference_preparation_service.CredentialCryptoService', return_value=self.crypto), patch(
                    'module_higgsfield.service.reference_preparation_service.StorageService', return_value=self.storage), patch.dict(
                    os.environ, {'HF_PROVIDER_MEDIA_POLICY': policy.model_dump_json(by_alias=True)}):
                await ReferencePreparationService.run(self.engine, self.owner, payload, AsyncMock(return_value=False))

    async def check_native_portrait(self, role, prewarm=False):
        await self.prepare_native_portrait(role, prewarm)
        if prewarm:
            self.assertEqual([row[0].split(' ')[1] for row in self.requests],
                ['/v1/assets/upload', '/v1/asset-groups/page', '/v1/register/assets', '/v1/assets/get'])
        self.assertEqual((await self.worker.run_once())[0]['status'], 'handled')
        self.assertEqual(self.errors, [])
        if prewarm:
            self.assertEqual([row[0].split(' ')[1] for row in self.requests[4:]],
                             ['/v1/assets/get', '/v1/contents/generations/tasks'])
            frames = json.loads(self.requests[-1][1])['content'][1:]
            if role == 'reference_video':
                self.assertEqual(frames[0]['video_url']['url'], 'asset://asset-20261102155631-test')
                return
            self.assertEqual([frame['role'] for frame in frames], ['first_frame', 'last_frame'])
            self.assertEqual({frame['image_url']['url'] for frame in frames}, {'asset://asset-20261102155631-test'})
            return
        self.assertEqual([row[0].split(' ')[1] for row in self.requests],
                         ['/v1/assets/upload', '/v1/asset-groups/page', '/v1/register/assets',
                          '/v1/assets/get', '/v1/contents/generations/tasks'])
        self.assertEqual(json.loads(self.requests[2][1])['GroupId'], 7)
        content = json.loads(self.requests[-1][1])['content']
        if role == 'last_frame':
            self.assertEqual(content[1]['image_url']['url'], 'https://example.com/reference?signature=secret')
        frame = content[-1]
        self.assertEqual(frame['video_url' if role == 'reference_video' else 'image_url']['url'], 'asset://asset-20261102155631-test')
        self.assertEqual(frame['role'], 'reference_image' if role == 'reference_person' else role)

    async def test_all_people_register_before_waiting_and_processing_rechecks_in_five_seconds(self):
        self.mode = 'two_people'
        async with self.sessions() as db:
            other = await db.scalar(text('INSERT INTO hf_asset_version(asset_id,version_no,file_id,create_user_id,create_time,update_time) '
                'SELECT asset_id,version_no+1,file_id,create_user_id,NOW(),NOW() FROM hf_asset_version LIMIT 1 RETURNING version_id'))
            cap = await db.scalar(text('SELECT capabilities FROM hf_model_profile_version'))
            cap['referenceRules'] = {'maxTotal': 2, 'roles': {'reference_person': {'mediaTypes': ['image'], 'maxCount': 2}}}
            snapshot = await db.scalar(text('SELECT input_snapshot FROM hf_creation_job'))
            first = snapshot['compiled']['media'][0]
            first['mediaRole'] = 'reference_person'
            snapshot['compiled']['media'].append({**first, 'ordinal': 1, 'assetVersionId': str(other)})
            await db.execute(text("UPDATE hf_model_profile_version SET gateway_alias='mm-eva-sd-2.5',capabilities=CAST(:cap AS jsonb)"), {'cap': json.dumps(cap)})
            await db.execute(text('UPDATE hf_creation_job SET input_snapshot=CAST(:snapshot AS jsonb)'), {'snapshot': json.dumps(snapshot)})
            await db.commit()
        policy = ProviderMediaPolicies(modelVersions={str(self.model_version_id): {
            'roles': ['reference_person'], 'mimeLimits': {'image/png': 100000}, 'requiredSeconds': 60, 'evidenceRef': 'test-only'}})
        self.worker.handlers['prepare'] = VideoPlusSubmitHandler(credential_crypto=self.crypto,
            media_resolver=VideoPlusMediaResolver(credential_crypto=self.crypto, policies=policy, storage=self.storage))
        self.assertEqual((await self.worker.run_once())[0]['status'], 'handler_failed')
        self.assertEqual(self.errors, [])
        self.assertEqual([r[0].split(' ')[1] for r in self.requests],
            ['/v1/assets/upload', '/v1/assets/upload', '/v1/mm/assets', '/v1/mm/assets', '/v1/mm/assets/get'])
        async with self.sessions() as db:
            seconds = await db.scalar(text('SELECT EXTRACT(EPOCH FROM next_action_time-clock_timestamp()) FROM hf_creation_job'))
            self.assertGreater(seconds, 0)
            self.assertLessEqual(seconds, 5)
            self.assertEqual(await db.scalar(text("SELECT count(*) FROM hf_provider_call WHERE operation='video_submit'")), 0)

    async def test_revocation_during_upload_blocks_generation_and_reuses_saved_upload(self):
        self.mode = 'revoke_after_upload'
        self.assertEqual((await self.worker.run_once())[0]['status'], 'handler_failed')
        self.assertEqual([item[0].split(' ')[1] for item in self.requests], ['/v1/assets/upload'])
        async with self.sessions() as db:
            self.assertEqual(await db.scalar(text('SELECT state FROM hf_provider_upload')), '1')
            self.assertEqual(await db.scalar(text('SELECT orchestration_state FROM hf_creation_job')), '1')
            self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_provider_call')), 1)
            await db.execute(text("UPDATE sys_role SET status='0'"))
            await db.execute(text("UPDATE hf_creation_job SET next_action_time=clock_timestamp()-interval '1 second'"))
            await db.commit()
        self.mode = 'success'
        self.assertEqual((await self.worker.run_once())[0]['status'], 'handled')
        self.assertEqual([item[0].split(' ')[1] for item in self.requests],
                         ['/v1/assets/upload', '/v1/chat/completions'])
        self.assertEqual(self.errors, [])

        from module_higgsfield.entity.do.job_do import HfCreationJob
        from module_higgsfield.service.generation_trace_service import GenerationTraceService
        async with self.sessions() as db:
            job = await db.get(HfCreationJob, self.lease.job_id)
            trace = await GenerationTraceService.read(db, job, include_body=False)
        upload, reuse = trace['references'][0]['transfers']
        body = self.requests[0][1]
        boundary = body.split(b'\r\n', 1)[0]
        raw = body.split(b'\r\n\r\n', 1)[1].removesuffix(b'\r\n' + boundary + b'--\r\n')
        self.assertEqual(upload['bytes'], len(raw))
        self.assertGreaterEqual(upload['durationMs'], 0)
        self.assertEqual(reuse, {'mode': 'reuse', 'bytes': 0, 'durationMs': 0})
        wait = trace['supplierWaits'][0]
        self.assertGreaterEqual(wait['bodyMs'], wait['headersMs'])

    async def test_upload_then_submit_reference_without_nas_path(self) -> None:
        result = await self.worker.run_once()
        self.assertEqual(result[0]['status'], 'handled')
        self.assertEqual(self.errors, [])
        self.assertEqual(
            [item[0].split(' ')[1] for item in self.requests], ['/v1/assets/upload', '/v1/chat/completions']
        )
        self.assertNotIn(self.temporary.name.encode(), self.requests[1][1])
        async with self.sessions() as db:
            self.assertEqual(await db.scalar(text('SELECT orchestration_state FROM hf_creation_job')), '4')
            self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_provider_call')), 2)

    async def test_preflight_small_frame_and_corrupt_original(self):
        stream = BytesIO()
        Image.new('RGB', (200, 200), 'red').save(stream, 'PNG')
        raw = stream.getvalue()
        payload = VideoReferenceCheck(projectId=str(self.project_id), modelVersionId=str(self.model_version_id),
            references=[dict(referenceKey='1', assetVersionId=str(self.asset_version_id), mediaRole='first_frame', ordinal=0)])
        async with self.sessions() as db:
            await db.execute(text("UPDATE hf_model_profile_version SET gateway_alias='mm-eva-sd-2.5'"))
            for data in (raw, b'broken'):
                key = 'media/' + ('c' if data == raw else 'd') * 32
                with self.storage.open_key(key, write=True) as file:
                    file.write(data)
                await db.execute(text('UPDATE hf_stored_file SET width=200,height=200,sha256=:d,byte_size=:n,storage_key=:k'),
                                 {'d': hashlib.sha256(data).hexdigest(), 'n': len(data), 'k': key})
                await db.commit()
                if data == raw:
                    # 2.5 先校验原片尺寸，2.0 仍允许将小图补边后上传。
                    with self.assertRaises(ServiceWarning) as rejected:
                        await VideoReferenceCheckService.check(db, self.owner, payload, self.storage)
                    self.assertIn('300～6000', rejected.exception.message)
                    await db.rollback()
                    await db.execute(text("UPDATE hf_model_profile_version SET gateway_alias='mm-eva-sd-2.0'"))
                    await db.commit()
                result = await VideoReferenceCheckService.check(db, self.owner, payload, self.storage)
                if data == raw:
                    self.assertEqual(result['issues'], [])
                    self.assertEqual(len(result['adapted']), 1)
                    preview, _, _, _ = await AssetService.media(db, self.owner, self.asset_version_id,
                        video_model_version=int(self.model_version_id), storage=self.storage)
                    with Image.open(BytesIO(b''.join(preview))) as frame:
                        self.assertEqual(frame.size, (300, 300))
                    with self.storage.open_key(key) as file:
                        self.assertEqual(file.read(), raw)
                else:
                    self.assertIn('无法安全解码', result['issues'][0])
            self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_provider_call')), 0)
        self.assertEqual(self.requests, [])

    async def test_eva_method_migration_is_idempotent(self):
        import importlib.util

        async with self.sessions() as db:
            await db.execute(text("""UPDATE hf_model_profile_version SET gateway_alias='mm-eva-sd-2.5',
                capabilities=jsonb_set(capabilities,'{referenceRules,roles,reference_video}',
                      '{"mediaTypes":["video"],"maxCount": 3}'::jsonb)"""))
            await db.commit()
        path = uploads.intent.pipeline.MIGRATIONS / '20261130_93_eva_video_methods.py'
        spec = importlib.util.spec_from_file_location('method_migration', path)
        self.migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.migration)
        await self.migrate('upgrade')
        await self.migrate('upgrade')
        async with self.sessions() as db:
            cap = await db.scalar(text('SELECT capabilities FROM hf_model_profile_version'))
            self.assertEqual(cap['referenceRules']['roles']['reference_video']['maxCount'], 10)
            self.assertEqual(cap['parametersSchema']['properties']['duration']['enum'][-1], 30)
            self.assertEqual(await db.scalar(text("SELECT count(*) FROM hf_audit_log WHERE action='model.video_methods_enabled'")), 1)

    async def test_frame_pair_migration_preview_and_submission(self):
        import importlib.util

        self.mode = 'frame_pair'
        tail = BytesIO()
        Image.new('RGB', (460, 100), 'red').save(tail, 'PNG')
        raw = tail.getvalue()
        key = 'media/' + 'f' * 32
        with self.storage.open_key(key, write=True) as handle:
            handle.write(raw)
        async with self.sessions() as db:
            await db.execute(text("UPDATE hf_model_profile_version SET gateway_alias='mm-eva-sd-2.5', "
                "capabilities=jsonb_set(capabilities,'{referenceRules,maxTotal}','2')"))
            await db.commit()
        path = uploads.intent.pipeline.MIGRATIONS / '20261130_92_eva_last_frame.py'
        spec = importlib.util.spec_from_file_location('frame_migration', path)
        self.migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.migration)
        await self.migrate('upgrade')
        await self.migrate('upgrade')
        async with self.sessions() as db:
            self.assertEqual(await db.scalar(text("SELECT count(*) FROM hf_audit_log WHERE action='model.last_frame_enabled'")), 1)
            file_id = await db.scalar(text("INSERT INTO hf_stored_file(storage_key,sha256,byte_size,mime_type,width,height,state,create_time,update_time) "
                "VALUES(:k,:d,:n,'image/png',460,100,'1',NOW(),NOW()) RETURNING file_id"),
                {'k': key, 'd': hashlib.sha256(raw).hexdigest(), 'n': len(raw)})
            tail_version = await db.scalar(text("INSERT INTO hf_asset_version(asset_id,version_no,file_id,create_user_id,create_time,update_time) "
                "SELECT asset_id,version_no+1,:f,create_user_id,NOW(),NOW() FROM hf_asset_version WHERE version_id=:v RETURNING version_id"),
                {'f': file_id, 'v': self.asset_version_id})
            snapshot = await db.scalar(text('SELECT input_snapshot FROM hf_creation_job'))
            first = snapshot['compiled']['media'][0]
            snapshot['compiled']['media'].append({**first, 'ordinal': 1, 'mediaRole': 'last_frame', 'assetVersionId': str(tail_version),
                'fileId': str(file_id), 'sha256': hashlib.sha256(raw).hexdigest(), 'byteSize': str(len(raw)), 'width': 460, 'height': 100})
            await db.execute(text('UPDATE hf_creation_job SET input_snapshot=CAST(:s AS jsonb)'), {'s': json.dumps(snapshot)})
            await db.commit()
            self.frame_previews = []
            for version, dimensions in [(self.asset_version_id, (400, 400)), (tail_version, (460, 300))]:
                stream, _, _, _ = await AssetService.media(db, self.owner, version,
                    video_model_version=int(self.model_version_id), storage=self.storage)
                if hasattr(stream, '__aiter__'):
                    data = b''.join([chunk async for chunk in stream])
                else:
                    data = b''.join(stream)
                with Image.open(BytesIO(data)) as frame:
                    self.assertEqual(frame.size, dimensions)
                self.frame_previews.append(data)
        self.assertEqual((await self.worker.run_once())[0]['status'], 'handled')
        self.assertEqual(self.errors, [])
        self.assertEqual(self.frame_previews, [])
        payload = json.loads(self.requests[-1][1])
        self.assertEqual(payload['ratio'], 'adaptive')
        self.assertEqual([i['role'] for i in payload['messages'][0]['content'][1:]], ['first_frame', 'last_frame'])

    async def test_padded_frame_preview_matches_uploaded_bytes(self):
        source = BytesIO()
        Image.new('RGB', (461, 100), 'red').save(source, 'PNG')
        raw = source.getvalue()
        key = 'media/' + 'b' * 32
        with self.storage.open_key(key, write=True) as file:
            file.write(raw)
        digest = hashlib.sha256(raw).hexdigest()
        async with self.sessions() as db:
            snapshot = await db.scalar(text('SELECT input_snapshot FROM hf_creation_job'))
            snapshot['compiled']['media'][0].update(width=461, height=100, sha256=digest, byteSize=str(len(raw)))
            await db.execute(text('UPDATE hf_creation_job SET input_snapshot=CAST(:s AS jsonb)'), {'s': json.dumps(snapshot)})
            await db.execute(text("UPDATE hf_model_profile_version SET gateway_alias='mm-eva-sd-2.5'"))
            await db.execute(text('UPDATE hf_stored_file SET width=461,height=100,sha256=:d,byte_size=:n,storage_key=:k'),
                             {'d': digest, 'n': len(raw), 'k': key})
            await db.commit()
            stream, _, mime, status = await AssetService.media(db, self.owner, self.asset_version_id,
                video_model_version=int(self.model_version_id), storage=self.storage)
            self.assertEqual((mime, status), ('image/png', 200))
            self.data = b''.join(stream)
        with Image.open(BytesIO(self.data)) as frame:
            self.assertEqual(frame.size, (461, 300))
            self.assertEqual(frame.getpixel((0, 99)), (0, 0, 0))
            self.assertEqual(frame.getpixel((460, 199)), (255, 0, 0))
        self.assertEqual((await self.worker.run_once())[0]['status'], 'handled')
        self.assertEqual(self.errors, [])
        self.assertIn(self.data, self.requests[0][1])
        with self.storage.open_key(key) as file:
            self.assertEqual(file.read(), raw)

    async def test_unconfirmed_upload_never_submits_generation(self) -> None:
        self.mode = 'unknown'
        result = await self.worker.run_once()
        self.assertEqual(result[0]['status'], 'handler_failed')
        self.assertEqual(self.errors, [])
        self.assertEqual(len(self.requests), 1)
        async with self.sessions() as db:
            self.assertEqual(await db.scalar(text('SELECT state FROM hf_provider_upload')), '3')
            self.assertEqual(await db.scalar(text('SELECT orchestration_state FROM hf_creation_job')), '1')
