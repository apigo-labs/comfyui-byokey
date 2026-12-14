import asyncio
import importlib
import math
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer


ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path(os.environ.get("BYOKEY_SOURCE", str(ROOT)))
package = types.ModuleType("byokey_assets_contract")
package.__path__ = [str(SOURCE)]
sys.modules[package.__name__] = package
nodes = importlib.import_module("byokey_assets_contract.nodes_apigo_assets")

PRO_KEY = "fixture-workspace-pro-key"
PRE_KEY = "fixture-workspace-pre-key"
ASSET_ID = "wma_fixture123"
SIGNED_URL = "https://assets.example.test/platform/api/v1/workspace_asset/deliver?token=a%2Fb%2Bc%3D&other=%252F"
EXPIRY = "2099-01-02T03:04:05Z"


class AssetLinkContract(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.events = []
        self.status = 200
        self.redirect = False
        self.envelope_code = 0
        self.list_data = {
            "items": [
                {"id": ASSET_ID, "name": "picture.png", "media_type": "image", "status": "ready", "secret": "hidden"},
                {"id": "wma_video123", "name": "clip.mp4", "media_type": "video", "status": "ready", "url": "hidden"},
                {"id": "wma_waiting", "name": "waiting.png", "media_type": "image", "status": "processing"},
                {"id": "wma_audio", "name": "sound.mp3", "media_type": "audio", "status": "ready"},
            ],
            "total": 4, "page": 2, "page_size": 20,
        }
        self.link_data = {"url": SIGNED_URL, "expires_at": EXPIRY}
        upstream = web.Application()
        upstream.router.add_get("/stolen", self.stolen)
        upstream.router.add_get("/v1/assets", self.list_assets)
        upstream.router.add_post("/v1/assets/{asset_id}/download-link", self.sign)
        self.upstream = TestServer(upstream)
        await self.upstream.start_server()
        self.key_dir = tempfile.TemporaryDirectory()
        directory = Path(self.key_dir.name)
        (directory / "apigo-openapi.key").write_text(PRO_KEY, encoding="utf-8")
        (directory / "apigo-openapi-pre.key").write_text(PRE_KEY, encoding="utf-8")
        origin = str(self.upstream.make_url("/")).rstrip("/")
        self.patches = [
            patch.object(nodes, "OPENAPI_ORIGINS", {"PRO": origin, "PRE": origin}),
            patch.object(nodes, "APIGO_KEY_DIR", directory),
            patch.object(nodes, "args", types.SimpleNamespace(listen="127.0.0.1", multi_user=False,
                                                             enable_cors_header=None, offline=False)),
        ]
        for item in self.patches:
            item.start()
        routes = web.RouteTableDef()
        nodes.register_routes(routes)
        app = web.Application()
        app.add_routes(routes)
        self.client = TestClient(TestServer(app))
        await self.client.start_server()
        self.origin = str(self.client.make_url("/")).rstrip("/")

    async def asyncTearDown(self):
        await self.client.close()
        await self.upstream.close()
        for item in reversed(self.patches):
            item.stop()
        self.key_dir.cleanup()

    async def record(self, request):
        self.events.append({"method": request.method, "path": request.path,
                            "query": dict(request.query), "auth": request.headers.get("Authorization"),
                            "body": await request.read()})
        if self.redirect:
            raise web.HTTPFound(location=str(self.upstream.make_url("/stolen")))
        if self.status != 200:
            return web.Response(status=self.status, text=f"{PRO_KEY} {PRE_KEY} token=secret")
        return None

    async def stolen(self, request):
        self.events.append({"method": request.method, "path": request.path,
                            "auth": request.headers.get("Authorization")})
        return web.Response()

    async def list_assets(self, request):
        failure = await self.record(request)
        if failure is not None:
            return failure
        return web.json_response({"code": self.envelope_code, "data": self.list_data})

    async def sign(self, request):
        failure = await self.record(request)
        if failure is not None:
            return failure
        return web.json_response({"code": self.envelope_code, "data": self.link_data})

    async def resolve(self, environment="PRO", asset_id=ASSET_ID):
        return await asyncio.to_thread(nodes.BYOKey_ApiGo_AssetLink().resolve, environment, asset_id)

    async def post(self, path, body, origin=None):
        return await self.client.post(path, json=body, headers={"Origin": origin or self.origin})

    async def test_fresh_signed_link_and_environment_key_isolation(self):
        for environment, key, asset in (("PRO", PRO_KEY, ASSET_ID), ("PRE", PRE_KEY, "asset://" + ASSET_ID)):
            for _ in range(2):
                self.assertEqual(await self.resolve(environment, asset), (SIGNED_URL, EXPIRY))
            events = self.events[-2:]
            self.assertEqual([event["method"] for event in events], ["POST", "POST"])
            for event in events:
                self.assertEqual(event["path"], f"/v1/assets/{ASSET_ID}/download-link")
                self.assertEqual(event["auth"], "Bearer " + key)
                self.assertEqual(event["body"], b"")
        self.assertTrue(math.isnan(nodes.BYOKey_ApiGo_AssetLink.IS_CHANGED()))

    async def test_list_filters_and_minimizes_metadata(self):
        response = await self.post("/byokey/apigo/assets/list", {
            "environment": "PRE", "media_type": "", "q": "boat", "page": 2,
        })
        self.assertEqual(response.status, 200, await response.text())
        data = await response.json()
        self.assertEqual(data["items"], [
            {"id": ASSET_ID, "name": "picture.png", "media_type": "image"},
            {"id": "wma_video123", "name": "clip.mp4", "media_type": "video"},
        ])
        self.assertEqual((data["total"], data["page"], data["page_size"]), (4, 2, 20))
        self.assertEqual(self.events, [{"method": "GET", "path": "/v1/assets",
                                       "query": {"page": "2", "page_size": "20", "media_type": "", "q": "boat"},
                                       "auth": "Bearer " + PRE_KEY, "body": b""}])

    async def test_browser_download_link_preserves_query(self):
        response = await self.post("/byokey/apigo/assets/download-link", {
            "environment": "PRO", "asset_id": "asset://" + ASSET_ID,
        })
        self.assertEqual(response.status, 200, await response.text())
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertEqual(await response.json(), {"url": SIGNED_URL, "expires_at": EXPIRY})
        self.assertEqual(self.events[0]["auth"], "Bearer " + PRO_KEY)

    async def test_invalid_inputs_are_rejected_before_upstream(self):
        for environment, asset_id in (("UNKNOWN", ASSET_ID), ("PRO", ""), ("PRO", "../other"),
                                      ("PRO", "asset://../other"), ("PRO", "https://example.test/a")):
            with self.subTest(environment=environment, asset_id=asset_id):
                with self.assertRaises((ValueError, RuntimeError)):
                    await self.resolve(environment, asset_id)
                self.assertEqual(self.events, [])
        for body in ({"environment": "PRO", "media_type": "audio", "q": "", "page": 1},
                     {"environment": "PRO", "media_type": "", "q": "", "page": 0}):
            response = await self.post("/byokey/apigo/assets/list", body)
            self.assertGreaterEqual(response.status, 400)
            self.assertEqual(self.events, [])

    async def test_bad_or_expired_link_response_is_rejected(self):
        invalid = (
            {"url": "http://assets.example.test/a?token=secret", "expires_at": EXPIRY},
            {"url": "https://user:pass@assets.example.test/a", "expires_at": EXPIRY},
            {"url": SIGNED_URL, "expires_at": "2000-01-01T00:00:00Z"},
            {"url": SIGNED_URL, "expires_at": "invalid"},
            {"url": SIGNED_URL, "expires_at": "2099-01-02T03:04:05"},
            {"url": "https://assets.example.test/deliver?token=", "expires_at": EXPIRY},
            {"url": "", "expires_at": EXPIRY},
        )
        for data in invalid:
            with self.subTest(data=data):
                self.link_data = data
                with self.assertRaises((ValueError, RuntimeError)) as error:
                    await self.resolve()
                self.assertNotIn("token=", str(error.exception))

    async def test_invalid_upstream_envelope_and_list_are_errors(self):
        self.envelope_code = 403
        with self.assertRaises((ValueError, RuntimeError)):
            await self.resolve()
        self.envelope_code = 0
        self.list_data = {"items": "not-a-list", "total": 1, "page": 1, "page_size": 20}
        response = await self.post("/byokey/apigo/assets/list", {
            "environment": "PRO", "media_type": "", "q": "", "page": 1,
        })
        self.assertGreaterEqual(response.status, 400)

    async def test_redirect_and_permission_errors_do_not_leak_secrets(self):
        for redirect, status in ((True, 200), (False, 403)):
            with self.subTest(redirect=redirect, status=status):
                self.events.clear()
                self.redirect, self.status = redirect, status
                with self.assertRaises((ValueError, RuntimeError)) as error:
                    await self.resolve()
                message = str(error.exception)
                for secret in (PRO_KEY, PRE_KEY, "token=secret"):
                    self.assertNotIn(secret, message)
                self.assertEqual(len(self.events), 1)
                response = await self.post("/byokey/apigo/assets/download-link", {
                    "environment": "PRO", "asset_id": ASSET_ID,
                })
                self.assertGreaterEqual(response.status, 400)
                body = await response.text()
                for secret in (PRO_KEY, PRE_KEY, "token=secret"):
                    self.assertNotIn(secret, body)

    async def test_missing_workspace_key_never_falls_back_to_inference_key(self):
        directory = Path(self.key_dir.name)
        (directory / "apigo-openapi.key").unlink()
        (directory / "apigo.key").write_text("fixture-inference-key", encoding="utf-8")
        with self.assertRaises((ValueError, RuntimeError, OSError)) as error:
            await self.resolve()
        self.assertNotIn("fixture-inference-key", str(error.exception))
        self.assertEqual(self.events, [])

    async def test_non_local_or_cross_origin_requests_are_rejected(self):
        response = await self.post("/byokey/apigo/assets/list", {
            "environment": "PRO", "media_type": "", "q": "", "page": 1,
        }, origin="https://attacker.example.test")
        self.assertGreaterEqual(response.status, 400)
        self.assertEqual(self.events, [])
        for config in ({"listen": "127.0.0.1,0.0.0.0"}, {"multi_user": True},
                       {"enable_cors_header": "*"}, {"offline": True}):
            with self.subTest(config=config), patch.multiple(nodes.args, **config):
                response = await self.post("/byokey/apigo/assets/list", {
                    "environment": "PRO", "media_type": "", "q": "", "page": 1,
                })
                self.assertGreaterEqual(response.status, 400)
                with self.assertRaises((ValueError, RuntimeError)):
                    await self.resolve()
                self.assertEqual(self.events, [])


if __name__ == "__main__":
    unittest.main()
