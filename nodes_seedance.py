"""Seedance text and first/last-frame generation via BytePlus or ApiGo."""

from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

from yarl import URL

from .utils import (
    download_video_output,
    http_request,
    poll_until,
    run_async,
    tensor_to_data_uri,
    validate_prompt,
)

DEFAULT_BASE_URL = "https://ark.ap-southeast.bytepluses.com"
TASKS_PATH = "/api/v3/contents/generations/tasks"
APIGO_TASKS_PATH = "/v1/media/tasks"
APIGO_COMPAT_PREFIX = "/v1/media/compat/byteplus"
APIGO_PRO_ORIGIN = "https://api.apigo.ai"
APIGO_PRE_ORIGIN = "https://api-pre.apigo.ai"
APIGO_PRO_BASE_URL = f"{APIGO_PRO_ORIGIN}{APIGO_COMPAT_PREFIX}"
APIGO_PRE_BASE_URL = f"{APIGO_PRE_ORIGIN}{APIGO_COMPAT_PREFIX}"
APIGO_KEY_DIR = Path.home() / ".config" / "comfyui-byokey"
API_KEY_TOOLTIP = "填写 @apigo 读取正式环境 Key，填写 @apigo-pre 读取 PRE Key。"
BASE_URL_TOOLTIP = "Use https://api.apigo.ai for either ApiGo protocol, or enter your provider or relay base URL."
NATIVE = "seedance_native"
UNIFIED = "apigo"
PROTOCOL_INPUT = (
    [NATIVE, UNIFIED],
    {"default": NATIVE, "tooltip": "seedance_native uses the BytePlus contract. apigo uses ApiGo Media Tasks."},
)
MODEL_TOOLTIP = "ApiGo native compatibility supports 2.0 and 2.5. Use the ApiGo protocol or BytePlus directly for 2.0 Fast."

MODEL_IDS = {
    "Seedance 2.0": "dreamina-seedance-2-0-260128",
    "Seedance 2.0 Fast": "dreamina-seedance-2-0-fast-260128",
    "Seedance 2.5": "dreamina-seedance-2-5-260628",
}

# Resolutions supported per model (official: Fast drops 1080p).
MODEL_RESOLUTIONS = {
    "Seedance 2.0": ["480p", "720p", "1080p"],
    "Seedance 2.0 Fast": ["480p", "720p"],
    "Seedance 2.5": ["480p", "720p", "1080p"],
}

# Union of all supported resolutions for the COMBO widget (validated per-model
# against MODEL_RESOLUTIONS at execute time).
RESOLUTION_OPTIONS = ["480p", "720p", "1080p"]

# Aspect ratios (official _seedance2_text_inputs ratio combo).
RATIO_OPTIONS = ["16:9", "4:3", "1:1", "3:4", "9:16", "21:9", "adaptive"]

# Official TaskStatusResponse.status literals.
DONE_STATUSES = ["succeeded"]
FAILED_STATUSES = ["failed", "cancelled", "expired"]


def _apigo_compat_base(base_url: str) -> str | None:
    """Recognize only the trusted ApiGo origins and their exact relay bases."""
    base = base_url.strip().rstrip("/")
    for origin, compat in (
        (APIGO_PRO_ORIGIN, APIGO_PRO_BASE_URL),
        (APIGO_PRE_ORIGIN, APIGO_PRE_BASE_URL),
    ):
        if base in (origin, compat, f"{compat}/api/v3"):
            return compat
    return None


def _auth_headers(api_key: str, base_url: str) -> dict:
    """Build Bearer headers, keeping local keys bound to their ApiGo environment.

    ``@apigo`` at a production base reads ``apigo.key``.
    ``@apigo-pre`` at a PRE base reads ``apigo-pre.key``. A mismatched
    base raises ValueError before reading either file. A literal key is used
    directly.
    """
    local_key = {
        "@apigo": (APIGO_PRO_BASE_URL, "apigo.key"),
        "@apigo-pre": (APIGO_PRE_BASE_URL, "apigo-pre.key"),
    }.get(api_key)
    if local_key is not None:
        expected_base, filename = local_key
        if _apigo_compat_base(base_url) != expected_base:
            raise ValueError(f"{api_key} 仅可用于对应的 ApiGo 地址")
        try:
            secret = (APIGO_KEY_DIR / filename).read_text(encoding="utf-8").strip()
        except (OSError, UnicodeError):
            raise ValueError(f"无法读取 {api_key} 对应的本机 API Key 配置") from None
        if not secret:
            raise ValueError(f"{api_key} 对应的本机 API Key 配置为空")
        api_key = secret
    return {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }


