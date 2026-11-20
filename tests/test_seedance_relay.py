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
        self.api = TestServer(api)
        await self.api.start_server()
        self.base = str(self.api.make_url('/v1/media/compat/byteplus'))

    async def asyncTearDown(self):
        await self.api.close()
        await self.media.close()

    async def submit(self, request):
        body = await request.json()
        self.events.append(('POST', request.headers.get('Authorization'), body))
        return web.json_response({'id': 'mint_fixture'})

    async def query(self, request):
        self.events.append(('GET', request.headers.get('Authorization'), request.raw_path))
        return web.json_response({'id': 'mint_fixture', 'status': self.status,
                                  'content': {'video_url': self.video_url or str(self.media.make_url('/')).rstrip('/') + self.media_suffix}})

    async def download(self, request):
        self.events.append(('MEDIA', request.headers.get('Authorization'), request.raw_path))
        return web.Response(body=VIDEO if self.media_status == 200 else b'not allowed', status=self.media_status,
                            content_type='video/mp4')

    async def generate(self):
        body = nodes._build_request_body(nodes.MODEL_IDS['Seedance 2.0'], [{'type': 'text', 'text': 'lighthouse'}],
                                        resolution='720p', ratio='16:9', duration=5, seed=0,
                                        watermark=False, generate_audio=True)
        return await nodes._submit_and_wait(self.base, {'Authorization': 'Bearer ' + DUMMY_KEY,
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
        with patch.object(nodes, 'APIGO_BASE_URL', self.base):
            await self.generate()
        self.assertEqual(self.events[-1][2], self.media_suffix)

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
    def test_reference_is_bound_to_exact_pre_base(self):
        with tempfile.TemporaryDirectory() as directory:
            key_file = Path(directory) / 'key'
            key_file.write_text(DUMMY_KEY)
            key_file.chmod(0o600)
            with patch.object(nodes, 'APIGO_KEY_FILE', key_file):
                headers = nodes._auth_headers('@apigo-pre', 'https://api-pre.apigo.ai/v1/media/compat/byteplus')
                self.assertEqual(headers['Authorization'], 'Bearer ' + DUMMY_KEY)
                with patch.object(Path, 'read_text', side_effect=AssertionError('must not read local key')):
                    for base in ['https://example.invalid', 'https://api-pre.apigo.ai.evil.invalid/v1/media/compat/byteplus',
                                 'https://api-pre.apigo.ai/v1/media/compat/byteplus?redirect=1']:
                        with self.assertRaises(ValueError):
                            nodes._auth_headers('@apigo-pre', base)

    def test_missing_or_empty_key_fails_without_credentials(self):
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / 'missing'
            with patch.object(nodes, 'APIGO_KEY_FILE', file):
                for exists in [False, True]:
                    if exists:
                        file.write_text('')
                    with self.assertRaises(ValueError) as error:
                        nodes._auth_headers('@apigo-pre', 'https://api-pre.apigo.ai/v1/media/compat/byteplus')
                    self.assertNotIn(DUMMY_KEY, str(error.exception))


if __name__ == '__main__':
    unittest.main()
