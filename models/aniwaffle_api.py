"""Aniwaffle's HTTP API: the workspace's voices, and text in, MP3 out."""

import json
import time
from collections.abc import Iterator, Mapping
from pathlib import Path

import httpx
import yaml
from dify_plugin.errors.model import (
    InvokeAuthorizationError,
    InvokeBadRequestError,
    InvokeConnectionError,
    InvokeError,
    InvokeRateLimitError,
    InvokeServerUnavailableError,
)

BASE_URL = "https://aniwaffle.com/v1"
_MANIFEST = yaml.safe_load((Path(__file__).parents[1] / "manifest.yaml").read_text(encoding="utf-8"))
# Tells Aniwaffle which integration is calling: the plugin and its version, nothing about the user.
CLIENT = f"dify/{_MANIFEST['version']}"
KEYS_URL = "https://aniwaffle.com/app/keys"
# The answer starts once the audio exists, which takes about a fifth of its length.
SPEECH_TIMEOUT = httpx.Timeout(120, connect=10)
# How long to keep retrying while the service is busy.
RETRY_SECONDS = 30.0
MAX_DETAIL_CHARS = 600
WAFFLE_FORMATS = {"pcm_24000", "pcm_44100", "pcm_48000"}


class InvalidTextError(InvokeBadRequestError):
    """The API did not accept the request as written, for example because of an unknown tag."""


def list_voices(api_key: str) -> list[dict]:
    """The Waffle voices this key's workspace can use."""
    try:
        response = httpx.get(f"{BASE_URL}/voices", headers=_headers(api_key), timeout=10)
    except httpx.TransportError as error:
        raise _unreachable(error) from error
    if response.status_code != 200:
        raise _error(response.status_code, response.content)
    # A workspace can also list voices of other speech services, which Waffle models cannot use.
    # The list does not name the service, but only Waffle models offer all three PCM rates.
    return [v for v in response.json()["voices"] if WAFFLE_FORMATS <= set(v["output_formats"])]


def speak(api_key: str, model: str, voice: str, text: str) -> Iterator[bytes]:
    """The MP3 of one request, retried while the service is busy."""
    body = {"model": model, "voice": voice, "input": text, "response_format": "mp3"}
    give_up = time.monotonic() + RETRY_SECONDS
    pause = 1.0
    while True:
        try:
            with httpx.stream(
                "POST", f"{BASE_URL}/audio/speech", headers=_headers(api_key), json=body, timeout=SPEECH_TIMEOUT
            ) as response:
                if response.status_code == 200:
                    yield from response.iter_bytes()
                    return
                content = response.read()
        except httpx.TransportError as error:
            raise _unreachable(error) from error
        retry_after = response.headers.get("Retry-After", "")
        pause = max(pause, float(retry_after) if retry_after.isdigit() else 0.0)
        if _json(content).get("retryable") is not True or time.monotonic() + pause > give_up:
            raise _error(response.status_code, content)
        time.sleep(pause)
        pause *= 2


def _headers(api_key: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {api_key}",
        "User-Agent": "dify-plugin-aniwaffle",
        "X-Aniwaffle-Client": CLIENT,
    }


def _unreachable(error: Exception) -> InvokeConnectionError:
    return InvokeConnectionError(f"Could not reach aniwaffle.com ({type(error).__name__}).")


def _error(status: int, content: bytes) -> InvokeError:
    error = _json(content)
    code = str(error.get("code") or f"HTTP {status}")
    message = str(error.get("detail") or "Aniwaffle could not answer.")[:MAX_DETAIL_CHARS]
    if status == 429:
        message = "Aniwaffle is busy, or this workspace already runs as many requests at once as its plan allows."
    elif status == 401:
        message += f" Check your API key at {KEYS_URL}"
    reference = f"{code}, request {error['request_id']}" if error.get("request_id") else code
    kinds = {400: InvalidTextError, 401: InvokeAuthorizationError, 429: InvokeRateLimitError}
    kind = InvokeServerUnavailableError if status >= 500 else kinds.get(status, InvokeBadRequestError)
    return kind(f"{message} ({reference})")


def _json(content: bytes) -> Mapping:
    try:
        value = json.loads(content)
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}
