"""Kling video nodes for the ApiGo Media Tasks and Kling compatibility APIs."""

import asyncio
import logging
import math
import re
from pathlib import Path
from urllib.parse import quote, urlsplit
from uuid import uuid4

import aiohttp
from yarl import URL

from .utils import (
    apigo_bearer_headers,
    download_video_output,
    run_async,
    tensor_to_base64,
    validate_prompt,
)

APIGO_PRO_ORIGIN = "https://api.apigo.ai"
APIGO_PRE_ORIGIN = "https://api-pre.apigo.ai"
APIGO_KEY_DIR = Path.home() / ".config" / "comfyui-byokey"
APIGO_TASKS_PATH = "/v1/media/tasks"
KLING_COMPAT_PREFIX = "/v1/media/compat/kling"
KLING_COMPAT = "kling_compat"
UNIFIED = "apigo"

_IDEMPOTENCY_KEY = re.compile(r"[A-Za-z0-9_.:-]{1,128}")
_SAFE_IDENTIFIER = re.compile(r"[A-Za-z0-9_.:-]{1,256}")
_PENDING_STATES = {"accepted", "pending", "queued", "running", "submitted", "processing"}
_SUCCEEDED_STATES = {"succeeded", "partially_succeeded"}
_FAILED_STATES = {"failed", "cancelled", "expired"}
_LOGGER = logging.getLogger(__name__)


def _http_parts(value):
    if not isinstance(value, str) or any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in value):
        return None
    try:
        parts = urlsplit(value)
        parts.port
    except ValueError:
        return None
    if (
        parts.scheme in ("https", "http")
        and parts.hostname
        and parts.username is None
        and parts.password is None
        and "#" not in value
        and "\\" not in parts.netloc
    ):
        return parts
    return None


def _origin(base_url):
    base = (base_url.strip() or APIGO_PRO_ORIGIN).rstrip("/")
    parts = _http_parts(base)
    if parts is None or "?" in base or parts.path not in ("", KLING_COMPAT_PREFIX):
        raise ValueError("Use an HTTP(S) ApiGo gateway origin or its Kling compatibility base URL.")
    return base.removesuffix(KLING_COMPAT_PREFIX)


def _callback_url(value):
    if not isinstance(value, str):
        raise ValueError("The callback URL must be a string.")
    value = value.strip()
    if not value:
        return ""
    parts = _http_parts(value)
    if len(value) > 2048 or not value.startswith("https://") or parts is None or parts.scheme != "https":
        raise ValueError("Use an HTTPS callback URL of up to 2048 characters without credentials or a fragment.")
    return value


def _model_alias(model):
    alias = model.strip()
    if (
        not 1 <= len(alias) <= 256
        or alias in (".", "..")
        or any(char in "/\\" or ord(char) < 32 or ord(char) == 127 for char in alias)
    ):
        raise ValueError("Enter an ApiGo public model alias of up to 256 characters without slashes.")
    return alias


def _settings(duration, resolution, dynamic_range, *, aspect_ratio="", audio="default"):
    if type(duration) is not int or duration < 1:
        raise ValueError("Duration must be a positive number of whole seconds.")
    if dynamic_range not in ("default", "sdr", "hdr"):
        raise ValueError("Choose default, sdr, or hdr for dynamic range.")
    if audio not in ("default", "native", "original"):
        raise ValueError("Choose default, native, or original for audio.")

    settings = {"duration": duration}
    if resolution.strip():
        settings["resolution"] = resolution.strip()
    if dynamic_range != "default":
        settings["dynamic_range"] = dynamic_range
    if aspect_ratio.strip():
        settings["aspect_ratio"] = aspect_ratio.strip()
    if audio != "default":
        settings["audio"] = audio
    return settings


def _image_content(frame, kind):
    return {"type": kind, "url": tensor_to_base64(frame, "image/png")}


