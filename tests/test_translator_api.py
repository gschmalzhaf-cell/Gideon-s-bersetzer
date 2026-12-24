import json
import threading

import pytest
import requests

from gideons_uebersetzer.translator_api import ApiError, ApiTranslator
from gideons_uebersetzer.translator_base import CancelledError


class FakeStreamResponse:
    def __init__(self, status_code=200, sse_lines=(), json_body=None, text=""):
        self.status_code = status_code
        self._lines = sse_lines
        self._json_body = json_body
        self.text = text
        self.closed = False

    def iter_lines(self, decode_unicode=False):
        yield from self._lines

    def json(self):
        if self._json_body is None:
            raise ValueError("no json")
        return self._json_body

    def close(self):
        self.closed = True


def sse(*contents):
    lines = []
    for c in contents:
        lines.append("data: " + json.dumps({"choices": [{"delta": {"content": c}}]}))
    lines.append("data: [DONE]")
    return lines


def make_translator(max_retries=3, backoff_base=0.0):
    return ApiTranslator(
        api_key="test-key",
        model="mistral-small-latest",
        endpoint="https://api.mistral.ai/v1/chat/completions",
        max_retries=max_retries,
        backoff_base=backoff_base,
    )


def test_requires_api_key():
    with pytest.raises(ApiError, match="kein API-Schlüssel"):
        ApiTranslator(api_key="", model="m", endpoint="https://x")


def test_streaming_success_and_char_count(monkeypatch):
    captured = {}

    def fake_post(url, json=None, headers=None, stream=False, timeout=None):
        captured["url"] = url
        captured["headers"] = headers
        captured["payload"] = json
        resp = FakeStreamResponse(200, sse("Hallo ", "Welt", "!"))
        captured["resp"] = resp
        return resp

    monkeypatch.setattr(requests, "post", fake_post)
    tokens = []
    t = make_translator()
    text, chars = t.translate_stream(
        [{"role": "user", "content": "abcde"}], on_token=tokens.append
    )
    assert text == "Hallo Welt!"
    assert tokens == ["Hallo ", "Welt", "!"]
    assert chars == 5
    assert captured["payload"]["stream"] is True
    assert captured["payload"]["model"] == "mistral-small-latest"
    assert captured["headers"]["Authorization"] == "Bearer test-key"
    assert captured["resp"].encoding == "utf-8"


def test_http_401_german_message_no_retry(monkeypatch):
    calls = []

    def fake_post(*a, **k):
        calls.append(1)
        return FakeStreamResponse(401, json_body={"message": "bad key"})

    monkeypatch.setattr(requests, "post", fake_post)
    with pytest.raises(ApiError, match="abgelehnt"):
        make_translator().translate([{"role": "user", "content": "x"}])
    assert len(calls) == 1  # 401 darf niemals wiederholt werden


def test_http_429_and_500(monkeypatch):
    monkeypatch.setattr(requests, "post", lambda *a, **k: FakeStreamResponse(429, text="slow down"))
    with pytest.raises(ApiError, match="Zu viele Anfragen"):
        make_translator().translate([{"role": "user", "content": "x"}])
    monkeypatch.setattr(requests, "post", lambda *a, **k: FakeStreamResponse(503, text="oops"))
    with pytest.raises(ApiError, match="Serverproblem"):
        make_translator().translate([{"role": "user", "content": "x"}])


def test_transient_429_retries_then_succeeds(monkeypatch):
    from gideons_uebersetzer import translator_api

    sleeps = []
    monkeypatch.setattr(translator_api, "_sleep_cancelable", lambda delay, cancel: sleeps.append(delay))
    responses = [
        FakeStreamResponse(429, text="rate limited"),
        FakeStreamResponse(503, text="overloaded"),
        FakeStreamResponse(200, sse("Erfolg!")),
    ]
    responses[0].headers = {"Retry-After": "2"}
    idx = {"n": 0}

    def fake_post(*a, **k):
        r = responses[idx["n"]]
        idx["n"] += 1
        return r

    monkeypatch.setattr(requests, "post", fake_post)
    text, _ = make_translator(max_retries=3, backoff_base=0.5).translate([{"role": "user", "content": "x"}])
    assert text == "Erfolg!"
    assert len(sleeps) == 2
    assert sleeps[0] == 2.0  # Retry-After beachtet


