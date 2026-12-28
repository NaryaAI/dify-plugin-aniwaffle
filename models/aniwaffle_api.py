"""Aniwaffle's HTTP API: the workspace's voices, and text in, MP3 out.

The API key stays in the Authorization header. Text from the server is cleaned before it is shown, and
no error keeps the HTTP library's own message, which can quote a header.
"""

import json
import random
import re
import time
from collections.abc import Iterator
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
KEYS_URL = "https://aniwaffle.com/app/keys?utm_source=dify&utm_medium=referral&utm_campaign=integration-dify-app"

VOICES_SECONDS = 20.0
# The answer starts once the audio exists, which takes about a fifth of its length.
SPEECH_SECONDS = 120.0
# How long to keep retrying one request while the service is busy.
RETRY_SECONDS = 30.0

MAX_ERROR_BYTES = 64 * 1024
MAX_VOICES_BYTES = 4 * 1024 * 1024
# 500 characters are about 4 MB.
MAX_AUDIO_BYTES = 32 * 1024 * 1024
MAX_DETAIL_CHARS = 500
WAFFLE_FORMATS = {"pcm_24000", "pcm_48000"}


def list_voices(api_key: str) -> list[dict]:
    """The voices of this key's workspace that Waffle models can use. Never empty."""
    key = _checked(api_key)
    give_up = time.monotonic() + VOICES_SECONDS
    try:
        with httpx.stream("GET", f"{BASE_URL}/voices", headers=_headers(key), timeout=10) as response:
            status = response.status_code
            content = _read(response, MAX_VOICES_BYTES if status == 200 else MAX_ERROR_BYTES, give_up)
    except httpx.RequestError as error:
        raise _unreachable(error) from None
    if status != 200:
        raise _error(status, _json(content), key)
    voices = _json(content).get("voices")
    if not isinstance(voices, list):
        raise InvokeServerUnavailableError("Aniwaffle sent a voice list that cannot be read. Try again later.")
    usable = [voice for voice in voices if _is_usable(voice)]
    if not usable:
        raise InvokeBadRequestError("The API key works, but its workspace has no voice for Waffle models.")
    return usable


def _is_usable(voice: object) -> bool:
    if not isinstance(voice, dict) or not all(voice.get(k) and isinstance(voice[k], str) for k in ("id", "name")):
        return False
    # A workspace can also list voices of other speech services, which Waffle models cannot use.
    # The list does not name the service, but Waffle voices have both of these formats.
    formats = voice.get("output_formats")
    return formats is None or (isinstance(formats, list) and all(f in formats for f in WAFFLE_FORMATS))


def speak(api_key: str, model: str, voice: str, text: str, give_up: float) -> Iterator[bytes]:
    """The MP3 of one request, retried while the service is busy. *give_up* is a time.monotonic() value.

    Only an answer that says "retryable" is tried again. After a lost connection the text may already be
    charged, so that is an error.
    """
    key = _checked(api_key)
    body = {"model": model, "voice": voice, "input": text, "response_format": "mp3"}
    retry_until = min(time.monotonic() + RETRY_SECONDS, give_up)
    pause = 1.0
    while True:
        left = give_up - time.monotonic()
        if left <= 0:
            raise _too_slow()
        timeout = httpx.Timeout(min(SPEECH_SECONDS, left), connect=min(10, left))
        try:
            with httpx.stream(
                "POST", f"{BASE_URL}/audio/speech", headers=_headers(key), json=body, timeout=timeout
            ) as response:
                if response.status_code == 200:
                    yield from _mp3(response, give_up)
                    return
                error = _json(_read(response, MAX_ERROR_BYTES, give_up))
        except httpx.RequestError as lost:
            raise _unreachable(lost) from None
        asked = re.fullmatch(r"[0-9]{1,6}", response.headers.get("Retry-After", ""))
        # The random part keeps requests that were refused together from coming back together.
        wait = max(pause, float(asked[0]) if asked else 0.0) + random.uniform(0, 1)
        if error.get("retryable") is not True or time.monotonic() + wait > retry_until:
            raise _error(response.status_code, error, key)
        time.sleep(wait)
        pause *= 2