def _image_contents(images, kind, id_prefix):
    if images is None:
        return []
    frames = images if len(images.shape) == 4 else (images,)
    return [
        {**_image_content(frame, kind), "id": f"{id_prefix}{index}"}
        for index, frame in enumerate(frames, start=1)
    ]


def _video_content(value, kind, content_id):
    if _http_parts(value) is None:
        raise ValueError(f"Use a public HTTP(S) URL without credentials or a fragment for {kind}.")
    return {"type": kind, "id": content_id, "url": value}


def _identifier(value):
    if isinstance(value, str) and _SAFE_IDENTIFIER.fullmatch(value) and value not in (".", ".."):
        return value
    return None


def _api_error(message, *, task_id=None, request_id=None, code=None):
    fields = []
    if _identifier(task_id):
        fields.append(f"task_id={task_id}")
    if _identifier(request_id):
        fields.append(f"request_id={request_id}")
    if type(code) is int or _identifier(code):
        fields.append(f"code={code}")
    context = f" ({', '.join(fields)})" if fields else ""
    return RuntimeError(f"ApiGo Kling {message}{context}.")


def _error_code(payload):
    error = payload.get("error")
    if isinstance(error, dict):
        return error.get("code")
    return payload.get("code")


async def _request_json(session, method, url, headers, *, body=None, timeout, task_id=None):
    phase = "creation" if method == "POST" else "query"
    request_id = None
    try:
        # A redirect can resubmit a generation request. Keep API calls on the selected endpoint.
        async with session.request(
            method, URL(url, encoded=True), headers=headers, json=body,
            allow_redirects=False, timeout=aiohttp.ClientTimeout(total=timeout),
        ) as response:
            request_id = _identifier(response.headers.get("x-apigo-request-id"))
            try:
                payload = await response.json(content_type=None)
            except ValueError:
                payload = None
            if isinstance(payload, dict):
                request_id = _identifier(payload.get("request_id")) or request_id
            if not 200 <= response.status < 300:
                code = _error_code(payload) if isinstance(payload, dict) else None
                raise _api_error(
                    f"{phase} returned HTTP {response.status}",
                    task_id=task_id, request_id=request_id, code=code,
                )
            if not isinstance(payload, dict):
                raise _api_error(f"{phase} returned an invalid response", task_id=task_id, request_id=request_id)
    except (aiohttp.ClientError, asyncio.TimeoutError):
        raise _api_error(f"{phase} did not complete", task_id=task_id, request_id=request_id) from None
    return payload, request_id


def _task_from_response(payload, request_id, *, compatibility, task_id=None):
    if compatibility:
        code = payload.get("code")
        if type(code) is not int or code != 0:
            raise _api_error("compatibility request failed", task_id=task_id, request_id=request_id, code=code)
        data = payload.get("data")
        if task_id is None and isinstance(data, dict):
            return data
        if isinstance(data, list):
            for task in data:
                if isinstance(task, dict) and task.get("id") == task_id:
                    return task
    elif task_id is None or payload.get("task_id") == task_id:
        return payload
    raise _api_error("response did not contain the requested task", task_id=task_id, request_id=request_id)


async def _poll_task(session, url, headers, task, task_id, request_id, *, compatibility, interval, max_wait):
    clock = asyncio.get_running_loop().time
    deadline = clock() + max_wait
    status = task.get("status")
    while True:
        if isinstance(status, str):
            if status in _SUCCEEDED_STATES:
                return task, request_id
            if status in _FAILED_STATES:
                raise _api_error(f"task {status}", task_id=task_id, request_id=request_id, code=_error_code(task))
        if status is not None and (not isinstance(status, str) or status not in _PENDING_STATES):
            raise _api_error("task returned an invalid status", task_id=task_id, request_id=request_id)

        await asyncio.sleep(min(interval, max(0, deadline - clock())))
        remaining = deadline - clock()
        if remaining <= 0:
            raise _api_error(f"task was still pending after {max_wait:g} seconds", task_id=task_id, request_id=request_id)
        payload, request_id = await _request_json(
            session, "GET", url, headers, timeout=remaining, task_id=task_id,
        )
        task = _task_from_response(payload, request_id, compatibility=compatibility, task_id=task_id)
        status = task.get("status")
        if status is None:
            raise _api_error("query response did not include a task status", task_id=task_id, request_id=request_id)