def test_http_422_never_retried(monkeypatch):
    calls = []

    def fake_post(*a, **k):
        calls.append(1)
        return FakeStreamResponse(422, json_body={"message": "invalid body"})

    monkeypatch.setattr(requests, "post", fake_post)
    with pytest.raises(ApiError, match="422"):
        make_translator().translate([{"role": "user", "content": "x"}])
    assert len(calls) == 1


def test_timeout(monkeypatch):
    def fake_post(*a, **k):
        raise requests.Timeout("zeitüberschreitung")

    monkeypatch.setattr(requests, "post", fake_post)
    with pytest.raises(ApiError, match="Zeitüberschreitung"):
        make_translator().translate([{"role": "user", "content": "x"}])


def test_cancel_during_stream(monkeypatch):
    cancel = threading.Event()
    cancel.set()
    monkeypatch.setattr(requests, "post", lambda *a, **k: FakeStreamResponse(200, sse("Hallo")))
    with pytest.raises(CancelledError):
        make_translator().translate([{"role": "user", "content": "x"}], cancel_event=cancel)


def test_malformed_lines_skipped(monkeypatch):
    lines = ["data: kein-json", "data: " + json.dumps({"choices": []}), "", "data: " + json.dumps({"choices": [{"delta": {"content": "ok"}}]}), "data: [DONE]"]
    monkeypatch.setattr(requests, "post", lambda *a, **k: FakeStreamResponse(200, lines))
    text, _ = make_translator().translate([{"role": "user", "content": "x"}])
    assert text == "ok"


def test_streaming_content_as_chunk_list(monkeypatch):
    """Regression: Mistral liefert delta.content als Liste von Content-Chunks
    (Text/Referenz/Thinking). Daraus darf kein TypeError (str.join) werden."""
    chunk_list = [
        {"type": "text", "text": "Hallo "},
        {"type": "reference", "reference_ids": [0]},
        {"type": "text", "text": "Welt"},
    ]
    thinking = [{"type": "thinking", "thinking": [{"type": "text", "text": "denke..."}]}]
    lines = [
        "data: " + json.dumps({"choices": [{"delta": {"role": "assistant"}}]}),
        "data: " + json.dumps({"choices": [{"delta": {"content": chunk_list}}]}),
        "data: " + json.dumps({"choices": [{"delta": {"content": thinking}}]}),
        "data: " + json.dumps({"choices": [{"delta": {"content": "!"}}]}),
        "data: [DONE]",
    ]
    monkeypatch.setattr(requests, "post", lambda *a, **k: FakeStreamResponse(200, lines))
    tokens = []
    text, chars = make_translator().translate_stream(
        [{"role": "user", "content": "abcde"}], on_token=tokens.append
    )
    assert text == "Hallo Welt!"
    assert tokens == ["Hallo Welt", "!"]  # nur Text-Chunks, kein Thinking/Referenz
    assert chars == 5


def test_chars_sent_with_list_message_content(monkeypatch):
    """ Auch beim Senden darf content eine Chunk-Liste sein (z. B. TranslateGemma-Format)."""
    monkeypatch.setattr(requests, "post", lambda *a, **k: FakeStreamResponse(200, sse("ok")))
    messages = [
        {"role": "user", "content": [{"type": "text", "source_lang_code": "en",
                                      "target_lang_code": "de", "text": "abcde"}]}
    ]
    _text, chars = make_translator().translate(messages)
    assert chars == 5


# --- check_connection (Mistral-Verbindungstest) ---

def _models_response(ids=("mistral-small-latest", "mistral-large-latest")):
    return FakeStreamResponse(200, json_body={"data": [{"id": i} for i in ids]})


def _chat_response(content="OK"):
    return FakeStreamResponse(200, json_body={
        "choices": [{"message": {"role": "assistant", "content": content}}],
        "usage": {"prompt_tokens": 12},
    })