def _build_request_body(
    model_id: str,
    content: list,
    *,
    resolution: str,
    ratio: str,
    duration: int,
    seed: int,
    watermark: bool,
    generate_audio: bool,
) -> dict:
    """Build a Seedance2TaskCreationRequest-equivalent JSON body.

    Field names/nesting match ``apis.bytedance.Seedance2TaskCreationRequest``.
    """
    return {
        "model": model_id,
        "content": content,
        "generate_audio": generate_audio,
        "resolution": resolution,
        "ratio": ratio,
        "duration": duration,
        "seed": seed,
        "watermark": watermark,
    }


def _extract_video_url(final: dict, protocol: str) -> str:
    """Read the response projection for the protocol used to create the task."""
    error = final.get("error")
    if error:
        code = error.get("code") if isinstance(error, dict) else None
        message = error.get("message") if isinstance(error, dict) else error
        raise RuntimeError(f"Seedance task failed. Code: {code}, message: {message}")
    result = final if protocol == NATIVE else final.get("result")
    content = result.get("content") if isinstance(result, dict) else None
    if isinstance(content, dict):
        url = content.get("video_url")
        if isinstance(url, str) and url:
            return url
    raise RuntimeError("No video_url in completed Seedance response")


async def _submit_and_wait(
    base_url: str,
    headers: dict,
    body: dict,
    *,
    poll_interval: int,
    max_wait: int,
    protocol: str = NATIVE,
):
    """Submit a task, poll until done, then download the VIDEO output.

    Returns a ComfyUI VIDEO object (utils.download_video_output).
    """
    base = base_url.strip().rstrip("/")
    compat = _apigo_compat_base(base)
    if protocol == NATIVE:
        if compat and body["model"] == MODEL_IDS["Seedance 2.0 Fast"]:
            raise ValueError("ApiGo native compatibility does not support Seedance 2.0 Fast. Select the apigo protocol.")
        submit_url = f"{compat or base}{TASKS_PATH}"
        create_headers = headers
        id_field = "id"
        done_statuses = DONE_STATUSES
    elif protocol == UNIFIED:
        if base == DEFAULT_BASE_URL:
            raise ValueError("Set base_url to the ApiGo gateway when using the apigo protocol.")
        if compat:
            base = compat.removesuffix(APIGO_COMPAT_PREFIX)
        submit_url = f"{base}{APIGO_TASKS_PATH}"
        model = body["model"]
        fields = {name: value for name, value in body.items() if name != "model"}
        body = {"model": model, "action": "generate.video", "mode": "async", "input": fields}
        create_headers = {**headers, "Idempotency-Key": uuid4().hex}
        id_field = "task_id"
        done_statuses = [*DONE_STATUSES, "partially_succeeded"]
    else:
        raise ValueError(f"Unknown Seedance protocol: {protocol}")

    created = await http_request("POST", submit_url, create_headers, json_data=body)
    task_id = created.get(id_field)
    if protocol == NATIVE and not task_id and isinstance(created.get("data"), dict):
        task_id = created["data"].get(id_field)
    if not isinstance(task_id, str) or not task_id or task_id in (".", ".."):
        raise RuntimeError(f"No valid {id_field} in Seedance creation response")

    status_url = f"{submit_url}/{quote(task_id, safe='')}"

    async def _poll():
        return await http_request("GET", status_url, headers)

    final = await poll_until(
        _poll,
        status_of=lambda r: r.get("status"),
        done_statuses=done_statuses,
        failed_statuses=FAILED_STATUSES,
        interval=poll_interval,
        max_wait=max_wait,
        on_fail_message=f"Seedance task {task_id} failed",
    )

    video_url = _extract_video_url(final, protocol)
    # Output URLs may point to an external CDN, so do not forward the API key.
    # Preserve ApiGo signature encoding; other relays keep string URL parsing,
    # including unescaped URLs and data: video URIs.
    if (compat or protocol == UNIFIED) and video_url.startswith(("http://", "https://")):
        return await download_video_output(URL(video_url, encoded=True))
    return await download_video_output(video_url)