def _extract_video(task, *, compatibility, task_id, request_id):
    if compatibility:
        data = task
    else:
        result = task.get("result")
        data = result.get("data") if isinstance(result, dict) else None
    for item in data if isinstance(data, list) else [data]:
        outputs = item.get("outputs") if isinstance(item, dict) else None
        if isinstance(outputs, list):
            for output in outputs:
                if isinstance(output, dict) and output.get("type") == "video" and _http_parts(output.get("url")):
                    return output
    raise _api_error("task finished without a valid video output", task_id=task_id, request_id=request_id)


def _metadata(value):
    return str(value) if type(value) in (str, int, float) else ""


async def _submit_and_wait(origin, headers, model, protocol, operation, contents, settings, *,
                           poll_interval, max_wait, idempotency_key, external_task_id, callback_url):
    """Create once, query the matching API, and deliver the first downloadable video output."""
    compatibility = protocol == KLING_COMPAT
    create_headers = {**headers, "Idempotency-Key": idempotency_key}
    if compatibility:
        compat_base = f"{origin}{KLING_COMPAT_PREFIX}"
        create_url = f"{compat_base}/{operation}/{quote(model, safe='')}"
        body = {"settings": settings}
        if operation == "text-to-video":
            body["prompt"] = contents[0]["text"]
        else:
            body["contents"] = contents
        options = {}
        if external_task_id:
            options["external_task_id"] = external_task_id
        if callback_url:
            options["callback_url"] = callback_url
        if options:
            body["options"] = options
    else:
        create_url = f"{origin}{APIGO_TASKS_PATH}"
        edit = any(content["type"] == "base_video" for content in contents)
        body = {
            "model": model,
            "action": "edit.video" if edit else "generate.video",
            "mode": "async",
            "input": {"contents": contents, "settings": settings},
        }
        if callback_url:
            body["callback_url"] = callback_url

    async with aiohttp.ClientSession() as session:
        creation, request_id = await _request_json(session, "POST", create_url, create_headers, body=body, timeout=300)
        task = _task_from_response(creation, request_id, compatibility=compatibility)
        task_id = _identifier(task.get("id" if compatibility else "task_id"))
        if task_id is None:
            raise _api_error("creation response did not include a valid task ID", request_id=request_id)
        _LOGGER.info("ApiGo Kling task accepted: task_id=%s", task_id)
        encoded_id = quote(task_id, safe="")
        query_url = f"{compat_base}/tasks?task_ids={encoded_id}" if compatibility else f"{create_url}/{encoded_id}"
        task, request_id = await _poll_task(
            session, query_url, headers, task, task_id, request_id,
            compatibility=compatibility, interval=poll_interval, max_wait=max_wait,
        )

    output = _extract_video(task, compatibility=compatibility, task_id=task_id, request_id=request_id)
    # Keep the CDN signature byte-for-byte and keep the API authorization on the gateway.
    try:
        video = await download_video_output(URL(output["url"], encoded=True))
    except (aiohttp.ClientError, asyncio.TimeoutError, OSError, RuntimeError, ValueError):
        raise _api_error("video download failed", task_id=task_id, request_id=request_id) from None
    return video, _metadata(output.get("id")), _metadata(output.get("duration")), task_id


