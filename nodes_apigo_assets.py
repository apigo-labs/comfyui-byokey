import asyncio
from datetime import datetime, timezone
from ipaddress import ip_address
import re
from urllib.parse import parse_qs

import aiohttp
from aiohttp import web
from comfy.cli_args import args

from .apigo import APIGO_KEY_DIR, http_parts
from .utils import run_async


OPENAPI_ORIGINS = {"PRO": "https://openapi.apigo.ai", "PRE": "https://openapi-pre.apigo.ai"}
_KEY_FILES = {"PRO": "apigo-openapi.key", "PRE": "apigo-openapi-pre.key"}
_ASSET_ID = re.compile(r"wma_[1-9a-z][0-9a-z]{0,12}")
_PAGE_SIZE = 20


class AssetError(RuntimeError):
    def __init__(self, message, status=502):
        super().__init__(message)
        self.status = status


def _local(host):
    if host == "localhost":
        return True
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return False


def _workspace_key(environment):
    if (
        not all(_local(host.strip()) for host in args.listen.split(","))
        or args.multi_user or args.enable_cors_header is not None or getattr(args, "offline", False)
    ):
        raise AssetError("Use a local, single-user ComfyUI server with networking enabled and CORS disabled.", 403)
    if not isinstance(environment, str) or environment not in OPENAPI_ORIGINS:
        raise AssetError("Select PRO or PRE.", 400)
    filename = _KEY_FILES[environment]
    try:
        secret = (APIGO_KEY_DIR / filename).read_text(encoding="ascii").strip()
    except (OSError, UnicodeError):
        secret = ""
    if not re.fullmatch(r"[!-~]+", secret):
        raise AssetError(f"Set the {environment} Workspace OpenAPI Key in ~/.config/comfyui-byokey/{filename}.", 403)
    return secret


async def _request(environment, method, path, params=None):
    headers = {"Authorization": f"Bearer {_workspace_key(environment)}"}
    scope = "assets:read" if method == "GET" else "assets:download"
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as session:
            async with session.request(
                method, OPENAPI_ORIGINS[environment] + path, params=params, headers=headers, allow_redirects=False
            ) as response:
                if response.status != 200:
                    hint = {
                        401: "Check the Workspace OpenAPI Key for this environment.",
                        403: f"Check the {scope} permission on the Workspace OpenAPI Key.",
                        404: "Asset not found in this workspace.",
                        409: "Asset unavailable. Refresh the list.",
                        429: "Too many requests. Try again later.",
                    }.get(response.status, "Unable to access the workspace asset service.")
                    status = response.status if 400 <= response.status < 500 else 502
                    raise AssetError(f"ApiGo OpenAPI HTTP {response.status}. {hint}", status)
                result = await response.json(content_type=None)
    except asyncio.TimeoutError:
        raise AssetError("ApiGo OpenAPI request timed out.") from None
    except (aiohttp.ClientError, ValueError):
        raise AssetError("Could not read the ApiGo OpenAPI response.") from None
    if not isinstance(result, dict) or result.get("code") != 0 or not isinstance(result.get("data"), dict):
        raise AssetError("Unexpected ApiGo OpenAPI response.")
    return result["data"]


async def _list_assets(environment, page, media_type, query):
    if type(page) is not int or page < 1 or media_type not in ("", "image", "video"):
        raise AssetError("Select a valid asset type and page.", 400)
    if not isinstance(query, str) or len(query) > 255:
        raise AssetError("Use a search term of up to 255 characters.", 400)
    params = {"page": page, "page_size": _PAGE_SIZE, "media_type": media_type, "q": query.strip()}
    data = await _request(environment, "GET", "/v1/assets", params)
    if (
        not isinstance(data.get("items"), list) or type(data.get("total")) is not int or data["total"] < 0
        or data.get("page") != page or data.get("page_size") != _PAGE_SIZE
    ):
        raise AssetError("Invalid ApiGo asset list.")
    items = []
    for item in data["items"]:
        if not isinstance(item, dict):
            raise AssetError("Invalid ApiGo asset.")
        if item.get("status") != "ready" or item.get("media_type") not in ("image", "video"):
            continue
        if (
            not isinstance(item.get("id"), str) or not _ASSET_ID.fullmatch(item["id"])
            or not isinstance(item.get("name"), str)
        ):
            raise AssetError("Invalid ApiGo asset metadata.")
        items.append({field: item[field] for field in ("id", "name", "media_type")})
    return {"items": items, "total": data["total"], "page": page, "page_size": _PAGE_SIZE}


async def _download_link(environment, asset_id):
    asset_id = asset_id.strip().removeprefix("asset://") if isinstance(asset_id, str) else ""
    if not _ASSET_ID.fullmatch(asset_id):
        raise AssetError("Select an asset or enter its wma_ ID.", 400)
    data = await _request(environment, "POST", f"/v1/assets/{asset_id}/download-link")
    url, expires_at = data.get("url"), data.get("expires_at")
    parts = http_parts(url)
    if not parts or parts.scheme != "https" or not parse_qs(parts.query).get("token"):
        raise AssetError("Invalid ApiGo asset download link.")
    try:
        expiry = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        raise AssetError("Invalid ApiGo asset link expiration.") from None
    if expiry.tzinfo is None or expiry <= datetime.now(timezone.utc):
        raise AssetError("Expired or invalid ApiGo asset link.")
    return {"url": url, "expires_at": expires_at}


def register_routes(routes):
    @routes.post("/byokey/apigo/assets/list")
    @routes.post("/byokey/apigo/assets/download-link")
    async def assets(request):
        headers = {"Cache-Control": "private, no-store"}
        origin = request.headers.get("Origin")
        parts = http_parts(origin)
        if (
            not _local(request.remote) or not parts or not _local(parts.hostname)
            or origin != f"{request.scheme}://{request.host}"
        ):
            return web.json_response({"error": "Open ComfyUI on this computer."}, status=403, headers=headers)
        try:
            body = await request.json() if request.content_type == "application/json" else None
        except ValueError:
            body = None
        if not isinstance(body, dict):
            return web.json_response({"error": "Expected a JSON object."}, status=400, headers=headers)
        try:
            environment = body.get("environment")
            if request.path.endswith("/list"):
                data = await _list_assets(environment, body.get("page", 1), body.get("media_type", ""), body.get("q", ""))
            else:
                data = await _download_link(environment, body.get("asset_id"))
        except AssetError as error:
            return web.json_response({"error": str(error)}, status=error.status, headers=headers)
        return web.json_response(data, headers=headers)


class BYOKey_ApiGo_AssetLink:
    CATEGORY = "api/byokey/assets"
    SEARCH_ALIASES = ["ApiGo workspace assets", "素材库", "临时下载链接"]
    DESCRIPTION = "Get a temporary image or video URL from the ApiGo workspace. Each run requests a fresh link."
    RETURN_TYPES = ("STRING", "STRING")
    RETURN_NAMES = ("url", "expires_at")
    FUNCTION = "resolve"

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "environment": (list(OPENAPI_ORIGINS),),
            "asset_id": ("STRING", {"default": "", "tooltip": "Browse assets or paste wma_… or asset://wma_…"}),
        }}

    @classmethod
    def IS_CHANGED(cls, **kwargs):
        return float("nan")

    def resolve(self, environment, asset_id):
        link = run_async(_download_link(environment, asset_id))
        return link["url"], link["expires_at"]
