import json
import sys
from pathlib import Path

import httpx
import pytest
import yaml
from dify_plugin.errors.model import CredentialsValidateFailedError, InvokeError

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))

from models import aniwaffle_api
from models.script import requests_for
from models.tts.tts import AniwaffleText2SpeechModel

KEY = {"api_key": "awp_test"}
MP3 = b"\xff\xfb" + b"0" * 40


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


def test_tags_opened_or_closed_in_another_piece():
    assert requests_for("<happy>やったね！") == ["<happy>やったね！</happy>"]
    assert requests_for("行こう。</happy> またね。") == ["行こう。 またね。"]


@pytest.mark.parametrize(
    ("answer", "sent", "strict"),
    [
        ("[laughing] Hi", "[laughing] Hi", "[laughing] Hi"),
        ("See [the guide](https://x.y/a_(b)) now", "See the guide now", "See the guide now"),
        ("note [1], a < b", r"note \[1], a \< b", r"note \[1], a \< b"),
        (r"C:\dir and \[ok]", r"C:\\dir and \[ok]", r"C:\\dir and \[ok]"),
        ("[link] here", "[link] here", r"\[link] here"),
        ("<note>care</note>", "<note>care</note>", r"\<note>care\</note>"),
        ('<b>Use</b> <a href="https://x.y">care</a><br/>', "Use care", "Use care"),
    ],
)
def test_brackets(answer, sent, strict):
    assert requests_for(answer) == [sent]
    assert requests_for(answer, strict=True) == [strict]


def test_nothing_to_speak():
    assert requests_for(" \n ") == []
    assert requests_for("</whispering>") == []


@pytest.fixture
def api(monkeypatch):
    """Stands in for aniwaffle.com: answers from a list and keeps the requests."""

    class Api:
        def __init__(self):
            self.replies, self.requests = [], []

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
    monkeypatch.setattr(httpx, "get", client.get)
    monkeypatch.setattr(httpx, "stream", client.stream)
    monkeypatch.setattr(aniwaffle_api.time, "sleep", lambda seconds: None)
    return fake


@pytest.fixture
def tts():
    from dify_plugin.entities.model import AIModelEntity

    schemas = [yaml.safe_load(p.read_text()) for p in (ROOT / "models/tts").glob("waffle-*.yaml")]
    return AniwaffleText2SpeechModel([AIModelEntity(**schema) for schema in schemas])


def say(tts, text, voice="builtin_voice_051"):
    return b"".join(tts.invoke("waffle:0.1-flash-preview", "tenant", KEY, text, voice))


def test_speaks(api, tts):
    api.replies.append(httpx.Response(200, content=MP3))
    assert say(tts, "おかえり。") == MP3
    assert json.loads(api.requests[0].content) == {
        "model": "waffle:0.1-flash-preview", "voice": "builtin_voice_051",
        "input": "おかえり。", "response_format": "mp3",
    }  # fmt: skip


def test_every_call_names_the_plugin(api, tts):
    api.replies += [httpx.Response(200, content=MP3), httpx.Response(200, json={"voices": []})]
    say(tts, "Hi.")
    aniwaffle_api.list_voices("key")
    assert [r.headers["X-Aniwaffle-Client"] for r in api.requests] == ["dify/0.0.1"] * 2


def test_only_a_closing_tag_is_silent(api, tts):
    assert say(tts, "</happy>") == b""
    assert api.requests == []


def test_no_voice_means_kohana(api, tts):
    api.replies.append(httpx.Response(200, content=MP3))
    say(tts, "Hi.", voice="")
    assert json.loads(api.requests[0].content)["voice"] == "builtin_voice_068"


def test_unknown_tag_is_spoken_as_text(api, tts):
    api.refuse(400, "invalid_request", "[link] is not a Waffle tag.")
    api.replies.append(httpx.Response(200, content=MP3))
    assert say(tts, "[link] here.") == MP3
    assert api.spoken == ["[link] here.", r"\[link] here."]


def test_busy_service_is_retried(api, tts):
    api.refuse(429, "rate_limited", retryable=True, **{"Retry-After": "2"})
    api.replies.append(httpx.Response(200, content=MP3))
    assert say(tts, "Hi.") == MP3


@pytest.mark.parametrize(
    ("status", "code", "detail", "shown"),
    [
        (401, "unauthorized", "Invalid API key or token.", "Invalid API key or token. Check your API key at"),
        (402, "insufficient_credit", "The balance is too low.", "The balance is too low. (insufficient_credit"),
        (400, "invalid_voice", "x" * 5000, "x" * 600 + " (invalid_voice, request rq_1)"),
    ],
)
def test_the_reason_is_shown(api, tts, status, code, detail, shown):
    api.refuse(status, code, detail)
    with pytest.raises(InvokeError) as error:
        say(tts, "Hi.")
    assert shown in str(error.value)
    assert "awp_test" not in str(error.value)


def test_no_network(api, tts):
    api.replies.append(httpx.ConnectError("refused"))
    with pytest.raises(InvokeError, match="Could not reach aniwaffle.com"):
        say(tts, "Hi.")


def voice(id, name, use="allowed", formats=("pcm_24000", "pcm_44100", "pcm_48000")):
    return {"id": id, "name": name, "commercial_use": use, "output_formats": list(formats)}


def test_voice_list(api, tts):
    listed = [
        voice("own", "Aki"), voice("variant_1", "Other service", formats=["pcm_16000"]),
        voice("builtin_voice_051", "Maki", "prohibited"), voice("builtin_voice_068", "Kohana"),
        voice("builtin_voice_069", "Shiho"),
    ]  # fmt: skip
    api.replies.append(httpx.Response(200, json={"voices": listed}))
    names = [v["name"] for v in tts.get_tts_model_voices("waffle:0.1-preview", KEY, "en-US")]
    assert names == ["Kohana", "Shiho", "Maki (non-commercial)", "Aki"]


def test_built_in_voices_when_the_list_fails(api, tts):
    api.replies.append(httpx.ConnectError("refused"))
    voices = tts.get_tts_model_voices("waffle:0.1-preview", KEY, "fr-FR")
    assert len(voices) == 22
    assert voices[0] == {"name": "Kohana", "value": "builtin_voice_068"}


def test_key_is_checked(api, tts):
    api.refuse(401, "unauthorized", "Invalid API key or token.")
    with pytest.raises(CredentialsValidateFailedError, match="Invalid API key"):
        tts.validate_credentials("", KEY)
