"""Exercise real loopback HTTP without calling a paid generation service.

Run with ComfyUI and its dependencies available on PYTHONPATH. A tiny video is
created in memory; no user video, API key, or remote service is needed.
"""
import asyncio
import base64
import importlib
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

import av
import numpy as np
import torch

from aiohttp import web
from aiohttp.test_utils import TestServer

ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path(os.environ.get('BYOKEY_SOURCE', str(ROOT)))
package = types.ModuleType('byokey_contract')
package.__path__ = [str(SOURCE)]
sys.modules[package.__name__] = package
nodes = importlib.import_module('byokey_contract.nodes_seedance')
utils = importlib.import_module('byokey_contract.utils')


def make_video_fixture():
    """Encode one synthetic frame so native VIDEO output needs no user media."""
    buffer = BytesIO()
    with av.open(buffer, mode="w", format="mp4") as container:
        stream = container.add_stream("mpeg4", rate=24)
        stream.width = stream.height = 16
        stream.pix_fmt = "yuv420p"
        frame = av.VideoFrame.from_ndarray(np.zeros((16, 16, 3), dtype=np.uint8), format="rgb24")
        for packet in stream.encode(frame):
            container.mux(packet)
        for packet in stream.encode():
            container.mux(packet)
    return buffer.getvalue()


VIDEO = make_video_fixture()
DUMMY_KEY = 'regression-only-not-a-real-api-key'


