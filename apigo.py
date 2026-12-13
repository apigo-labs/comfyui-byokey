import re
from pathlib import Path
from urllib.parse import urlsplit

APIGO_PRO_ORIGIN = "https://api.apigo.ai"
APIGO_PRE_ORIGIN = "https://api-pre.apigo.ai"
APIGO_KEY_DIR = Path.home() / ".config" / "comfyui-byokey"
APIGO_TASKS_PATH = "/v1/media/tasks"

IDEMPOTENCY_KEY = re.compile(r"[A-Za-z0-9_.:-]{1,128}")
_SAFE_IDENTIFIER = re.compile(r"[A-Za-z0-9_.:-]{1,256}")


def http_parts(value):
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


def callback_url(value):
    if not isinstance(value, str):
        raise ValueError("The callback URL must be a string.")
    value = value.strip()
    if not value:
        return ""
    parts = http_parts(value)
    if len(value) > 2048 or not value.startswith("https://") or parts is None or parts.scheme != "https":
        raise ValueError("Use an HTTPS callback URL of up to 2048 characters without credentials or a fragment.")
    return value


def identifier(value):
    if isinstance(value, str) and _SAFE_IDENTIFIER.fullmatch(value) and value not in (".", ".."):
        return value
    return None
