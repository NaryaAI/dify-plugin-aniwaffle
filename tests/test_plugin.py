import json
import re
import subprocess
import sys
import traceback
from pathlib import Path

import httpx
import pytest
import yaml
from dify_plugin.errors.model import CredentialsValidateFailedError, InvokeError

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))

from models import aniwaffle_api
from models.script import LIMIT, MAX_TEXT, SIZES, _cut, requests_for
from models.tts.tts import AniwaffleText2SpeechModel

KEY = {"api_key": "awp_test"}
MP3 = b"\xff\xfb" + b"0" * 40


def requests_in_time(answer):
    """requests_for in a process of its own: a loop that does not end cannot be stopped from inside."""
    code = "import json, sys; from models.script import requests_for; print(json.dumps(requests_for(json.load(sys.stdin))))"
    run = subprocess.run(
        [sys.executable, "-c", code], input=json.dumps(answer), stdout=-1, text=True, timeout=20, cwd=ROOT, check=True
    )
    return json.loads(run.stdout)


def test_text_without_a_break_point_moves_on():
    assert _cut(["あ"] * 501, 0, SIZES[0], 0) == 500
    assert requests_in_time("あ" * 501) == ["あ" * 500, "あ"]


def test_sentences_stay_whole_and_requests_grow():
    text = "今日はとてもいい天気ですね。散歩に行きましょう。" * 60
    parts = requests_for(text)
    assert "".join(parts) == text
    assert all(part.endswith("。") for part in parts)
    assert len(parts[0]) <= 80 < len(parts[1]) <= 160
    assert max(map(len, parts)) <= 400


def test_a_long_first_sentence_is_not_cut():
    first = "This first sentence is a good deal longer than eighty characters, so it goes out on its own."
    assert requests_for(first + " Version 3.14 is next.") == [first, "Version 3.14 is next."]


def test_quotes_stay_with_their_sentence():
    line = "「おかえりなさい。」"
    parts = requests_for(line * 30)
    assert all(p.startswith("「") and p.endswith("」") for p in parts)


def test_text_without_punctuation_still_fits():
    parts = requests_for("<happy><whispering>" + "あ" * 1000 + "</whispering></happy>")
    assert all(len(p) <= 500 and p.startswith("<happy><whispering>") for p in parts)
    assert all(p.endswith("</whispering></happy>") for p in parts)
    assert sum(p.count("あ") for p in parts) == 1000


def test_the_ninth_open_tag_is_text():
    assert requests_for("<happy>" * 9 + "あ") == ["<happy>" * 8 + r"\<happy>あ" + "</happy>" * 8]


def test_tags_opened_or_closed_in_another_piece():
    assert requests_for("<happy>やったね！") == ["<happy>やったね！</happy>"]
    assert requests_for("行こう。</happy> またね。") == ["行こう。 またね。"]


@pytest.mark.parametrize(
    ("answer", "sent"),
    [
        ("[laughing] Hi", "[laughing] Hi"),
        ("See [the guide](https://x.y/a_(b)) now", "See the guide now"),
        ('![A cat](https://x.y/c.png "Cat") sits', "A cat sits"),
        ("[see [the guide](u)]", r"\[see the guide]"),
        ("note [1], a < b", r"note \[1], a \< b"),
        (r"C:\dir and \[ok] and \\", r"C:\\dir and \[ok] and \\"),
        ("[link] here", r"\[link] here"),
        ("<note>care</note>", r"\<note>care\</note>"),
        ("[happy] Hi <laughing>", r"\[happy] Hi \<laughing>"),
        ('<b>Use</b> <a href="https://x.y">care</a><br/>', "Use care"),
        ("one<br/>two", "one\ntwo"),
        ("<ul><li>one</li><li>two</li></ul>", "one\n\ntwo"),
    ],
)
def test_brackets(answer, sent):
    assert requests_for(answer) == [sent]


@pytest.mark.parametrize(
    ("answer", "sent"),
    [
        ("<think>\nThe user greets me.\n</think>\n\nHello!", ["Hello!"]),
        ("<think>The user greets me. I should", []),
        ("greet back.\n</think>Hello!", ["Hello!"]),
        ("Hello! <think>The user", ["Hello!"]),
        ("Intro <think>private</think> Hello", ["Intro  Hello"]),
        ("Intro <think>a\nb</think> Hello", ["Intro  Hello"]),
        ("<think>a</think><think>b</think>Hello", ["Hello"]),
        ("<think>a</think>One, <think>b</think>two", ["One, two"]),
        ("a</think>One, <think>b</think>two<think>c", ["One, two"]),
    ],
)
def test_thinking_is_not_spoken(answer, sent):
    assert requests_for(answer) == sent


