import asyncio
import importlib
from io import BytesIO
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
SOURCE = Path(os.environ.get("BYOKEY_SOURCE", str(ROOT)))
package = types.ModuleType("byokey_wan_contract")
package.__path__ = [str(SOURCE)]
sys.modules[package.__name__] = package
nodes = importlib.import_module("byokey_wan_contract.nodes_apigo_wan")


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
TASK_ID = "wan-fixture-task"
SERVED_MODEL = "aliyun/wan-fixture"
SIGNED_PATH = "/media%2Fclip.mp4?signature=a%2Fb%2Bc&token=%252F&space=a%20b"
MODELS = ("happywan", "happywan-prime", "wan3.0-video", "wan3.0-video-prime")


class WanRelayContract(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.events = []
        self.status = "succeeded"
        self.create_status = 202
        self.create_task_id = TASK_ID
        self.query_task_id = TASK_ID
        self.query_statuses = []
        self.video_url = None
        self.include_video = True
        self.served_model = SERVED_MODEL
        self.media_status = 200
        media = web.Application()
        media.router.add_get("/{tail:.*}", self.download)
        self.media = TestServer(media)
        await self.media.start_server()
        api = web.Application()
        api.router.add_post("/v1/media/tasks", self.submit)
        api.router.add_get("/v1/media/tasks/{task_id}", self.query)
        self.api = TestServer(api)
        await self.api.start_server()
        self.origin = str(self.api.make_url("/")).rstrip("/")

    async def asyncTearDown(self):
        await self.api.close()
        await self.media.close()

    async def submit(self, request):
        self.events.append({"method": "POST", "path": request.raw_path,
                            "auth": request.headers.get("Authorization"),
                            "key": request.headers.get("Idempotency-Key"),
                            "body": await request.json()})
        if self.create_status == 502:
            return web.Response(status=502, text="bad gateway", headers={"x-apigo-request-id": "request-502"})
        if self.create_status == 0:
            request.transport.close()
            return web.Response()
        if self.create_status >= 400:
            return web.json_response({"error": {"code": "create_error", "task_id": TASK_ID}},
                                     status=self.create_status)
        return web.json_response({"task_id": self.create_task_id, "status": "queued"}, status=self.create_status)

    async def query(self, request):
        self.events.append({"method": "GET", "path": request.raw_path,
                            "auth": request.headers.get("Authorization"),
                            "key": request.headers.get("Idempotency-Key")})
        status_code = self.query_statuses.pop(0) if self.query_statuses else 200
        if status_code != 200:
            return web.json_response({"error": {"code": "query_error"}}, status=status_code)
        output = {}
        if self.include_video:
            output["video_url"] = self.video_url or str(self.media.make_url("/")).rstrip("/") + SIGNED_PATH
        response = {"task_id": self.query_task_id, "status": self.status, "result": {"output": output}}
        if self.served_model is not None:
            response["usage"] = {"served_model": self.served_model}
        return web.json_response(response)

    async def download(self, request):
        self.events.append({"method": "MEDIA", "path": request.raw_path,
                            "auth": request.headers.get("Authorization")})
        return web.Response(body=VIDEO if self.media_status == 200 else b"expired",
                            status=self.media_status, content_type="video/mp4")

    async def execute(self, **extra):
        args = {"api_key": DUMMY_KEY, "base_url": self.origin, "model": MODELS[0],
                "prompt": "A paper boat", "poll_interval": .001, "max_wait": 3}
        args.update(extra)
        return await asyncio.to_thread(nodes.BYOKey_ApiGo_Wan_Video().execute, **args)

    def assert_video_result(self, result, served_model=SERVED_MODEL, api_key=DUMMY_KEY):
        video, task_id, actual_model = result
        self.assertEqual((task_id, actual_model), (TASK_ID, served_model))
        data = video.get_stream_source().getvalue()
        self.assertEqual(data, VIDEO)
        with av.open(BytesIO(data)) as container:
            frames = list(container.decode(video=0))
        self.assertEqual(len(frames), 1)
        self.assertEqual((frames[0].width, frames[0].height), (16, 16))
        self.assertEqual(self.events[-1], {"method": "MEDIA", "path": SIGNED_PATH, "auth": None})
        self.assertTrue(all(event["auth"] == "Bearer " + api_key for event in self.events[:-1]))

    async def test_four_models_create_exact_request_and_decode_signed_video(self):
        for model in MODELS:
            with self.subTest(model=model):
                self.events.clear()
                result = await self.execute(model=model, idempotency_key="order-123",
                                            callback_url="https://callbacks.example.test/done?sig=a%2Fb")
                self.assert_video_result(result)
                self.assertEqual([event["method"] for event in self.events], ["POST", "GET", "MEDIA"])
                self.assertEqual(self.events[0], {
                    "method": "POST", "path": "/v1/media/tasks", "auth": "Bearer " + DUMMY_KEY,
                    "key": "order-123", "body": {
                        "model": model, "action": "generate.video", "mode": "async",
                        "input": {"input": {"prompt": "A paper boat"},
                                  "parameters": {"duration": 5, "resolution": "720P", "ratio": "16:9"}},
                        "callback_url": "https://callbacks.example.test/done?sig=a%2Fb",
                    },
                })
                self.assertEqual(self.events[1], {"method": "GET", "path": "/v1/media/tasks/" + TASK_ID,
                                                  "auth": "Bearer " + DUMMY_KEY, "key": None})

    async def test_keyframes_references_edit_and_audio_parameters(self):
        first = "https://assets.example.test/first.png?sig=a%2Fb"
        last = "https://assets.example.test/last.png"
        await self.execute(first_frame_url=first, last_frame_url=last, audio="off")
        self.assertEqual(self.events[0]["body"]["input"], {
            "input": {"prompt": "A paper boat", "media": [
                {"type": "first_frame", "url": first}, {"type": "last_frame", "url": last},
            ]},
            "parameters": {"duration": 5, "resolution": "720P", "ratio": "16:9", "audio": False},
        })
        self.events.clear()
        await self.execute(action="edit.video", duration=7, resolution="1080P", ratio="9:16", audio="on",
                           reference_image_urls=" https://assets.example.test/one.png \nhttps://assets.example.test/two.png\n",
                           reference_video_urls="https://assets.example.test/source.mp4",
                           reference_audio_urls="https://assets.example.test/sound.wav")
        self.assertEqual(self.events[0]["body"]["action"], "edit.video")
        self.assertEqual(self.events[0]["body"]["input"], {
            "input": {"prompt": "A paper boat", "media": [
                {"type": "reference_image", "url": "https://assets.example.test/one.png"},
                {"type": "reference_image", "url": "https://assets.example.test/two.png"},
                {"type": "reference_video", "url": "https://assets.example.test/source.mp4"},
                {"type": "reference_audio", "url": "https://assets.example.test/sound.wav"},
            ]},
            "parameters": {"duration": 7, "resolution": "1080P", "ratio": "9:16", "audio": True},
        })

    async def test_default_idempotency_keys_are_generated_per_creation(self):
        keys = []
        for _ in range(2):
            self.events.clear()
            await self.execute()
            key = self.events[0]["key"]
            self.assertTrue(isinstance(key, str) and key)
            keys.append(key)
            self.assertNotIn("callback_url", self.events[0]["body"])
        self.assertNotEqual(keys[0], keys[1])

    async def test_uncertain_submission_can_be_recovered_without_automatic_post_retry(self):
        for status in (0, 502):
            for key in ("", "private-user-key"):
                with self.subTest(status=status, automatic=not key):
                    self.events.clear()
                    self.create_status = status
                    with self.assertRaises(RuntimeError) as error:
                        await self.execute(idempotency_key=key)
                    self.assertEqual([event["method"] for event in self.events], ["POST"])
                    message = str(error.exception)
                    self.assertNotIn(DUMMY_KEY, message)
                    if key:
                        self.assertNotIn(key, message)
                    else:
                        self.assertIn("idempotency_key=" + self.events[0]["key"], message)
                    if status == 502:
                        self.assertIn("request_id=request-502", message)

    async def test_invalid_inputs_do_not_create_tasks(self):
        invalid = (
            {"prompt": "  "},
            {"action": "edit.video"},
            {"action": "unknown"},
            {"model": "wan2.6-t2v"},
            {"model": "wan3.0-video-prime", "duration": 31},
            {"model": "happywan", "duration": 46},
            {"duration": 1},
            {"first_frame_url": "https://assets.example.test/a.png",
             "reference_image_urls": "https://assets.example.test/b.png"},
            {"action": "edit.video", "last_frame_url": "https://assets.example.test/a.png",
             "reference_video_urls": "https://assets.example.test/source.mp4"},
            {"first_frame_url": "http://assets.example.test/a.png"},
            {"reference_video_urls": "https://assets.example.test/a.mp4\nhttp://assets.example.test/b.mp4"},
            {"reference_audio_urls": "https://user:password@assets.example.test/sound.wav"},
            {"callback_url": "http://callbacks.example.test/done"},
            {"idempotency_key": "bad\nheader"},
            {"poll_interval": 0},
            {"max_wait": 0},
            {"resume_task_id": "../other", "prompt": ""},
        )
        for kwargs in invalid:
            with self.subTest(fields=tuple(kwargs)):
                with self.assertRaises(ValueError):
                    await self.execute(**kwargs)
                self.assertEqual(self.events, [])

    async def test_resume_skips_creation_and_allows_empty_prompt_and_missing_usage(self):
        self.served_model = None
        result = await self.execute(prompt="", resume_task_id=TASK_ID)
        self.assert_video_result(result, served_model="")
        self.assertEqual([event["method"] for event in self.events], ["GET", "MEDIA"])
        self.assertEqual(self.events[0]["path"], "/v1/media/tasks/" + TASK_ID)

    async def test_conflict_exposes_task_id_and_resume_does_not_resubmit(self):
        self.create_status = 409
        with self.assertRaises(RuntimeError) as error:
            await self.execute(idempotency_key="same-order")
        self.assertIn(TASK_ID, str(error.exception))
        self.assertNotIn(DUMMY_KEY, str(error.exception))
        self.assertEqual([event["method"] for event in self.events], ["POST"])
        self.events.clear()
        result = await self.execute(prompt="", resume_task_id=TASK_ID)
        self.assert_video_result(result)
        self.assertEqual([event["method"] for event in self.events], ["GET", "MEDIA"])

    async def test_task_failures_and_creation_errors_stop_without_resubmission(self):
        for status in ("failed", "partially_succeeded"):
            with self.subTest(status=status):
                self.events.clear()
                self.status = status
                with self.assertRaises(RuntimeError) as error:
                    await self.execute()
                self.assertIn(TASK_ID, str(error.exception))
                self.assertEqual([event["method"] for event in self.events], ["POST", "GET"])
        self.events.clear()
        self.create_status = 503
        with self.assertRaises(RuntimeError):
            await self.execute()
        self.assertEqual([event["method"] for event in self.events], ["POST"])

    async def test_only_transient_query_http_errors_are_retried(self):
        for status_code in (408, 429, 500, 503):
            with self.subTest(status_code=status_code):
                self.events.clear()
                self.query_statuses = [status_code]
                result = await self.execute(max_wait=5)
                self.assert_video_result(result)
                self.assertEqual([event["method"] for event in self.events], ["POST", "GET", "GET", "MEDIA"])
        self.events.clear()
        self.query_statuses = [400]
        with self.assertRaises(RuntimeError):
            await self.execute()
        self.assertEqual([event["method"] for event in self.events], ["POST", "GET"])

    async def test_timeout_preserves_task_id(self):
        for transient_errors in (False, True):
            with self.subTest(transient_errors=transient_errors):
                self.events.clear()
                self.status = "processing"
                self.query_statuses = [503] * 1000 if transient_errors else []
                with self.assertRaises(RuntimeError) as error:
                    await self.execute(poll_interval=.01, max_wait=.05)
                self.assertIn(TASK_ID, str(error.exception))
                self.assertEqual(self.events[0]["method"], "POST")
                self.assertTrue(all(event["method"] == "GET" for event in self.events[1:]))

    async def test_bad_task_ids_and_missing_video_are_rejected(self):
        self.create_task_id = "../escape"
        with self.assertRaises(RuntimeError):
            await self.execute()
        self.assertEqual([event["method"] for event in self.events], ["POST"])
        self.events.clear()
        self.create_task_id = TASK_ID
        self.query_task_id = "different-task"
        with self.assertRaises(RuntimeError):
            await self.execute()
        self.assertEqual([event["method"] for event in self.events], ["POST", "GET"])
        self.events.clear()
        self.query_task_id = TASK_ID
        self.include_video = False
        with self.assertRaises(RuntimeError):
            await self.execute()
        self.assertEqual([event["method"] for event in self.events], ["POST", "GET"])

    async def test_download_failure_does_not_disclose_key_or_signature(self):
        self.media_status = 403
        with self.assertRaises(RuntimeError) as error:
            await self.execute()
        self.assertNotIn(DUMMY_KEY, str(error.exception))
        self.assertNotIn("signature=", str(error.exception))
        self.assertEqual([event["method"] for event in self.events], ["POST", "GET", "MEDIA"])
        self.assertIsNone(self.events[-1]["auth"])

    async def test_local_aliases_are_bound_to_the_matching_environment(self):
        other_origin = "http://127.0.0.1:1"
        with tempfile.TemporaryDirectory() as directory, patch.object(nodes, "APIGO_KEY_DIR", Path(directory)):
            for alias, filename, environment in (("@apigo", "apigo.key", "production"),
                                                 ("@apigo-pre", "apigo-pre.key", "pre")):
                with self.subTest(alias=alias):
                    key = DUMMY_KEY + "-" + environment
                    (Path(directory) / filename).write_text(key, encoding="utf-8")
                    origins = {"APIGO_PRO_ORIGIN": self.origin if environment == "production" else other_origin,
                               "APIGO_PRE_ORIGIN": self.origin if environment == "pre" else other_origin}
                    self.events.clear()
                    with patch.multiple(nodes, **origins):
                        result = await self.execute(api_key=alias)
                    self.assert_video_result(result, api_key=key)
                    self.events.clear()
                    swapped = {name: other_origin if value == self.origin else self.origin
                               for name, value in origins.items()}
                    with patch.multiple(nodes, **swapped), patch.object(Path, "read_text", side_effect=AssertionError("key read")):
                        with self.assertRaises(ValueError):
                            await self.execute(api_key=alias)
                    self.assertEqual(self.events, [])

    def test_node_contract(self):
        cls = nodes.BYOKey_ApiGo_Wan_Video
        self.assertEqual(cls.RETURN_TYPES, ("VIDEO", "STRING", "STRING"))
        self.assertEqual(cls.RETURN_NAMES, ("video", "task_id", "served_model"))
        self.assertEqual(cls.FUNCTION, "execute")
        self.assertEqual(tuple(cls.INPUT_TYPES()["required"]["model"][0]), MODELS)


if __name__ == "__main__":
    unittest.main()