def test_models_endpoint_for():
    from gideons_uebersetzer.translator_api import models_endpoint_for

    assert models_endpoint_for("https://api.mistral.ai/v1/chat/completions") == "https://api.mistral.ai/v1/models"
    assert models_endpoint_for("https://api.mistral.ai/v1/chat/completions/") == "https://api.mistral.ai/v1/models"
    assert models_endpoint_for("https://proxy.example.com/custom/chat/completions") == "https://proxy.example.com/custom/v1/models"


def test_check_connection_ok(monkeypatch):
    from gideons_uebersetzer.translator_api import check_connection

    calls = []

    def fake_get(url, headers=None, timeout=None):
        calls.append(("GET", url, headers.get("Authorization")))
        return _models_response()

    def fake_post(url, json=None, headers=None, timeout=None, stream=False):
        calls.append(("POST", url, json["model"], json["max_tokens"]))
        assert json["stream"] is False
        return _chat_response()

    monkeypatch.setattr(requests, "get", fake_get)
    monkeypatch.setattr(requests, "post", fake_post)
    res = check_connection("key", "mistral-large-latest", "https://api.mistral.ai/v1/chat/completions")
    assert res.ok
    assert "mistral-large-latest" in res.message
    assert "2 Modelle" in res.details
    assert calls[0] == ("GET", "https://api.mistral.ai/v1/models", "Bearer key")
    assert ("POST", "https://api.mistral.ai/v1/chat/completions", "mistral-large-latest", 8) in calls


def test_check_connection_ok_with_chunk_list_answer(monkeypatch):
    """Mini-Testaufruf mit content als Content-Chunk-Liste darf nicht crashen."""
    from gideons_uebersetzer.translator_api import check_connection

    monkeypatch.setattr(requests, "get", lambda *a, **k: _models_response())
    monkeypatch.setattr(requests, "post", lambda *a, **k: _chat_response([{"type": "text", "text": "OK"}]))
    res = check_connection("key", "mistral-small-latest", "https://api.mistral.ai/v1/chat/completions")
    assert res.ok
    assert "OK" in res.message


def test_check_connection_no_key():
    from gideons_uebersetzer.translator_api import check_connection

    res = check_connection("", "m", "https://api.mistral.ai/v1/chat/completions")
    assert not res.ok
    assert "kein API-Schl\u00fcssel" in res.message


def test_check_connection_401(monkeypatch):
    from gideons_uebersetzer.translator_api import check_connection

    monkeypatch.setattr(requests, "get", lambda *a, **k: FakeStreamResponse(401, json_body={"message": "bad key"}))
    res = check_connection("bad", "m", "https://api.mistral.ai/v1/chat/completions")
    assert not res.ok
    assert "401" in res.message


def test_check_connection_unreachable(monkeypatch):
    from gideons_uebersetzer.translator_api import check_connection

    def fake_get(*a, **k):
        raise requests.ConnectionError("no route to host")

    monkeypatch.setattr(requests, "get", fake_get)
    res = check_connection("key", "m", "https://api.mistral.ai/v1/chat/completions")
    assert not res.ok
    assert "nicht erreichbar" in res.message


def test_check_connection_timeout(monkeypatch):
    from gideons_uebersetzer.translator_api import check_connection

    def fake_get(*a, **k):
        raise requests.Timeout("slow")

    monkeypatch.setattr(requests, "get", fake_get)
    res = check_connection("key", "m", "https://api.mistral.ai/v1/chat/completions")
    assert not res.ok
    assert "Zeit\u00fcberschreitung" in res.message


def test_check_connection_unknown_model_lists_available(monkeypatch):
    from gideons_uebersetzer.translator_api import check_connection

    monkeypatch.setattr(requests, "get", lambda *a, **k: _models_response(("mistral-small-latest",)))
    monkeypatch.setattr(requests, "post", lambda *a, **k: FakeStreamResponse(404, json_body={"message": "model not found"}))
    res = check_connection("key", "gibts-nicht", "https://api.mistral.ai/v1/chat/completions")
    assert not res.ok
    assert "nicht verf\u00fcgbar" in res.message
    assert "mistral-small-latest" in res.details  # verfügbare Modelle als Hilfe