def _run(api_key, base_url, model, protocol, operation, contents, settings, *,
         poll_interval, max_wait, idempotency_key, external_task_id, callback_url):
    if protocol not in (KLING_COMPAT, UNIFIED):
        raise ValueError("Select the kling_compat or apigo protocol.")
    if not (math.isfinite(poll_interval) and poll_interval > 0 and math.isfinite(max_wait) and max_wait > 0):
        raise ValueError("Polling interval and maximum wait must be positive, finite values.")
    if idempotency_key and not _IDEMPOTENCY_KEY.fullmatch(idempotency_key):
        raise ValueError("Idempotency keys must be 1–128 ASCII letters, digits, or characters from -_.:.")
    if external_task_id is not None and not isinstance(external_task_id, str):
        raise ValueError("The external task ID must be a string.")
    if external_task_id and protocol == UNIFIED:
        raise ValueError("External task IDs require kling_compat. Use an idempotency key with apigo.")

    callback_url = _callback_url(callback_url)
    origin = _origin(base_url)
    alias = _model_alias(model)
    if not api_key.strip():
        raise ValueError("Enter an ApiGo API key or its local key alias.")
    environment = {APIGO_PRO_ORIGIN: "production", APIGO_PRE_ORIGIN: "pre"}.get(origin)
    headers = apigo_bearer_headers(api_key.strip(), environment, APIGO_KEY_DIR)
    return run_async(_submit_and_wait(
        origin, headers, alias, protocol, operation, contents, settings,
        poll_interval=poll_interval, max_wait=max_wait,
        idempotency_key=idempotency_key or uuid4().hex, external_task_id=external_task_id,
        callback_url=callback_url,
    ))


def _input_types(required=None, optional=None):
    return {
        "required": {
            "api_key": ("STRING", {"default": "", "tooltip": "ApiGo API key, @apigo, or @apigo-pre."}),
            "base_url": ("STRING", {"default": APIGO_PRO_ORIGIN, "tooltip": "ApiGo gateway origin or Kling compatibility base URL."}),
            "model": ("STRING", {"default": "", "tooltip": "An enabled ApiGo public model alias."}),
            "prompt": ("STRING", {"default": "", "multiline": True, "tooltip": "The video prompt."}),
            "duration": ("INT", {"default": 5, "min": 1, "step": 1, "tooltip": "Output duration in seconds."}),
            **(required or {}),
        },
        "optional": {
            "resolution": ("STRING", {"default": "", "tooltip": "Leave empty to use the ApiGo model default."}),
            "dynamic_range": (["default", "sdr", "hdr"], {"default": "default"}),
            "protocol": ([KLING_COMPAT, UNIFIED], {"default": KLING_COMPAT}),
            "poll_interval": ("INT", {"default": 10, "min": 1, "max": 120, "tooltip": "Seconds between task queries."}),
            "max_wait": ("INT", {"default": 600, "min": 1, "max": 3600, "tooltip": "Maximum seconds to wait for a terminal task state."}),
            "idempotency_key": ("STRING", {"default": "", "tooltip": "Reuse a key for the same order. Leave empty to generate a new key for this execution."}),
            "external_task_id": ("STRING", {"default": "", "tooltip": "Optional order ID for Kling compatibility tasks."}),
            "callback_url": ("STRING", {"default": "", "tooltip": "Optional HTTPS callback URL without credentials or a fragment."}),
            **(optional or {}),
        },
    }


class _ApiGoKlingNode:
    RETURN_TYPES = ("VIDEO", "STRING", "STRING", "STRING")
    RETURN_NAMES = ("video", "video_id", "duration", "task_id")
    FUNCTION = "execute"
    CATEGORY = "api/byokey/video"


class BYOKey_ApiGo_Kling_Text2Video(_ApiGoKlingNode):
    """Generate a video from a text prompt using an ApiGo public model alias."""

    DESCRIPTION = "Generate Kling video from a text prompt via ApiGo."

    @classmethod
    def INPUT_TYPES(cls):
        return _input_types(optional={"aspect_ratio": ("STRING", {"default": ""})})

    def execute(self, api_key, base_url, model, prompt, *, duration=5, resolution="", dynamic_range="default",
                protocol=KLING_COMPAT, poll_interval=10, max_wait=600, idempotency_key="", external_task_id="",
                callback_url="", aspect_ratio=""):
        contents = [{"type": "prompt", "text": validate_prompt(prompt)}]
        return _run(
            api_key, base_url, model, protocol, "text-to-video", contents,
            _settings(duration, resolution, dynamic_range, aspect_ratio=aspect_ratio),
            poll_interval=poll_interval, max_wait=max_wait,
            idempotency_key=idempotency_key, external_task_id=external_task_id, callback_url=callback_url,
        )