@pytest.mark.parametrize(
    "answer",
    [
        "[" + "a" * 399 + "]",
        "<" + "a" * 250 + ">Hi",
        "<happy>" * 300 + "あ" * 3000,
        "<happy><whispering><right:near>" * 3 + "a[b<c" * 1500,
        "\\" * MAX_TEXT,
        "[" * MAX_TEXT,
        "[a](" * (MAX_TEXT // 4),
        "[a](b" * (MAX_TEXT // 5),
        "<p " * (MAX_TEXT // 3),
        "<think>" * (MAX_TEXT // 7) + "</think>Hi",
        "<happy>。</happy>" * (MAX_TEXT // 16),
        " " * (MAX_TEXT - 1) + "a",
    ],
    ids=lambda answer: answer[:12],
)
def test_every_text_ends_and_fits(answer):
    parts = requests_in_time(answer)
    assert parts
    assert all(0 < len(part) <= LIMIT for part in parts)
    for letter in "あbc":  # nothing is lost
        assert sum(part.count(letter) for part in parts) == answer.count(letter)


def test_too_much_text_is_refused():
    assert requests_for("<think>" + "x" * MAX_TEXT + "</think>Hi") == ["Hi"]
    with pytest.raises(ValueError, match="10,001 characters"):
        requests_for("x" * (MAX_TEXT + 1))


def test_nothing_to_speak():
    assert requests_for(" \n ") == []
    assert requests_for("</whispering>") == []


@pytest.fixture
def api(monkeypatch):
    """Stands in for aniwaffle.com: answers from a list and keeps the requests."""

    class Api:
        def __init__(self):
            self.replies, self.requests, self.waits = [], [], []

        def handle(self, request):
            self.requests.append(request)
            reply = self.replies.pop(0)
            if isinstance(reply, Exception):
                raise reply
            return reply

        def refuse(self, status, code, detail=None, retryable=False, **headers):
            body = {"code": code, "detail": detail, "retryable": retryable, "request_id": "rq_1"}
            self.replies.append(httpx.Response(status, json=body, headers=headers))

        @property
        def spoken(self):
            return [json.loads(r.content)["input"] for r in self.requests]

    fake = Api()
    client = httpx.Client(transport=httpx.MockTransport(fake.handle))
    monkeypatch.setattr(httpx, "stream", client.stream)
    monkeypatch.setattr(aniwaffle_api.time, "sleep", fake.waits.append)
    return fake


@pytest.fixture
def tts():
    from dify_plugin.entities.model import AIModelEntity

    schemas = [yaml.safe_load(p.read_text()) for p in (ROOT / "models/tts").glob("waffle-*.yaml")]
    return AniwaffleText2SpeechModel([AIModelEntity(**schema) for schema in schemas])


def say(tts, text, voice="builtin_voice_051", key=KEY):
    return b"".join(tts.invoke("waffle:0.1-flash-preview", "tenant", key, text, voice))


def voice(id, name, use="allowed", formats=("pcm_24000", "pcm_44100", "pcm_48000")):
    return {"id": id, "name": name, "commercial_use": use, "output_formats": list(formats)}


KOHANA = voice("builtin_voice_068", "Kohana")


def test_speaks(api, tts):
    api.replies.append(httpx.Response(200, content=MP3))
    assert say(tts, "おかえり。") == MP3
    assert json.loads(api.requests[0].content) == {
        "model": "waffle:0.1-flash-preview", "voice": "builtin_voice_051",
        "input": "おかえり。", "response_format": "mp3",
    }  # fmt: skip


def test_every_call_names_the_plugin(api, tts):
    api.replies += [httpx.Response(200, content=MP3), httpx.Response(200, json={"voices": [KOHANA]})]
    say(tts, "Hi.")
    tts.validate_credentials("", KEY)
    assert [str(r.url) for r in api.requests] == [
        "https://aniwaffle.com/v1/audio/speech",
        "https://aniwaffle.com/v1/voices",
    ]
    assert [r.headers["X-Aniwaffle-Client"] for r in api.requests] == ["dify/0.0.2"] * 2
    assert [r.headers["Authorization"] for r in api.requests] == ["Bearer awp_test"] * 2


def test_every_part_is_spoken_in_order(api, tts):
    api.replies += [httpx.Response(200, content=MP3 + bytes([i])) for i in range(3)]
    assert say(tts, "あ" * 1200) == b"".join(MP3 + bytes([i]) for i in range(3))
    assert sum(text.count("あ") for text in api.spoken) == 1200


def test_only_a_closing_tag_is_silent(api, tts):
    assert say(tts, "</happy>") == b""
    assert api.requests == []


@pytest.mark.parametrize("model", ["waffle:0.1-flash-preview", "waffle:0.1-preview", "waffle:0.1-stereo-preview"])
def test_no_voice_means_kohana(api, tts, model):
    api.replies.append(httpx.Response(200, content=MP3))
    b"".join(tts.invoke(model, "tenant", KEY, "Hi.", ""))
    assert json.loads(api.requests[0].content)["voice"] == "builtin_voice_068"


@pytest.mark.parametrize("key", [None, "", "awp test", "awp_te\nst", "awp_tést", "awp_test\x00"])
def test_a_bad_key_is_not_sent(api, tts, key):
    with pytest.raises(CredentialsValidateFailedError, match="Paste it again") as error:
        tts.validate_credentials("", {"api_key": key})
    assert not key or key not in str(error.value)
    with pytest.raises(InvokeError, match="Paste it again"):
        say(tts, "Hi.", key={"api_key": key})
    assert api.requests == []


def test_space_around_the_key_is_ignored(api, tts):
    api.replies.append(httpx.Response(200, content=MP3))
    say(tts, "Hi.", key={"api_key": " awp_test\n"})
    assert api.requests[0].headers["Authorization"] == "Bearer awp_test"


def test_busy_service_is_retried(api, tts):
    api.refuse(429, "rate_limited", retryable=True, **{"Retry-After": "7"})
    api.refuse(503, "provider_unavailable", retryable=True)
    api.replies.append(httpx.Response(200, content=MP3))
    assert say(tts, "Hi.") == MP3
    assert 7 <= api.waits[0] <= 8 and 2 <= api.waits[1] <= 3


@pytest.mark.parametrize("wait", ["31", "999999"])
def test_a_long_wait_is_an_error_with_the_reason(api, tts, wait):
    api.refuse(429, "rate_limited", "Your plan runs 2 at once.", retryable=True, **{"Retry-After": wait})
    with pytest.raises(InvokeError, match=r"Your plan runs 2 at once. \(rate_limited, HTTP 429, request rq_1\)"):
        say(tts, "Hi.")
    assert api.waits == []


def test_a_lost_connection_is_not_retried(api, tts):
    """The text may already be charged."""

    class Broken(httpx.SyncByteStream):
        def __iter__(self):
            yield MP3
            raise httpx.ReadError("Bearer awp_test")

    api.replies.append(httpx.Response(200, stream=Broken()))
    audio = tts.invoke("waffle:0.1-flash-preview", "tenant", KEY, "Hi.", "")
    assert next(audio) == MP3
    with pytest.raises(InvokeError, match=r"Could not reach aniwaffle.com \(ReadError\)") as error:
        next(audio)
    assert "awp_test" not in "".join(traceback.format_exception(error.value))
    assert len(api.requests) == 1


def test_all_parts_share_one_deadline(api, tts, monkeypatch):
    now = [0.0]
    monkeypatch.setattr(aniwaffle_api.time, "monotonic", lambda: now[0])
    api.replies.append(httpx.Response(200, content=MP3))
    audio = tts.invoke("waffle:0.1-flash-preview", "tenant", KEY, "あ" * 1200, "")
    assert next(audio) == MP3
    now[0] = 571.0
    with pytest.raises(InvokeError, match="took too long"):
        next(audio)
    assert len(api.requests) == 1


def test_stopping_closes_the_connection(api, tts):
    closed = []

    class Audio(httpx.SyncByteStream):
        def __iter__(self):
            while True:
                yield MP3

        def close(self):
            closed.append(True)

    api.replies.append(httpx.Response(200, stream=Audio()))
    audio = tts.invoke("waffle:0.1-flash-preview", "tenant", KEY, "Hi.", "")
    next(audio)
    audio.close()
    assert closed


@pytest.mark.parametrize(
    ("body", "shown"),
    [
        (b"RIFF\x00\x00\x00\x00WAVEfmt ", "still set to WAV"),
        (b"<html>Sign in</html>", "not MP3"),
        (b"\xff\xf1" + b"0" * 40, "not MP3"),
        (b"", "no audio"),
    ],
)
def test_only_mp3_is_passed_on(api, tts, body, shown):
    api.replies.append(httpx.Response(200, content=body))
    with pytest.raises(InvokeError, match=shown):
        say(tts, "Hi.")


def test_mp3_that_arrives_in_small_pieces(api, tts):
    api.replies.append(httpx.Response(200, content=(MP3[i : i + 1] for i in range(len(MP3)))))
    assert say(tts, "Hi.") == MP3


def test_audio_without_end_is_stopped(api, tts, monkeypatch):
    monkeypatch.setattr(aniwaffle_api, "MAX_AUDIO_BYTES", 100)
    api.replies.append(httpx.Response(200, content=MP3 * 3))
    with pytest.raises(InvokeError, match="more audio"):
        say(tts, "Hi.")


@pytest.mark.parametrize(
    ("status", "code", "detail", "shown"),
    [
        (401, "unauthorized", "Invalid API key or token.", "Invalid API key or token. Check your API key at"),
        (402, "insufficient_credit", "The balance is too low.", "The balance is too low. (insufficient_credit, HTTP 402"),
        (400, "invalid_voice", "x" * 5000, "x" * 500 + " (invalid_voice, HTTP 400, request rq_1)"),
        (500, "internal_error", None, "Aniwaffle could not answer. (internal_error, HTTP 500, request rq_1)"),
    ],
)  # fmt: skip
def test_the_reason_is_shown(api, tts, status, code, detail, shown):
    api.refuse(status, code, detail)
    with pytest.raises(InvokeError) as error:
        say(tts, "Hi.")
    assert str(error.value).startswith(shown)


@pytest.mark.parametrize(
    "reply",
    [
        httpx.Response(
            401, json={"code": "<html>awp_test", "detail": "a\x1b[31m\nawp_test b", "request_id": "awp_test"}
        ),
        httpx.Response(401, json={"code": ["awp_test"], "detail": {"k": "awp_test"}, "request_id": "awp_test" * 99}),
        httpx.Response(401, json={"detail": "x" * 495 + "awp_test"}),
        httpx.Response(502, text="<html>awp_test</html>"),
        httpx.Response(500, json={"detail": "oversized", "pad": "x" * 70_000}),
        httpx.Response(302, headers={"Location": "https://example.com/awp_test"}),
        httpx.ConnectError("Bearer awp_test"),
        httpx.Response(200, text="awp_test"),
        httpx.Response(200, json={"voices": "awp_test"}),
    ],
    ids=str,
)
def test_the_key_stays_private(api, tts, caplog, reply):
    api.replies += [reply, reply]
    with pytest.raises(CredentialsValidateFailedError) as error:
        tts.validate_credentials("", KEY)
    shown = "".join(traceback.format_exception(error.value))
    assert "awp_" not in shown and "\x1b" not in shown and "<html>" not in shown and "oversized" not in shown
    assert len(str(error.value)) < 700
    assert len(tts.get_tts_model_voices("waffle:0.1-preview", KEY)) == 22
    assert re.fullmatch(r"Showing the built-in voices only: Invoke\w+Error", caplog.messages[-1])
    assert {r.url.host for r in api.requests} == {"aniwaffle.com"}


def test_voice_list(api, tts):
    listed = [
        voice("own", "Aki", "unspecified"), voice("variant_1", "Other service", formats=["pcm_24000"]),
        voice("variant_2", "Other service", formats=["pcm_44100", "pcm_48000"]),
        voice("builtin_voice_051", "Maki", "prohibited"), KOHANA, voice("builtin_voice_069", "Shiho"),
        {"id": "new", "name": "No formats", "output_formats": None}, {"id": "nameless"}, {"id": 5, "name": "Five"},
        {"id": "odd", "name": "Odd", "output_formats": "pcm_24000 pcm_48000"}, None, "voice",
    ]  # fmt: skip
    api.replies.append(httpx.Response(200, json={"voices": listed}))
    names = [v["name"] for v in tts.get_tts_model_voices("waffle:0.1-preview", KEY, "en-US")]
    assert names == ["Kohana", "Shiho", "Maki (non-commercial)", "Aki", "No formats"]


@pytest.mark.parametrize("voices", [[], [voice("variant_1", "Other service", formats=[])]])
def test_a_workspace_without_voices(api, tts, voices):
    api.replies += [httpx.Response(200, json={"voices": voices})] * 2
    with pytest.raises(CredentialsValidateFailedError, match="no voice for Waffle"):
        tts.validate_credentials("", KEY)
    assert tts.get_tts_model_voices("waffle:0.1-preview", KEY)  # Dify fails on an empty list


def test_built_in_voices_when_the_list_fails(api, tts):
    api.replies.append(httpx.ConnectError("refused"))
    voices = tts.get_tts_model_voices("waffle:0.1-preview", KEY, "fr-FR")
    assert len(voices) == 22
    assert voices[0] == {"name": "Kohana", "value": "builtin_voice_068"}


def test_marketplace_entry_and_declared_version():
    provider = yaml.safe_load((ROOT / "provider/aniwaffle.yaml").read_text(encoding="utf-8"))
    manifest = yaml.safe_load((ROOT / "manifest.yaml").read_text(encoding="utf-8"))
    assert aniwaffle_api.CLIENT == f"dify/{manifest['version']}"
    assert provider["help"]["url"]["en_US"] == aniwaffle_api.KEYS_URL == (
        "https://aniwaffle.com/app/keys?utm_source=dify&utm_medium=referral&utm_campaign=integration-dify-app"
    )
    assert "utm_source=github" in (ROOT / "README.md").read_text(encoding="utf-8")
