"""同一引用视频任务的上传、提交、查询和结算，使用回环HTTP与隔离数据库。"""
import importlib.util
import asyncio
import hashlib
import json
import os
import shutil
import subprocess
import unittest
from unittest.mock import AsyncMock, patch
import httpx
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from sqlalchemy import text
from module_higgsfield.service.billing_worker_service import BillingWorker
from module_higgsfield.service.videoplus_poll_handler import VideoPlusPollHandler
from module_higgsfield.service.output_archive_worker import OutputArchiveWorker
from module_higgsfield.service.output_download_service import OutputDownloadService, OutputDownloadPolicy
from tests import test_higgsfield_videoplus_media_resolver as media
from tests.test_higgsfield_output_discovery import crypto
from tests.test_higgsfield_archive_https import certificates


@unittest.skipUnless(os.getenv('HF_RUN_DB_TESTS') == '1', '需要显式启用隔离数据库测试')
class VideoBillingFlowTests(unittest.IsolatedAsyncioTestCase):
    cleanup_schema = media.MediaResolverTests.cleanup_schema
    migrate = media.MediaResolverTests.migrate
    job = media.MediaResolverTests.job
    write_source = media.MediaResolverTests.write_source
    close_server = media.MediaResolverTests.close_server
    respond = media.MediaResolverTests.respond

    async def asyncSetUp(self):
        if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):
            self.skipTest('实际视频归档测试需要ffmpeg和ffprobe')
        await media.MediaResolverTests.asyncSetUp(self)
        for filename in ('20261027_33_generated_outputs.py', '20261027_38_usage_records.py', '20261027_39_billing_facts.py'):
            spec = importlib.util.spec_from_file_location('video_flow',
                Path(__file__).resolve().parents[1] / 'alembic/versions' / filename)
            self.migration = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(self.migration)
            await self.migrate('upgrade')
        self.worker.handlers['poll'] = VideoPlusPollHandler(credential_crypto=self.crypto, output_crypto=crypto())
        root = Path(self.temporary.name)
        video_path = root / 'source.mp4'
        await asyncio.to_thread(subprocess.run, ['ffmpeg', '-nostdin', '-v', 'error', '-f', 'lavfi',
            '-i', 'color=c=blue:s=32x16:r=1', '-t', '1', '-c:v', 'libx264', '-pix_fmt', 'yuv420p',
            str(video_path)], check=True, capture_output=True, timeout=30)
        self.video_bytes = video_path.read_bytes()
        server_context, self.client_context = await asyncio.to_thread(certificates, root)
        self.downloads = []
        self.download_failed = True
        self.media_server = await asyncio.start_server(self.respond_video, '127.0.0.1', 0, ssl=server_context)
        self.addAsyncCleanup(self.close_media_server)
        port = self.media_server.sockets[0].getsockname()[1]
        self.output_url = f'https://localhost:{port}/result.mp4?signature=test-only'
        downloader = OutputDownloadService(self.storage, OutputDownloadPolicy(
            ('localhost',), 100000, allowed_ports=(port,), local_test=True))
        self.archiver = OutputArchiveWorker(self.sessions, 'video-flow-archive', downloader, crypto())

    async def close_media_server(self):
        self.media_server.close()
        await self.media_server.wait_closed()

    async def respond_video(self, reader, writer):
        try:
            self.downloads.append(await reader.readuntil(b'\r\n\r\n'))
            body = b'unavailable' if self.download_failed else self.video_bytes
            status = '503 Service Unavailable' if self.download_failed else '200 OK'
            writer.write(f'HTTP/1.1 {status}\r\nContent-Length: {len(body)}\r\nContent-Type: video/mp4\r\nConnection: close\r\n\r\n'.encode() + body)
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    async def test_reference_upload_submission_poll_and_billing_share_one_task(self):
        await self.check_video_flow(['/v1/assets/upload', '/v1/chat/completions', '/v1/video/tasks/task'])

    async def test_native_seedance_archive_and_total_token_charge(self):
        await self.check_seedance_archive('video/mp4')

    async def test_native_seedance_mov_with_mp4_response_headers(self):
        # 网关地址和响应头仍声称是 MP4，登记时必须以文件内容为准。
        path = Path(self.temporary.name) / 'source.mov'
        await asyncio.to_thread(subprocess.run, ['ffmpeg', '-nostdin', '-v', 'error', '-i',
            str(path.with_suffix('.mp4')), '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=16000',
            '-t', '1', '-c:v', 'copy', '-c:a', 'pcm_s16le', str(path)], check=True, timeout=30)
        self.video_bytes = path.read_bytes()
        await self.check_seedance_archive('video/quicktime')

    async def check_seedance_archive(self, expected_mime):
        self.mode = 'native_video'
        async with self.sessions() as db:
            base = await db.scalar(text('SELECT base_url FROM hf_provider_connection_version LIMIT 1'))
            await db.execute(text("UPDATE hf_model_profile_version SET gateway_alias='mm-eva-sd-2.5'"))
            await db.commit()
        with patch('module_higgsfield.service.gateway_image_test.BASE', base.rstrip('/')):
            await self.check_video_flow(['/v1/assets/upload', '/v1/contents/generations/tasks',
                                         '/v1/contents/generations/get/tasks/task'], expected_mime)

    async def add_sample_asset(self, db, kind, data, width, height, seconds=None):
        digest = hashlib.sha256(data).hexdigest()
        key = 'media/' + digest[:32]
        with self.storage.open_key(key, write=True) as target:
            target.write(data)
        file_id = await db.scalar(text(
            "INSERT INTO hf_stored_file(storage_key,sha256,byte_size,mime_type,width,height,seconds,state,create_time,update_time) "
            "VALUES(:key,:digest,:size,:mime,:width,:height,:seconds,'1',NOW(),NOW()) RETURNING file_id"
        ), dict(key=key, digest=digest, size=len(data), mime={'video': 'video/mp4', 'audio': 'audio/wav', 'image': 'image/png'}[kind],
                width=width, height=height, seconds=seconds))
        asset = await db.scalar(text(
            "INSERT INTO hf_asset(space_id,asset_name,media_type,create_user_id,create_time,update_time) "
            "SELECT space_id,:kind,:kind,:actor,NOW(),NOW() FROM hf_asset_space WHERE project_id=:project RETURNING asset_id"
        ), dict(kind=kind, actor=self.owner.user.user_id, project=self.project_id))
        version = await db.scalar(text(
            "INSERT INTO hf_asset_version(asset_id,version_no,file_id,create_user_id,create_time,update_time) "
            "VALUES(:asset,1,:file,:actor,NOW(),NOW()) RETURNING version_id"
        ), dict(asset=asset, file=file_id, actor=self.owner.user.user_id))
        await db.execute(text('UPDATE hf_asset SET current_version_id=:version WHERE asset_id=:asset'),
                         dict(version=version, asset=asset))
        return str(version)

    async def test_sample_to_both_final_resolutions(self):
        """两条线路分别走真实受理、回环提交和查询、归档预览、关联成片和结算。"""
        from module_higgsfield.entity.vo.generation_input_vo import GenerationInput, VideoReferenceCheck
        from module_higgsfield.service.reference_preparation_service import ReferencePreparationService
        from module_higgsfield.service.generation_accept_service import GenerationAcceptService
        from module_higgsfield.service.output_read_service import OutputReadService
        from module_higgsfield.dao.generation_read_dao import GenerationReadDao

        self.download_failed = False
        self.sample_requests = []
        # 仅本用例提供完整 4K 视频，基础上传夹具的像素上限只够小图。
        self.storage.policy = replace(self.storage.policy, max_pixels=3840 * 2160)
        sizes = {'480p': (854, 480), '1080p': (1920, 1080), '4k': (3840, 2160)}
        clips = {}
        for resolution, (width, height) in sizes.items():
            path = Path(self.temporary.name) / (resolution + '.mp4')
            await asyncio.to_thread(subprocess.run, ['ffmpeg', '-nostdin', '-v', 'error', '-f', 'lavfi',
                '-i', f'color=c=blue:s={width}x{height}:r=1', '-frames:v', '1', '-c:v', 'libx264',
                '-preset', 'ultrafast', '-threads', '2', '-pix_fmt', 'yuv420p', str(path)],
                check=True, capture_output=True, timeout=30)
            clips[resolution] = path.read_bytes()
            if resolution != '480p':
                mov = path.with_suffix('.mov')
                await asyncio.to_thread(subprocess.run, ['ffmpeg', '-nostdin', '-v', 'error', '-i',
                    str(path), '-c:v', 'libx264', '-pix_fmt', 'yuv444p', '-threads', '2', '-preset', 'ultrafast',
                    str(mov)], check=True, capture_output=True, timeout=30)
                clips[resolution + '.mov'] = mov.read_bytes()
        async with self.sessions() as db:
            base = await db.scalar(text('SELECT base_url FROM hf_provider_connection_version LIMIT 1'))
            cap = await db.scalar(text('SELECT capabilities FROM hf_model_profile_version LIMIT 1'))
            from io import BytesIO
            from PIL import Image
            tail = BytesIO()
            Image.new('RGB', (400, 400), 'red').save(tail, 'PNG')
            video = Path(self.temporary.name) / 'reference.mp4'
            await asyncio.to_thread(subprocess.run, ['ffmpeg', '-nostdin', '-v', 'error', '-f', 'lavfi',
                '-i', 'color=c=green:s=854x480:r=24', '-t', '4', '-c:v', 'libx264', '-pix_fmt', 'yuv420p',
                str(video)], check=True, capture_output=True, timeout=30)
            await db.execute(text("UPDATE hf_stored_file SET width=400,height=400 WHERE storage_key=:key"), {'key': self.key})
            tail_version = await self.add_sample_asset(db, 'image', tail.getvalue(), 400, 400)
            video_version = await self.add_sample_asset(db, 'video', video.read_bytes(), 854, 480, 4)
            audio = Path(self.temporary.name) / 'reference.wav'
            await asyncio.to_thread(subprocess.run, ['ffmpeg', '-nostdin', '-v', 'error', '-f', 'lavfi',
                '-i', 'sine=frequency=440:duration=3', str(audio)], check=True, capture_output=True, timeout=30)
            with audio.open('rb') as handle:
                facts = self.storage.verify_file(handle, 'audio/wav')
            self.assertEqual(facts['mime_type'], 'audio/wav')
            audio_version = await self.add_sample_asset(db, 'audio', audio.read_bytes(), None, None, facts['seconds'])
            cap['referenceRules'] = {'maxTotal': 2, 'roles': {
                role: {'mediaTypes': [kind], 'maxCount': 1} for role, kind in
                [('reference_audio', 'audio'), ('first_frame', 'image'), ('last_frame', 'image'), ('reference_video', 'video')]
            }}
            cap['parametersSchema']['properties'].update({
                'output_format': {'type': 'string', 'enum': ['mp4', 'mov']},
                'duration': {'type': 'integer', 'enum': [-1, 4]},
                'ratio': {'type': 'string', 'enum': ['adaptive']},
                'omni_reference_task_type': {'type': 'string', 'enum': ['edit', 'extend']},
                'extend_direction': {'type': 'string', 'enum': ['before', 'after']},
            })
            schema = cap['parametersSchema']
            schema['conditions'] = []
            schema['properties']['resolution']['enum'] = ['480p', '1080p', '4k']
            await db.execute(text('UPDATE hf_model_profile_version SET capabilities=CAST(:cap AS jsonb)'),
                             {'cap': json.dumps(cap)})
            # 基础夹具的旧任务不参与本用例的工作队列。
            await db.execute(text("UPDATE hf_creation_job SET orchestration_state='5',next_action_time=NULL"))
            await db.commit()

        async def complete(payload, key):
            resolution = payload.parameters['resolution']
            is_mov = payload.parameters.get('output_format') == 'mov'
            self.video_bytes = clips[resolution + '.mov' if is_mov else resolution]
            async with self.sessions() as db:
                options = dict(currencies=self.policy.currencies(), missing_budget_policy='reject')
                receipt, replay = await GenerationAcceptService.accept(db, self.owner, payload, key, **options)
                self.assertFalse(replay)
                identity = int(receipt['data']['id'])
                self.assertTrue((await GenerationAcceptService.accept(db, self.owner, payload, key, **options))[1])
            self.assertEqual((await self.worker.run_once())[0]['status'], 'handled')
            async with self.sessions() as db:
                state = await db.scalar(text('SELECT orchestration_state FROM hf_creation_job WHERE job_id=:id'), {'id': identity})
                self.assertEqual(state, '4')
                await db.execute(text('UPDATE hf_creation_job SET next_action_time=clock_timestamp() WHERE job_id=:id'),
                                 {'id': identity})
                await db.commit()
            self.assertEqual((await self.worker.run_once())[0]['status'], 'handled')
            self.assertEqual((await self.archiver.run_once())[0]['status'], 'archived')
            self.assertEqual((await BillingWorker(self.sessions, 'sample-bill').process(identity))['status'], 'handled')
            async with self.sessions() as db:
                output = await db.scalar(text('SELECT output_id FROM hf_generated_output WHERE job_id=:id'), {'id': identity})
                dimensions = (await db.execute(text('SELECT f.width,f.height FROM hf_generated_output o '
                    'JOIN hf_stored_file f ON f.file_id=o.file_id WHERE o.output_id=:id'), {'id': output})).one()
                self.assertEqual(tuple(dimensions), sizes[resolution])
                stream, _, mime, status = await OutputReadService.media(db, self.owner, output, range_header='bytes=0-15', storage=self.storage)
                preview = b''.join([part async for part in stream])
                self.assertEqual((mime, status), ('video/mp4', 206))
                if is_mov:
                    self.assertIn(b'ftyp', preview)
                    stream, _, mime, status = await OutputReadService.media(
                        db, self.owner, output, download=True, storage=self.storage)
                    self.assertEqual((mime, status), ('video/quicktime', 200))
                    self.assertEqual(b''.join([part async for part in stream]), self.video_bytes)
                else:
                    self.assertEqual(preview, self.video_bytes[:16])
                if payload.video_stage == 'sample':
                    stream, _, mime, status = await OutputReadService.media(db, self.owner, output, storage=self.storage)
                    self.assertEqual((mime, status), ('video/mp4', 200))
                    self.assertEqual(b''.join([part async for part in stream]), clips['480p'])
            return str(identity)

        self.worker.handlers['prepare'].media_resolver.policies = None
        # 素材预检和工作器共用隔离测试的凭据与存储。
        self.enterContext(patch('module_higgsfield.service.reference_preparation_service.CredentialCryptoService',
                                return_value=self.crypto))
        self.enterContext(patch('module_higgsfield.service.reference_preparation_service.StorageService',
                                return_value=self.storage))
        transport = httpx.AsyncHTTPTransport
        with patch('module_higgsfield.service.gateway_image_test.BASE', base.rstrip('/')), patch(
            'httpx.AsyncHTTPTransport', side_effect=lambda **kw: transport(verify=self.client_context, **kw)
        ):
            for alias in ('mm-eva-sd-2.5', 'mm-nova-sd-2.5'):
                async with self.sessions() as db:
                    await db.execute(text('UPDATE hf_model_profile_version SET gateway_alias=:alias'), {'alias': alias})
                    await db.commit()
                for method, direction, inputs, prompt in (
                    ('free', None, [], '街灯照亮路面'),
                    ('audio', None, [('reference_audio', audio_version)], '跟随音乐节奏'),
                    ('mixed', None, [('reference_video', video_version), ('reference_audio', audio_version)], '跟随音乐节奏'),
                    ('frames', None, [('first_frame', str(self.asset_version_id)), ('last_frame', tail_version)], '从蓝色过渡到红色'),
                    ('edit', None, [('reference_video', video_version)], '编辑视频 1。'),
                    ('extend', 'after', [('reference_video', video_version)], '向后延长视频 1。'),
                    ('extend', 'before', [('reference_video', video_version)], '向前延长视频 1。'),
                ):
                    key = f'{alias}-{method}'
                    params = {'resolution': '480p', 'ratio': 'adaptive', 'duration': -1 if method == 'edit' else 4}
                    if method in ('edit', 'extend'):
                        params['omni_reference_task_type'] = method
                    if direction:
                        params['extend_direction'] = direction
                        key += '-' + direction
                    sample = GenerationInput(projectId=str(self.project_id), kind='video', modelVersionId=self.model_version_id,
                        videoStage='sample', parameters=params,
                        prompt={'content': [{'content': [{'type': 'text', 'text': prompt if method not in ('edit', 'extend') else '画面逐渐变暖'}]}]},
                        references=[dict(referenceKey=str(i + 1), assetVersionId=version, ordinal=i, mediaRole=role)
                                    for i, (role, version) in enumerate(inputs)])
                    if inputs:
                        check = VideoReferenceCheck(projectId=sample.project_id, modelVersionId=sample.model_version_id,
                            references=sample.references, taskType=params.get('omni_reference_task_type'), extendDirection=direction)
                        await ReferencePreparationService.run(self.engine, self.owner, check, AsyncMock(return_value=False))
                    source = await complete(sample, key + '-sample')
                    self.assertTrue(self.sample_requests[-1]['draft'])
                    self.assertEqual(self.sample_requests[-1]['resolution'], '480p')
                    request = self.sample_requests[-1]
                    self.assertEqual(request['model'], alias)
                    self.assertEqual([item['role'] for item in request['content'][1:]], [role for role, _ in inputs])
                    self.assertEqual(request['ratio'], 'adaptive')
                    self.assertEqual(request['duration'], params['duration'])
                    self.assertIn(prompt, request['content'][0]['text'])
                    ref_id = 'reference-' + str(len(self.sample_requests))
                    # 自由生成覆盖四种组合，其余模式保留旧客户端仅传清晰度的用例。
                    formats = ('mp4', 'mov') if method == 'free' else ('mp4',)
                    specs = {(quality, fmt) for quality in ('1080p', '4k') for fmt in formats}
                    for resolution, fmt in sorted(specs):
                        parameters = {'resolution': resolution}
                        if method == 'free':
                            parameters['output_format'] = fmt
                        final = GenerationInput(projectId=str(self.project_id), kind='video', modelVersionId=self.model_version_id,
                            sourceJobId=source, videoStage='final', parameters=parameters, prompt={}, references=[])
                        await complete(final, f'{key}-{resolution}-{fmt}')
                        self.assertEqual(self.sample_requests[-1], {'model': alias, 'resolution': resolution, 'output_format': fmt,
                            'content': [{'type': 'draft_task', 'draft_task': {'id': ref_id}}]})
                    async with self.sessions() as db:
                        job = await GenerationReadDao.job(db, int(source))
                        finals = await GenerationReadDao.sample_finals(db, job, self.owner.user.user_id)
                        self.assertEqual({(row['resolution'], row['outputFormat']) for row in finals}, specs)
                        self.assertEqual(len(finals), len(specs))
                        self.assertTrue(all(row['assetVersionId'] and not row['inProgress'] for row in finals))
                        await db.execute(text("UPDATE hf_generated_output SET archive_state='3',file_id=NULL WHERE job_id=:job"),
                                         {'job': int(finals[0]['id'])})
                        interrupted = (await GenerationReadDao.sample_finals(db, job, self.owner.user.user_id))[0]
                        self.assertFalse(interrupted['inProgress'])
                        self.assertFalse(interrupted['failed'])
                        self.assertIsNone(interrupted['assetVersionId'])
        self.assertEqual(len(self.sample_requests), 46)
        self.assertEqual(len(self.downloads), 46)
        self.assertEqual(self.errors, [])

    async def check_video_flow(self, paths, expected_mime='video/mp4'):
        identity = self.lease.job_id
        self.assertEqual((await self.worker.run_once())[0]['status'], 'handled')
        async with self.sessions() as db:
            self.assertEqual(await db.scalar(text('SELECT upstream_task_id FROM hf_creation_job')), 'task')
            self.assertEqual(await db.scalar(text('SELECT reserved_amount FROM hf_budget_period')), Decimal('0'))
            await db.execute(text("UPDATE hf_creation_job SET next_action_time=clock_timestamp()-interval '1 second'"))
            await db.commit()
        self.assertEqual((await self.worker.run_once())[0]['status'], 'handled')
        self.assertEqual(self.errors, [])
        self.assertEqual([row[0].split(' ')[1] for row in self.requests],
            paths)
        billing = BillingWorker(self.sessions, 'video-flow-billing')
        self.assertEqual((await billing.process(identity))['status'], 'handled')
        async with self.sessions() as db:
            self.assertEqual(await db.scalar(text('SELECT orchestration_state FROM hf_creation_job')), '5')
            self.assertEqual(await db.scalar(text("SELECT count(*) FROM hf_billing_subject WHERE subject_kind='generation'")), 1)
            self.assertEqual(await db.scalar(text('SELECT count(*) FROM hf_generated_output')), 1)
            # 查询成功只发现输出，不能冒充视频已下载并归档。
            self.assertEqual(await db.scalar(text('SELECT archive_state FROM hf_generated_output')), '0')
            rows = (await db.execute(text('SELECT purpose,currency,amount FROM hf_billing_event ORDER BY purpose'))).all()
            self.assertEqual([tuple(row) for row in rows], [
                ('platform', 'CNY', Decimal('0.000246')), ('procurement', 'USD', Decimal('0.000246'))])
            self.assertEqual((await db.execute(text('SELECT reserved_amount,consumed_amount FROM hf_budget_period'))).one(),
                (Decimal('0'), Decimal('0')))
            before = (await db.execute(text('SELECT to_jsonb(e) FROM hf_budget_ledger_entry e ORDER BY entry_id'))).all()
        self.assertEqual(await self.worker.run_once(), [])
        self.assertEqual((await billing.process(identity))['status'], 'skipped')
        self.assertEqual(len(self.requests), 3)
        async with self.sessions() as db:
            self.assertEqual((await db.execute(text('SELECT to_jsonb(e) FROM hf_budget_ledger_entry e ORDER BY entry_id'))).all(), before)
        transport = httpx.AsyncHTTPTransport
        with patch('httpx.AsyncHTTPTransport', side_effect=lambda **kwargs: transport(verify=self.client_context, **kwargs)):
            self.assertEqual((await self.archiver.run_once())[0]['status'], 'failed')
            async with self.sessions() as db:
                self.assertEqual(await db.scalar(text('SELECT archive_state FROM hf_generated_output')), '3')
                await db.execute(text("UPDATE hf_generated_output SET next_retry_time=clock_timestamp()-interval '1 second'"))
                await db.commit()
            self.download_failed = False
            self.assertEqual((await self.archiver.run_once())[0]['status'], 'archived')
            self.assertEqual(await self.archiver.run_once(), [])
        async with self.sessions() as db:
            row = (await db.execute(text('SELECT f.storage_key,f.sha256,f.width,f.height,f.seconds,f.mime_type '
                'FROM hf_generated_output o JOIN hf_stored_file f ON f.file_id=o.file_id'))).one()
            self.assertEqual((row.width, row.height, row.seconds, row.mime_type), (32, 16, Decimal('1'), expected_mime))
            self.assertEqual(row.sha256, hashlib.sha256(self.video_bytes).hexdigest())
            self.assertEqual((Path(self.temporary.name) / row.storage_key).read_bytes(), self.video_bytes)
            self.assertEqual((await db.execute(text('SELECT to_jsonb(e) FROM hf_budget_ledger_entry e ORDER BY entry_id'))).all(), before)
        self.assertEqual(len(self.downloads), 2)
        self.assertTrue(all(b'Authorization:' not in request for request in self.downloads))
        self.assertEqual(len(self.requests), 3)
        self.assertEqual((await billing.process(identity))['status'], 'skipped')