class BYOKey_Seedance2_Text2Video:
    """Seedance text-to-video (mirrors ByteDance2TextToVideoNode).

    Output type: VIDEO (a ComfyUI video object), exactly like the official node.
    """

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "api_key": (
                    "STRING",
                    {"default": "", "tooltip": API_KEY_TOOLTIP},
                ),
                "base_url": (
                    "STRING",
                    {
                        "default": DEFAULT_BASE_URL,
                        "tooltip": BASE_URL_TOOLTIP,
                    },
                ),
                "model": (
                    list(MODEL_IDS.keys()),
                    {
                        "default": "Seedance 2.0",
                        "tooltip": MODEL_TOOLTIP,
                    },
                ),
                "prompt": (
                    "STRING",
                    {
                        "multiline": True,
                        "default": "",
                        "tooltip": "Text prompt for video generation.",
                    },
                ),
                "resolution": (
                    RESOLUTION_OPTIONS,
                    {
                        "default": "720p",
                        "tooltip": "Output resolution. Seedance 2.0 Fast supports 480p/720p only.",
                    },
                ),
                "ratio": (
                    RATIO_OPTIONS,
                    {"default": "16:9", "tooltip": "Aspect ratio of the output video."},
                ),
                "duration": (
                    "INT",
                    {
                        "default": 7,
                        "min": 4,
                        "max": 15,
                        "step": 1,
                        "tooltip": "Duration of the output video in seconds (4-15).",
                    },
                ),
                "generate_audio": (
                    "BOOLEAN",
                    {"default": True, "tooltip": "Enable audio generation for the output video."},
                ),
            },
            "optional": {
                "seed": (
                    "INT",
                    {
                        "default": 0,
                        "min": 0,
                        "max": 2147483647,
                        "step": 1,
                        "tooltip": "Seed (results are non-deterministic regardless of seed).",
                    },
                ),
                "watermark": (
                    "BOOLEAN",
                    {"default": False, "tooltip": "Whether to add a watermark to the video."},
                ),
                "poll_interval": (
                    "INT",
                    {"default": 9, "min": 2, "max": 60, "tooltip": "Seconds between status polls."},
                ),
                "max_wait": (
                    "INT",
                    {"default": 600, "min": 60, "max": 3600, "tooltip": "Max seconds to wait."},
                ),
                "protocol": PROTOCOL_INPUT,
            },
        }

    RETURN_TYPES = ("VIDEO",)
    RETURN_NAMES = ("video",)
    FUNCTION = "execute"
    CATEGORY = "api/byokey/video"
    DESCRIPTION = "Seedance text-to-video generation via BytePlus or ApiGo."

    def execute(
        self,
        api_key,
        base_url,
        model,
        prompt,
        resolution,
        ratio,
        duration,
        generate_audio,
        seed=0,
        watermark=False,
        poll_interval=9,
        max_wait=600,
        protocol=NATIVE,
    ):
        validate_prompt(prompt, min_length=1)
        model_id = MODEL_IDS[model]

        allowed = MODEL_RESOLUTIONS[model]
        if resolution not in allowed:
            raise ValueError(
                f"Resolution {resolution!r} is not supported by {model!r}. "
                f"Supported: {', '.join(allowed)}."
            )

        headers = _auth_headers(api_key, base_url)
        content = [{"type": "text", "text": prompt}]
        body = _build_request_body(
            model_id,
            content,
            resolution=resolution,
            ratio=ratio,
            duration=duration,
            seed=seed,
            watermark=watermark,
            generate_audio=generate_audio,
        )

        video = run_async(
            _submit_and_wait(
                base_url,
                headers,
                body,
                poll_interval=poll_interval,
                max_wait=max_wait,
                protocol=protocol,
            )
        )
        return (video,)