def _mp3(response: httpx.Response, give_up: float) -> Iterator[bytes]:
    """Passes the audio on once its first bytes show that it is MP3. Dify joins and plays nothing else."""
    head: bytes | None = b""
    received = 0
    for chunk in response.iter_bytes():
        received += len(chunk)
        if received > MAX_AUDIO_BYTES:
            raise InvokeServerUnavailableError("Aniwaffle sent more audio than one request can have.")
        if time.monotonic() > give_up:
            raise _too_slow()
        if head is not None:
            head += chunk
            if len(head) < 12:
                continue
            _check_mp3(head)
            chunk, head = head, None
        yield chunk
    if head is not None:
        _check_mp3(head)
        yield head


def _check_mp3(head: bytes) -> None:
    frame = len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0 and head[1] & 0xF6 != 0xF0  # not AAC
    if frame or head.startswith(b"ID3"):
        return
    if head.startswith(b"RIFF"):
        raise InvokeBadRequestError(
            "Aniwaffle sent WAV instead of MP3. Try again. If it stays, your Aniwaffle workspace is still set to WAV, "
            "as some older ones are. Write to hello@narya.ai to have it switched to MP3."
        )
    if not head:
        raise InvokeServerUnavailableError("Aniwaffle sent no audio. Try again.")
    raise InvokeServerUnavailableError("Aniwaffle's answer is not MP3 audio. Try again.")


def _read(response: httpx.Response, limit: int, give_up: float) -> bytes:
    """The body, or nothing if it is too large or too slow."""
    content = b""
    for chunk in response.iter_bytes(64 * 1024):
        content += chunk
        if len(content) > limit or time.monotonic() > give_up:
            return b""
    return content


def _checked(api_key: object) -> str:
    key = api_key.strip() if isinstance(api_key, str) else ""
    if not re.fullmatch(r"[!-~]+", key):
        raise InvokeAuthorizationError(
            "This is not an Aniwaffle API key. Paste it again, without spaces or line breaks inside. "
            f"Your keys: {KEYS_URL}"
        )
    return key


def _headers(key: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {key}",
        "User-Agent": "dify-plugin-aniwaffle",
        "X-Aniwaffle-Client": CLIENT,
    }


def _unreachable(error: Exception) -> InvokeConnectionError:
    return InvokeConnectionError(f"Could not reach aniwaffle.com ({type(error).__name__}).")


def _too_slow() -> InvokeServerUnavailableError:
    return InvokeServerUnavailableError("The speech took too long. Try a shorter text.")


def _error(status: int, error: dict, key: str) -> InvokeError:
    message = _clean(error.get("detail"), key) or "Aniwaffle could not answer."
    if status == 401:
        message += f" Check your API key at {KEYS_URL}"
    facts = [f"HTTP {status}"]
    code, request_id = _clean(error.get("code"), key), _clean(error.get("request_id"), key)
    if re.fullmatch(r"[a-z0-9_]{1,64}", code):
        facts.insert(0, code)
    if re.fullmatch(r"[\w-]{1,80}", request_id):
        facts.append(f"request {request_id}")
    kinds = {401: InvokeAuthorizationError, 429: InvokeRateLimitError}
    kind = InvokeServerUnavailableError if status >= 500 else kinds.get(status, InvokeBadRequestError)
    return kind(f"{message} ({', '.join(facts)})")


def _clean(value: object, key: str) -> str:
    """Text from the server without the key and control characters, and not too long."""
    if not isinstance(value, str):
        return ""
    printable = "".join(c if c.isprintable() else " " for c in value.replace(key, "[key]"))
    return " ".join(printable.split())[:MAX_DETAIL_CHARS]


def _json(content: bytes) -> dict:
    try:
        value = json.loads(content)
    except (ValueError, RecursionError):
        return {}
    return value if isinstance(value, dict) else {}