class RelayContract(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.events = []
        self.status = 'succeeded'
        self.media_status = 200
        self.media_suffix = '/video.mp4?signature=ordinary'
        self.video_url = None
        media = web.Application()
        media.router.add_get('/{tail:.*}', self.download)
        self.media = TestServer(media)
        await self.media.start_server()
        api = web.Application()
        api.router.add_post('/v1/media/compat/byteplus' + nodes.TASKS_PATH, self.submit)
        api.router.add_get('/v1/media/compat/byteplus' + nodes.TASKS_PATH + '/mint_fixture', self.query)
        api.router.add_post('/v1/media/tasks', self.submit)
        api.router.add_get('/v1/media/tasks/mint_fixture', self.query)
        self.api = TestServer(api)
        await self.api.start_server()
        self.base = str(self.api.make_url('/v1/media/compat/byteplus'))
        self.origin = str(self.api.make_url('/')).rstrip('/')

    async def asyncTearDown(self):
        await self.api.close()
        await self.media.close()

    async def submit(self, request):
        body = await request.json()
        self.events.append(('POST', request.headers.get('Authorization'), body))
        if request.path == '/v1/media/tasks':
            self.idempotency_key = request.headers.get('Idempotency-Key')
            return web.json_response({'task_id': 'mint_fixture', 'status': 'queued'}, status=202)
        return web.json_response({'id': 'mint_fixture'})

    async def query(self, request):
        self.events.append(('GET', request.headers.get('Authorization'), request.raw_path))
        content = {'video_url': self.video_url or str(self.media.make_url('/')).rstrip('/') + self.media_suffix}
        if request.path.startswith('/v1/media/tasks/'):
            return web.json_response({'task_id': 'mint_fixture', 'status': self.status, 'result': {'content': content}})
        return web.json_response({'id': 'mint_fixture', 'status': self.status, 'content': content})

    async def download(self, request):
        self.events.append(('MEDIA', request.headers.get('Authorization'), request.raw_path))
        return web.Response(body=VIDEO if self.media_status == 200 else b'not allowed', status=self.media_status,
                            content_type='video/mp4')

    async def generate(self, base_url=None):
        body = nodes._build_request_body(nodes.MODEL_IDS['Seedance 2.0'], [{'type': 'text', 'text': 'lighthouse'}],
                                        resolution='720p', ratio='16:9', duration=5, seed=0,
                                        watermark=False, generate_audio=True)
        return await nodes._submit_and_wait(base_url or self.base, {'Authorization': 'Bearer ' + DUMMY_KEY,
                                                       'Content-Type': 'application/json'}, body,
                                            poll_interval=.001, max_wait=1)

    async def test_api_authorization_is_not_sent_to_media(self):
        video = await self.generate()
        self.assertEqual([e[0] for e in self.events], ['POST', 'GET', 'MEDIA'])
        self.assertEqual([e[1] for e in self.events[:2]], ['Bearer ' + DUMMY_KEY] * 2)
        self.assertIsNone(self.events[-1][1])
        body = self.events[0][2]
        self.assertEqual(body['model'], 'dreamina-seedance-2-0-260128')
        self.assertEqual(body['duration'], 5)
        self.assertNotIn('input', body)
        self.assertEqual(video.get_stream_source().getvalue(), VIDEO)

    async def test_signed_media_url_is_preserved(self):
        self.media_suffix = '/media%2Fclip.mp4?signature=a%2Fb%2Bc&token=%252F&space=a%20b'
        with patch.object(nodes, 'APIGO_PRE_BASE_URL', self.base):
            await self.generate()
        self.assertEqual(self.events[-1][2], self.media_suffix)

    async def test_production_origin_uses_compat_routes_and_preserves_signed_media_url(self):
        origin = str(self.api.make_url('/')).rstrip('/')
        self.media_suffix = '/media%2Fclip.mp4?signature=a%2Fb%2Bc'
        with patch.multiple(nodes, APIGO_PRO_ORIGIN=origin, APIGO_PRO_BASE_URL=self.base):
            video = await self.generate(base_url=origin + '/')
        self.assertEqual([event[0] for event in self.events], ['POST', 'GET', 'MEDIA'])
        self.assertEqual(self.events[1][2], '/v1/media/compat/byteplus' + nodes.TASKS_PATH + '/mint_fixture')
        self.assertEqual(self.events[-1], ('MEDIA', None, self.media_suffix))
        self.assertEqual(video.get_stream_source().getvalue(), VIDEO)

    async def test_text_node_on_apigo_unified_protocol(self):
        self.status = 'partially_succeeded'
        self.media_suffix = '/media%2Fclip.mp4?signature=a%2Fb%2Bc'
        with patch.multiple(nodes, APIGO_PRO_ORIGIN=self.origin, APIGO_PRO_BASE_URL=self.base):
            (video,) = await asyncio.to_thread(
                nodes.BYOKey_Seedance2_Text2Video().execute,
                DUMMY_KEY, self.base + '/api/v3', 'Seedance 2.0 Fast', 'lighthouse', '720p', '16:9', 5, True,
                protocol='apigo', poll_interval=.001, max_wait=1,
            )
        auth = 'Bearer ' + DUMMY_KEY
        self.assertEqual(self.events, [
            ('POST', auth, {
                'model': 'dreamina-seedance-2-0-fast-260128', 'action': 'generate.video', 'mode': 'async',
                'input': {'content': [{'type': 'text', 'text': 'lighthouse'}], 'resolution': '720p',
                          'ratio': '16:9', 'duration': 5, 'generate_audio': True, 'seed': 0, 'watermark': False},
            }),
            ('GET', auth, '/v1/media/tasks/mint_fixture'),
            ('MEDIA', None, self.media_suffix),
        ])
        self.assertRegex(self.idempotency_key, r'^[0-9a-f]{32}$')
        self.assertEqual(video.get_stream_source().getvalue(), VIDEO)

    async def test_first_and_last_frames_on_both_protocols(self):
        frame = torch.zeros((1, 8, 8, 3))
        for protocol in ('seedance_native', 'apigo'):
            with self.subTest(protocol=protocol):
                self.events.clear()
                with patch.multiple(nodes, APIGO_PRE_ORIGIN=self.origin, APIGO_PRE_BASE_URL=self.base):
                    (video,) = await asyncio.to_thread(
                        nodes.BYOKey_Seedance2_Image2Video().execute,
                        DUMMY_KEY, self.origin, 'Seedance 2.5', 'lighthouse', frame, '720p', '16:9', 5, False,
                        last_frame=frame, protocol=protocol, poll_interval=.001, max_wait=1,
                    )
                payload = self.events[0][2]
                self.assertEqual(payload['model'], 'dreamina-seedance-2-5-260628')
                content = (payload['input'] if protocol == 'apigo' else payload)['content']
                self.assertEqual([item['role'] for item in content[1:]], ['first_frame', 'last_frame'])
                self.assertTrue(content[1]['image_url']['url'].startswith('data:image/png;base64,'))
                self.assertEqual(video.get_stream_source().getvalue(), VIDEO)
                self.assertIsNone(self.events[-1][1])

    async def test_apigo_native_rejects_fast_before_submit(self):
        with patch.multiple(nodes, APIGO_PRO_ORIGIN=self.origin, APIGO_PRO_BASE_URL=self.base):
            with self.assertRaisesRegex(ValueError, '2.0 Fast'):
                await asyncio.to_thread(
                    nodes.BYOKey_Seedance2_Text2Video().execute,
                    DUMMY_KEY, self.origin, 'Seedance 2.0 Fast', 'lighthouse', '720p', '16:9', 5, False,
                )
        self.assertEqual(self.events, [])

    async def test_other_relays_can_still_return_data_video(self):
        self.video_url = 'data:video/mp4;base64,' + base64.b64encode(VIDEO).decode()
        video = await self.generate()
        self.assertEqual([e[0] for e in self.events], ['POST', 'GET'])
        self.assertEqual(video.get_stream_source().getvalue(), VIDEO)

    async def test_expired_task_stops_after_one_query(self):
        self.status = 'expired'
        with self.assertRaisesRegex(RuntimeError, 'expired'):
            await self.generate()
        self.assertEqual([e[0] for e in self.events], ['POST', 'GET'])

    async def test_download_error_omits_signed_url(self):
        self.media_status = 403
        self.media_suffix = '/video.mp4?signature=secret-fixture-signature'
        with self.assertRaises(RuntimeError) as error:
            await self.generate()
        self.assertIn('403', str(error.exception))
        self.assertNotIn('secret-fixture-signature', str(error.exception))
        self.assertNotIn(DUMMY_KEY, str(error.exception))

    async def test_other_string_urls_and_data_uris_keep_working(self):
        plain = str(self.media.make_url('/')).rstrip('/') + '/video file.mp4?name=中文'
        self.assertEqual(await utils.download_bytes(plain), VIDEO)
        self.assertIn('/video%20file.mp4?', self.events[-1][2])
        self.assertEqual(await utils.download_bytes('data:application/octet-stream;base64,' + base64.b64encode(b'bytes').decode()), b'bytes')


class LocalKeyReference(unittest.TestCase):
    def test_references_use_separate_keys_for_exact_environment_bases(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(nodes, 'APIGO_KEY_DIR', Path(directory)):
            (Path(directory) / 'apigo.key').write_text(DUMMY_KEY + '-production')
            (Path(directory) / 'apigo-pre.key').write_text(DUMMY_KEY + '-pre')
            for alias, base, suffix in [
                ('@apigo', 'https://api.apigo.ai', '-production'),
                ('@apigo', 'https://api.apigo.ai/v1/media/compat/byteplus/', '-production'),
                ('@apigo', 'https://api.apigo.ai/v1/media/compat/byteplus/api/v3', '-production'),
                ('@apigo-pre', 'https://api-pre.apigo.ai', '-pre'),
                ('@apigo-pre', 'https://api-pre.apigo.ai/v1/media/compat/byteplus', '-pre'),
            ]:
                with self.subTest(alias=alias, base=base):
                    headers = nodes._auth_headers(alias, base)
                    self.assertEqual(headers['Authorization'], 'Bearer ' + DUMMY_KEY + suffix)
            with patch.object(Path, 'read_text', side_effect=AssertionError('must not read local key')):
                for alias, base in [
                    ('@apigo', 'https://api-pre.apigo.ai/v1/media/compat/byteplus'),
                    ('@apigo-pre', 'https://api.apigo.ai'),
                    ('@apigo', 'https://api.apigo.ai.evil.invalid'),
                    ('@apigo', 'https://api.apigo.ai?redirect=1'),
                    ('@apigo-pre', 'https://example.invalid'),
                ]:
                    with self.subTest(alias=alias, base=base), self.assertRaises(ValueError):
                        nodes._auth_headers(alias, base)

    def test_missing_or_empty_key_fails_without_credentials(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(nodes, 'APIGO_KEY_DIR', Path(directory)):
            for alias, base, filename in [
                ('@apigo', 'https://api.apigo.ai', 'apigo.key'),
                ('@apigo-pre', 'https://api-pre.apigo.ai/v1/media/compat/byteplus', 'apigo-pre.key'),
            ]:
                with self.subTest(alias=alias):
                    with self.assertRaisesRegex(ValueError, alias):
                        nodes._auth_headers(alias, base)
                    (Path(directory) / filename).touch()
                    with self.assertRaisesRegex(ValueError, alias):
                        nodes._auth_headers(alias, base)


if __name__ == '__main__':
    unittest.main()
