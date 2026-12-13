import asyncio
import logging
import math
from uuid import uuid4

import aiohttp
from yarl import URL

from .apigo import (
    APIGO_KEY_DIR,
    APIGO_PRE_ORIGIN,
    APIGO_PRO_ORIGIN,
    APIGO_TASKS_PATH,
    IDEMPOTENCY_KEY,
    callback_url as validate_callback,
    http_parts,
    identifier,
)
from .utils import apigo_bearer_headers, download_video_output, run_async, validate_prompt

_MODELS = {"happywan": 45, "happywan-prime": 45, "wan3.0-video": 30, "wan3.0-video-prime": 30}
_RESOLUTIONS = ["480P", "720P", "1080P"]
_RATIOS = ["16:9", "9:16", "1:1", "4:3", "3:4", "21:9", "adaptive"]
_ACTIONS = ["generate.video", "edit.video"]
_AUDIO = ["default", "on", "off"]
_LOGGER = logging.getLogger(__name__)


def _media(first, last, images, videos, audio):
    frames = [(role, value.strip()) for role, value in (("first_frame", first), ("last_frame", last)) if value.strip()]
    references = [
        (role, line.strip())
        for role, urls in (("reference_image", images), ("reference_video", videos), ("reference_audio", audio))
        for line in urls.splitlines() if line.strip()
    ]
    if frames and references:
        raise ValueError("Use either first/last frames or reference media.")
    media = []
    for role, url in frames or references:
        parts = http_parts(url)
        if parts is None or parts.scheme != "https":
            raise ValueError(f"Use an HTTPS URL without credentials or a fragment for {role}.")
        media.append({"type": role, "url": url})
    return media


def _payload(model, prompt, duration, resolution, ratio, audio, action, media, callback):
    if model not in _MODELS or action not in _ACTIONS:
        raise ValueError("Select a supported ApiGo Aliyun video model and action.")
    if type(duration) is not int or not 2 <= duration <= _MODELS[model]:
        raise ValueError(f"Choose a duration between 2 and {_MODELS[model]} seconds for {model}.")
    if resolution not in _RESOLUTIONS or ratio not in _RATIOS or audio not in _AUDIO:
        raise ValueError("Select a supported resolution, aspect ratio and audio setting.")
    if action == "edit.video" and not any(item["type"] == "reference_video" for item in media):
        raise ValueError("edit.video requires a reference_video URL.")
    inputs = {"prompt": validate_prompt(prompt)}
    if media:
        inputs["media"] = media
    parameters = {"duration": duration, "resolution": resolution, "ratio": ratio}
    if audio != "default":
        parameters["audio"] = audio == "on"
    body = {"model": model, "action": action, "mode": "async", "input": {"input": inputs, "parameters": parameters}}
    if callback:
        body["callback_url"] = validate_callback(callback)
    return body


def _error(message, task_id=None, payload=None, request_id=None):
    error = (payload or {}).get("error")
    error = error if isinstance(error, dict) else {}
    fields = {
        "task_id": task_id or identifier(error.get("task_id")),
        "request_id": identifier((payload or {}).get("request_id")) or request_id,
        "code": identifier(error.get("code")),
    }
    context = " ".join(f"{key}={value}" for key, value in fields.items() if value)
    return RuntimeError(f"ApiGo Aliyun {message} {context}".rstrip())


async def _request(session, url, headers, timeout, *, body=None, task_id=None):
    creating = body is not None
    request_id = None
    try:
        async with session.request(
            "POST" if creating else "GET", url, headers=headers, json=body,
            timeout=aiohttp.ClientTimeout(total=timeout), allow_redirects=False,
        ) as response:
            request_id = identifier(response.headers.get("x-apigo-request-id"))
            if not creating and (response.status in (408, 429) or response.status >= 500):
                return None
            try:
                data = await response.json(content_type=None)
            except ValueError:
                data = None
            if not isinstance(data, dict):
                data = {}
            if not 200 <= response.status < 300:
                raise _error(f"HTTP {response.status}", task_id, data, request_id)
            if not identifier(data.get("task_id")):
                raise _error("invalid task response", task_id, data, request_id)
            if task_id and data["task_id"] != task_id:
                raise _error("query returned a different task", task_id)
            return data
    except (aiohttp.ClientError, asyncio.TimeoutError):
        if creating:
            raise _error("submission outcome unknown", request_id=request_id) from None
        return None


async def _wait(session, endpoint, headers, task_id, task, poll_interval, max_wait):
    clock = asyncio.get_running_loop().time
    deadline = clock() + max_wait
    retrying = False
    while True:
        if task is not None:
            status = task.get("status", "pending")
            if status in ("succeeded", "completed"):
                return task
            if status not in ("accepted", "pending", "queued", "running", "processing", "submitted"):
                raise _error(f"task {identifier(status) or 'invalid status'}", task_id, task)
        if task is not None or retrying:
            await asyncio.sleep(min(poll_interval, max(0, deadline - clock())))
        remaining = deadline - clock()
        if remaining <= 0:
            raise _error("polling timed out. Resume with the same task ID.", task_id)
        task = await _request(session, f"{endpoint}/{task_id}", headers, min(remaining, 30), task_id=task_id)
        retrying = task is None
        if task is not None and not task.get("status"):
            raise _error("missing task status", task_id)