class BYOKey_ApiGo_Kling_Image2Video(_ApiGoKlingNode):
    """Generate a video from ordered first, middle, and last frame inputs."""

    DESCRIPTION = "Generate Kling video from keyframes via ApiGo. Use @middle1, @middle2, and so on to reference middle frames."

    @classmethod
    def INPUT_TYPES(cls):
        return _input_types(
            required={"first_frame": ("IMAGE", {"tooltip": "Opening frame. Uses the first image in a batch."})},
            optional={
                "middle_frames": ("IMAGE", {"tooltip": "Optional ordered batch, referenced as @middle1, @middle2, and so on."}),
                "last_frame": ("IMAGE", {"tooltip": "Optional closing frame. Uses the first image in a batch."}),
            },
        )

    def execute(self, api_key, base_url, model, prompt, first_frame, *, duration=5, resolution="", dynamic_range="default",
                protocol=KLING_COMPAT, poll_interval=10, max_wait=600, idempotency_key="", external_task_id="",
                callback_url="", middle_frames=None, last_frame=None):
        contents = [
            {"type": "prompt", "text": validate_prompt(prompt)},
            _image_content(first_frame, "first_frame"),
            *_image_contents(middle_frames, "middle_frame", "middle"),
        ]
        if last_frame is not None:
            contents.append(_image_content(last_frame, "last_frame"))
        return _run(
            api_key, base_url, model, protocol, "image-to-video", contents,
            _settings(duration, resolution, dynamic_range),
            poll_interval=poll_interval, max_wait=max_wait,
            idempotency_key=idempotency_key, external_task_id=external_task_id, callback_url=callback_url,
        )


class BYOKey_ApiGo_Kling_OmniVideo(_ApiGoKlingNode):
    """Generate with image/video references or edit a supplied source video."""

    DESCRIPTION = "Generate Kling video with references or edit a source video via ApiGo."

    @classmethod
    def INPUT_TYPES(cls):
        return _input_types(optional={
            "reference_images": ("IMAGE", {"tooltip": "Optional batch, referenced as @image1, @image2, and so on."}),
            "reference_video_url": ("STRING", {"default": "", "tooltip": "Public video URL, referenced as @motion."}),
            "base_video_url": ("STRING", {"default": "", "tooltip": "Public source video URL for editing, referenced as @source."}),
            "aspect_ratio": ("STRING", {"default": ""}),
            "audio": (["default", "native", "original"], {"default": "default"}),
        })

    def execute(self, api_key, base_url, model, prompt, *, duration=5, resolution="", dynamic_range="default",
                protocol=KLING_COMPAT, poll_interval=10, max_wait=600, idempotency_key="", external_task_id="",
                callback_url="", reference_images=None, reference_video_url="", base_video_url="", aspect_ratio="", audio="default"):
        contents = [
            {"type": "prompt", "text": validate_prompt(prompt)},
            *_image_contents(reference_images, "refer_image", "image"),
        ]
        reference_video_url = reference_video_url.strip()
        base_video_url = base_video_url.strip()
        if reference_video_url:
            contents.append(_video_content(reference_video_url, "feature_video", "motion"))
        if base_video_url:
            contents.append(_video_content(base_video_url, "base_video", "source"))
        if audio == "original" and not (reference_video_url or base_video_url):
            raise ValueError("Original audio requires a reference or source video.")
        return _run(
            api_key, base_url, model, protocol, "omni-video", contents,
            _settings(duration, resolution, dynamic_range, aspect_ratio=aspect_ratio, audio=audio),
            poll_interval=poll_interval, max_wait=max_wait,
            idempotency_key=idempotency_key, external_task_id=external_task_id, callback_url=callback_url,
        )