class BYOKey_Seedance2_Image2Video:
    """Seedance first/last-frame image-to-video.

    Mirrors the official ByteDance2FirstLastFrameNode flow: a required first
    frame image plus an optional last frame image guide the generation. Frames
    are sent inline as data-URI image_url content with first_frame/last_frame
    roles. Output type: VIDEO.
    """

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "api_key": (
                    "STRING",
                    {"default": "", "tooltip": API_KEY_TOOLTIP},
                ),
                "base_url": (
                    "STRING",
                    {
                        "default": DEFAULT_BASE_URL,
                        "tooltip": BASE_URL_TOOLTIP,
                    },
                ),
                "model": (
                    list(MODEL_IDS.keys()),
                    {
                        "default": "Seedance 2.0",
                        "tooltip": MODEL_TOOLTIP,
                    },
                ),
                "prompt": (
                    "STRING",
                    {
                        "multiline": True,
                        "default": "",
                        "tooltip": "Text prompt for video generation.",
                    },
                ),
                "first_frame": (
                    "IMAGE",
                    {"tooltip": "First frame image for the video."},
                ),
                "resolution": (
                    RESOLUTION_OPTIONS,
                    {
                        "default": "720p",
                        "tooltip": "Output resolution. Seedance 2.0 Fast supports 480p/720p only.",
                    },
                ),
                "ratio": (
                    RATIO_OPTIONS,
                    {"default": "adaptive", "tooltip": "Aspect ratio of the output video."},
                ),
                "duration": (
                    "INT",
                    {
                        "default": 7,
                        "min": 4,
                        "max": 15,
                        "step": 1,
                        "tooltip": "Duration of the output video in seconds (4-15).",
                    },
                ),
                "generate_audio": (
                    "BOOLEAN",
                    {"default": True, "tooltip": "Enable audio generation for the output video."},
                ),
            },
            "optional": {
                "last_frame": (
                    "IMAGE",
                    {"tooltip": "Optional last frame image for the video."},
                ),
                "seed": (
                    "INT",
                    {
                        "default": 0,
                        "min": 0,
                        "max": 2147483647,
                        "step": 1,
                        "tooltip": "Seed (results are non-deterministic regardless of seed).",
                    },
                ),
                "watermark": (
                    "BOOLEAN",
                    {"default": False, "tooltip": "Whether to add a watermark to the video."},
                ),
                "poll_interval": (
                    "INT",
                    {"default": 9, "min": 2, "max": 60, "tooltip": "Seconds between status polls."},
                ),
                "max_wait": (
                    "INT",
                    {"default": 600, "min": 60, "max": 3600, "tooltip": "Max seconds to wait."},
                ),
                "protocol": PROTOCOL_INPUT,
            },
        }

    RETURN_TYPES = ("VIDEO",)
    RETURN_NAMES = ("video",)
    FUNCTION = "execute"
    CATEGORY = "api/byokey/video"
    DESCRIPTION = (
        "Seedance first/last-frame image-to-video via BytePlus or ApiGo."
    )

    def execute(
        self,
        api_key,
        base_url,
        model,
        prompt,
        first_frame,
        resolution,
        ratio,
        duration,
        generate_audio,
        last_frame=None,
        seed=0,
        watermark=False,
        poll_interval=9,
        max_wait=600,
        protocol=NATIVE,
    ):
        validate_prompt(prompt, min_length=1)
        model_id = MODEL_IDS[model]

        allowed = MODEL_RESOLUTIONS[model]
        if resolution not in allowed:
            raise ValueError(
                f"Resolution {resolution!r} is not supported by {model!r}. "
                f"Supported: {', '.join(allowed)}."
            )

        headers = _auth_headers(api_key, base_url)

        # content mirrors the official FLF flow: text + first_frame (+ last_frame).
        content = [
            {"type": "text", "text": prompt},
            {
                "type": "image_url",
                "image_url": {"url": tensor_to_data_uri(first_frame, "image/png")},
                "role": "first_frame",
            },
        ]
        if last_frame is not None:
            content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": tensor_to_data_uri(last_frame, "image/png")},
                    "role": "last_frame",
                }
            )

        body = _build_request_body(
            model_id,
            content,
            resolution=resolution,
            ratio=ratio,
            duration=duration,
            seed=seed,
            watermark=watermark,
            generate_audio=generate_audio,
        )

        video = run_async(
            _submit_and_wait(
                base_url,
                headers,
                body,
                poll_interval=poll_interval,
                max_wait=max_wait,
                protocol=protocol,
            )
        )
        return (video,)