async def _execute(endpoint, headers, body, key, task_id, poll_interval, max_wait):
    async with aiohttp.ClientSession() as session:
        task = None
        if body is not None:
            create_headers = {**headers, "Idempotency-Key": key or uuid4().hex}
            try:
                task = await _request(session, endpoint, create_headers, 300, body=body)
            except RuntimeError as exc:
                hint = "Resume an existing task by ID. For an uncertain submission, retry within 24h with the same inputs and key."
                if not key:
                    hint += f" idempotency_key={create_headers['Idempotency-Key']}"
                raise RuntimeError(f"{exc}. {hint}") from None
            task_id = task["task_id"]
            _LOGGER.info("ApiGo Aliyun task accepted: task_id=%s", task_id)
        final = await _wait(session, endpoint, headers, task_id, task, poll_interval, max_wait)

    result = final.get("result")
    output = result.get("output") if isinstance(result, dict) else None
    url = output.get("video_url") if isinstance(output, dict) else None
    if http_parts(url) is None:
        raise _error("missing or invalid result.output.video_url", task_id)
    try:
        video = await download_video_output(URL(url, encoded=True))
        video.get_dimensions()
    except (aiohttp.ClientError, asyncio.TimeoutError, OSError, RuntimeError, ValueError):
        raise _error("video download or decoding failed", task_id) from None
    usage = final.get("usage")
    served_model = usage.get("served_model") if isinstance(usage, dict) else None
    return video, task_id, served_model if isinstance(served_model, str) else ""


class BYOKey_ApiGo_Wan_Video:
    RETURN_TYPES = ("VIDEO", "STRING", "STRING")
    RETURN_NAMES = ("video", "task_id", "served_model")
    FUNCTION = "execute"
    CATEGORY = "api/byokey/video"
    DESCRIPTION = "Generate or edit HappyWan and Wan 3.0 videos using ApiGo unified media tasks."

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "api_key": ("STRING", {"default": "", "tooltip": "Local key alias @apigo or @apigo-pre, or an ApiGo key."}),
                "base_url": ("STRING", {"default": APIGO_PRO_ORIGIN, "tooltip": "Use https://api-pre.apigo.ai with @apigo-pre."}),
                "model": (list(_MODELS),),
                "prompt": ("STRING", {"default": "", "multiline": True}),
                "duration": ("INT", {"default": 5, "min": 2, "max": 45, "tooltip": "Up to 30s for Wan 3.0 or 45s for HappyWan."}),
                "resolution": (_RESOLUTIONS, {"default": "720P"}),
                "ratio": (_RATIOS, {"default": "16:9"}),
            },
            "optional": {
                "action": (_ACTIONS, {"default": "generate.video", "tooltip": "Editing requires a reference video."}),
                "audio": (_AUDIO, {"default": "default"}),
                "first_frame_url": ("STRING", {"default": "", "tooltip": "HTTPS. Frame inputs cannot be mixed with references."}),
                "last_frame_url": ("STRING", {"default": "", "tooltip": "HTTPS. Frame inputs cannot be mixed with references."}),
                **{
                    f"reference_{kind}_urls": ("STRING", {"default": "", "multiline": True, "tooltip": "One HTTPS URL per line."})
                    for kind in ("image", "video", "audio")
                },
                "callback_url": ("STRING", {"default": "", "tooltip": "Optional HTTPS event endpoint."}),
                "idempotency_key": ("STRING", {"default": "", "tooltip": "Use a unique key per order. Blank generates a new key."}),
                "resume_task_id": ("STRING", {"default": "", "tooltip": "Query and download an existing task without submitting a new one."}),
                "poll_interval": ("INT", {"default": 5, "min": 1, "max": 120}),
                "max_wait": ("INT", {"default": 900, "min": 1, "max": 3600}),
            },
        }

    def execute(self, api_key, base_url, model, prompt, duration=5, resolution="720P", ratio="16:9",
                action="generate.video", audio="default", first_frame_url="", last_frame_url="",
                reference_image_urls="", reference_video_urls="", reference_audio_urls="", callback_url="",
                idempotency_key="", resume_task_id="", poll_interval=5, max_wait=900):
        origin = base_url.strip().rstrip("/")
        parts = http_parts(origin)
        if parts is None or parts.path or "?" in origin:
            raise ValueError("Enter the ApiGo gateway origin without a path or query.")
        if not api_key.strip():
            raise ValueError("Enter an ApiGo key or local key alias.")
        if not all(math.isfinite(value) and value > 0 for value in (poll_interval, max_wait)):
            raise ValueError("Use a positive finite poll interval and timeout.")
        environment = {APIGO_PRO_ORIGIN: "production", APIGO_PRE_ORIGIN: "pre"}.get(origin)
        headers = apigo_bearer_headers(api_key.strip(), environment, APIGO_KEY_DIR)
        body = None
        if resume_task_id:
            if not identifier(resume_task_id):
                raise ValueError("Enter a valid task ID to resume.")
        else:
            if idempotency_key and not IDEMPOTENCY_KEY.fullmatch(idempotency_key):
                raise ValueError("Use 1–128 ASCII letters, digits or -_.: for the idempotency key.")
            media = _media(first_frame_url, last_frame_url, reference_image_urls, reference_video_urls, reference_audio_urls)
            body = _payload(model, prompt, duration, resolution, ratio, audio, action, media, callback_url)
        return run_async(_execute(origin + APIGO_TASKS_PATH, headers, body, idempotency_key,
                                  resume_task_id, poll_interval, max_wait))
