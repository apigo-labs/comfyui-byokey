"""Exercise Kling node contracts over loopback without a paid provider request.

Run with the ComfyUI Python environment and its source directory on PYTHONPATH.
The media server serves one synthetic MP4 frame and receives no API credentials.
"""
import asyncio
import base64
import importlib
from io import BytesIO
import os
from pathlib import Path
import sys
import types
import unittest

import av
import numpy as np
import torch
from aiohttp import web
from aiohttp.test_utils import TestServer
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path(os.environ.get("BYOKEY_SOURCE", str(ROOT)))
package = types.ModuleType("byokey_kling_contract")
package.__path__ = [str(SOURCE)]
sys.modules[package.__name__] = package
nodes = importlib.import_module("byokey_kling_contract.nodes_apigo_kling")


def make_video_fixture():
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
DUMMY_KEY = "regression-only-not-a-real-api-key"
TASK_ID = "fixture-task"
VIDEO_ID = "fixture-video"
SIGNED_PATH = "/media%2Fclip.mp4?signature=a%2Fb%2Bc&token=%252F&space=a%20b"


class KlingRelayContract(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.events = []
        self.status = "succeeded"
        self.unified_data_array = False
        self.create_status = 200
        self.create_code = 0
        self.media_status = 200
        self.pending_queries = 0
        media = web.Application()
        media.router.add_get("/{tail:.*}", self.download)
        self.media = TestServer(media)
        await self.media.start_server()
        api = web.Application()
        api.router.add_post("/v1/media/compat/kling/{operation}/{model}", self.submit)
        api.router.add_get("/v1/media/compat/kling/tasks", self.query)
        api.router.add_post("/v1/media/tasks", self.submit)
        api.router.add_get("/v1/media/tasks/{task_id}", self.query)
        self.api = TestServer(api)
        await self.api.start_server()
        self.origin = str(self.api.make_url("/")).rstrip("/")
        self.base = self.origin + "/v1/media/compat/kling"

    async def asyncTearDown(self):
        await self.api.close()
        await self.media.close()

    async def submit(self, request):
        self.events.append({"method": "POST", "path": request.raw_path,
                            "auth": request.headers.get("Authorization"),
                            "key": request.headers.get("Idempotency-Key"),
                            "body": await request.json()})
        if self.create_status != 200:
            return web.json_response({"code": 1201, "message": "create rejected"}, status=self.create_status)
        if request.path == "/v1/media/tasks":
            return web.json_response({"task_id": TASK_ID, "status": "queued"}, status=202)
        return web.json_response({"code": self.create_code, "message": "succeed",
                                  "data": {"id": TASK_ID, "status": "submitted"}})

    async def query(self, request):
        self.events.append({"method": "GET", "path": request.raw_path,
                            "auth": request.headers.get("Authorization")})
        if request.path.endswith("/tasks"):
            self.assertEqual(request.query.get("task_ids"), TASK_ID)
        status = "processing" if self.pending_queries else self.status
        self.pending_queries = max(0, self.pending_queries - 1)
        output = {"type": "video", "id": VIDEO_ID, "duration": "3.041995",
                  "url": str(self.media.make_url("/")).rstrip("/") + SIGNED_PATH}
        if request.path.endswith("/tasks"):
            task = {"id": TASK_ID, "status": status, "message": "fixture failure", "outputs": [output]}
            return web.json_response({"code": 0, "message": "succeed", "data": [
                {"id": "different-task", "status": "failed"}, task,
            ]})
        data = {"outputs": [output]}
        return web.json_response({"task_id": TASK_ID, "status": status,
                                  "result": {"data": [data] if self.unified_data_array else data}})

    async def download(self, request):
        self.events.append({"method": "MEDIA", "path": request.raw_path,
                            "auth": request.headers.get("Authorization")})
        return web.Response(body=VIDEO if self.media_status == 200 else b"expired",
                            status=self.media_status, content_type="video/mp4")

    async def execute(self, cls, **extra):
        args = {"api_key": DUMMY_KEY, "base_url": self.origin, "model": "kling v4+flash",
                "prompt": "A paper boat", "poll_interval": .001, "max_wait": 2}
        args.update(extra)
        return await asyncio.to_thread(cls().execute, **args)

    def assert_video_result(self, result):
        video, video_id, duration, task_id = result
        self.assertEqual((video_id, duration, task_id), (VIDEO_ID, "3.041995", TASK_ID))
        data = video.get_stream_source().getvalue()
        self.assertEqual(data, VIDEO)
        with av.open(BytesIO(data)) as container:
            frames = list(container.decode(video=0))
        self.assertEqual(len(frames), 1)
        self.assertEqual((frames[0].width, frames[0].height), (16, 16))
        self.assertEqual(self.events[-1], {"method": "MEDIA", "path": SIGNED_PATH, "auth": None})
        self.assertTrue(all(event["auth"] == "Bearer " + DUMMY_KEY for event in self.events[:-1]))

    @staticmethod
    def assert_image_content(item):
        raw = base64.b64decode(item["url"], validate=True)
        with Image.open(BytesIO(raw)) as image:
            assert image.format == "PNG"
            assert image.size == (8, 8)

    async def test_compat_text_alias_settings_and_signed_output(self):
        self.pending_queries = 1
        result = await self.execute(nodes.BYOKey_ApiGo_Kling_Text2Video, base_url=self.base + "/",
                                    duration=5, resolution="1080p", dynamic_range="hdr", aspect_ratio="16:9",
                                    idempotency_key="order-123", external_task_id="external-order")
        self.assert_video_result(result)
        self.assertEqual([e["method"] for e in self.events], ["POST", "GET", "GET", "MEDIA"])
        self.assertEqual(self.events[0]["path"], "/v1/media/compat/kling/text-to-video/kling%20v4%2Bflash")
        self.assertEqual(self.events[0]["key"], "order-123")
        self.assertEqual(self.events[0]["body"], {
            "prompt": "A paper boat",
            "settings": {"duration": 5, "resolution": "1080p", "dynamic_range": "hdr", "aspect_ratio": "16:9"},
            "options": {"external_task_id": "external-order"},
        })

    async def test_unified_text_accepts_object_and_array_result(self):
        for as_array in (False, True):
            with self.subTest(array=as_array):
                self.events.clear()
                self.unified_data_array = as_array
                result = await self.execute(nodes.BYOKey_ApiGo_Kling_Text2Video, base_url=self.base,
                                            protocol="apigo", idempotency_key="unified-order")
                self.assert_video_result(result)
                self.assertEqual(self.events[0]["path"], "/v1/media/tasks")
                self.assertEqual(self.events[0]["key"], "unified-order")
                self.assertEqual(self.events[0]["body"], {
                    "model": "kling v4+flash", "action": "generate.video", "mode": "async",
                    "input": {"contents": [{"type": "prompt", "text": "A paper boat"}],
                              "settings": {"duration": 5}},
                })
                self.assertEqual(self.events[1]["path"], "/v1/media/tasks/" + TASK_ID)

    async def test_callback_url_is_sent_in_each_protocol_for_every_node(self):
        callback = "https://callbacks.example.test/events?token=fixture%2Ftoken"
        frame = torch.zeros((1, 8, 8, 3))
        for cls, inputs in (
            (nodes.BYOKey_ApiGo_Kling_Text2Video, {}),
            (nodes.BYOKey_ApiGo_Kling_Image2Video, {"first_frame": frame}),
            (nodes.BYOKey_ApiGo_Kling_OmniVideo, {}),
        ):
            for protocol in ("kling_compat", "apigo"):
                with self.subTest(node=cls.__name__, protocol=protocol):
                    self.events.clear()
                    options = {}
                    if protocol == "kling_compat" and cls is nodes.BYOKey_ApiGo_Kling_Text2Video:
                        options["external_task_id"] = "external-order"
                    await self.execute(cls, protocol=protocol, callback_url=callback, **inputs, **options)
                    body = self.events[0]["body"]
                    if protocol == "kling_compat":
                        self.assertNotIn("callback_url", body)
                        self.assertEqual(body["options"], {**options, "callback_url": callback})
                    else:
                        self.assertEqual(body["callback_url"], callback)
                        self.assertNotIn("callback_url", body["input"])
                    self.assertEqual([event["method"] for event in self.events], ["POST", "GET", "MEDIA"])

    async def test_empty_callback_is_omitted_and_maximum_length_is_accepted(self):
        for protocol in ("kling_compat", "apigo"):
            for callback in ("", "  "):
                with self.subTest(protocol=protocol, callback=callback):
                    self.events.clear()
                    await self.execute(nodes.BYOKey_ApiGo_Kling_Text2Video, protocol=protocol, callback_url=callback)
                    body = self.events[0]["body"]
                    self.assertNotIn("callback_url", body)
                    self.assertNotIn("options", body)
        prefix = "https://example.test/"
        callback = prefix + "a" * (2048 - len(prefix))
        self.events.clear()
        await self.execute(nodes.BYOKey_ApiGo_Kling_Text2Video, protocol="apigo", callback_url=callback)
        self.assertEqual(self.events[0]["body"]["callback_url"], callback)

    async def test_invalid_callback_is_rejected_before_creation(self):
        invalid = (
            "http://example.test/callback", "HTTPS://example.test/callback",
            "https://user:password@example.test/callback", "https://example.test/callback#fragment",
            "https:///callback", "https://example.test/callback?query=a b",
            "https://example.test/" + "a" * 2048, None,
        )
        for protocol in ("kling_compat", "apigo"):
            for callback in invalid:
                with self.subTest(protocol=protocol, callback_type=type(callback).__name__):
                    self.events.clear()
                    with self.assertRaises(ValueError) as error:
                        await self.execute(nodes.BYOKey_ApiGo_Kling_Text2Video, protocol=protocol, callback_url=callback)
                    self.assertNotIn("password", str(error.exception))
                    self.assertEqual(self.events, [])

    async def test_accepted_task_id_is_logged_before_a_task_failure(self):
        self.status = "failed"
        callback = "https://callbacks.example.test/events?token=fixture%2Ftoken"
        with self.assertLogs(nodes.__name__, level="INFO") as captured:
            with self.assertRaises(RuntimeError) as error:
                await self.execute(nodes.BYOKey_ApiGo_Kling_Text2Video, callback_url=callback)
        self.assertIn("task_id=" + TASK_ID, str(error.exception))
        self.assertEqual(captured.output, [
            f"INFO:{nodes.__name__}:ApiGo Kling task accepted: task_id={TASK_ID}",
        ])
        self.assertNotIn(DUMMY_KEY, captured.output[0])
        self.assertNotIn(callback, captured.output[0])

    async def test_keyframes_on_both_protocols(self):
        frame = torch.zeros((1, 8, 8, 3))
        middle = torch.zeros((2, 8, 8, 3))
        for protocol in ("kling_compat", "apigo"):
            with self.subTest(protocol=protocol):
                self.events.clear()
                result = await self.execute(nodes.BYOKey_ApiGo_Kling_Image2Video, first_frame=frame,
                                            middle_frames=middle, last_frame=frame, protocol=protocol,
                                            resolution="720p", dynamic_range="sdr")
                self.assert_video_result(result)
                body = self.events[0]["body"]
                payload = body["input"] if protocol == "apigo" else body
                self.assertEqual(payload["settings"], {"duration": 5, "resolution": "720p", "dynamic_range": "sdr"})
                self.assertNotIn("aspect_ratio", payload["settings"])
                content = payload["contents"]
                self.assertEqual([item["type"] for item in content],
                                 ["prompt", "first_frame", "middle_frame", "middle_frame", "last_frame"])
                self.assertEqual([content[2]["id"], content[3]["id"]], ["middle1", "middle2"])
                for item in content[1:]:
                    self.assert_image_content(item)

    async def test_omni_references_and_edit_action(self):
        frame = torch.zeros((2, 8, 8, 3))
        for protocol in ("kling_compat", "apigo"):
            with self.subTest(protocol=protocol):
                self.events.clear()
                result = await self.execute(nodes.BYOKey_ApiGo_Kling_OmniVideo, protocol=protocol,
                                            reference_images=frame, reference_video_url="https://example.test/ref.mp4",
                                            base_video_url="https://example.test/source.mp4", resolution="1080p",
                                            dynamic_range="sdr", aspect_ratio="16:9", audio="original")
                self.assert_video_result(result)
                body = self.events[0]["body"]
                if protocol == "apigo":
                    self.assertEqual(body["action"], "edit.video")
                    payload = body["input"]
                else:
                    self.assertTrue(self.events[0]["path"].startswith("/v1/media/compat/kling/omni-video/"))
                    payload = body
                self.assertEqual(payload["settings"], {"duration": 5, "resolution": "1080p", "dynamic_range": "sdr",
                                                       "aspect_ratio": "16:9", "audio": "original"})
                content = payload["contents"]
                self.assertEqual([item["type"] for item in content],
                                 ["prompt", "refer_image", "refer_image", "feature_video", "base_video"])
                self.assertEqual([content[1]["id"], content[2]["id"]], ["image1", "image2"])
                self.assert_image_content(content[1])
                self.assertEqual(content[-1]["url"], "https://example.test/source.mp4")

    async def test_failed_task_and_creation_do_not_create_again(self):
        for protocol in ("kling_compat", "apigo"):
            with self.subTest(protocol=protocol):
                self.events.clear()
                self.status = "failed"
                with self.assertRaisesRegex(RuntimeError, "failed"):
                    await self.execute(nodes.BYOKey_ApiGo_Kling_Text2Video, protocol=protocol)
                self.assertEqual([event["method"] for event in self.events], ["POST", "GET"])
        self.events.clear()
        self.create_status = 503
        with self.assertRaisesRegex(RuntimeError, "503"):
            await self.execute(nodes.BYOKey_ApiGo_Kling_Text2Video)
        self.assertEqual([event["method"] for event in self.events], ["POST"])

    async def test_compat_nonzero_code_and_download_failure_stop(self):
        self.create_code = 1201
        with self.assertRaisesRegex(RuntimeError, "1201"):
            await self.execute(nodes.BYOKey_ApiGo_Kling_Text2Video)
        self.assertEqual([event["method"] for event in self.events], ["POST"])
        self.events.clear()
        self.create_code = 0
        self.media_status = 403
        with self.assertRaises(RuntimeError) as error:
            await self.execute(nodes.BYOKey_ApiGo_Kling_Text2Video)
        self.assertNotIn(DUMMY_KEY, str(error.exception))
        self.assertNotIn("signature=", str(error.exception))
        self.assertEqual([event["method"] for event in self.events], ["POST", "GET", "MEDIA"])

    def test_node_output_contract(self):
        for cls in (nodes.BYOKey_ApiGo_Kling_Text2Video, nodes.BYOKey_ApiGo_Kling_Image2Video,
                    nodes.BYOKey_ApiGo_Kling_OmniVideo):
            with self.subTest(node=cls.__name__):
                self.assertEqual(cls.RETURN_TYPES, ("VIDEO", "STRING", "STRING", "STRING"))
                self.assertEqual(cls.RETURN_NAMES, ("video", "video_id", "duration", "task_id"))
                self.assertEqual(cls.FUNCTION, "execute")
                self.assertEqual(cls.INPUT_TYPES()["optional"]["callback_url"][1]["default"], "")


if __name__ == "__main__":
    unittest.main()
