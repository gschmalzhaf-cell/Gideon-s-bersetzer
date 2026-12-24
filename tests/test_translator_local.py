"""Tests fuer LocalTranslator ohne echtes Modell (Fake-LLM via __new__)."""

from gideons_uebersetzer.translator_local import LocalTranslator


class FakeLlm:
    def __init__(self, chunks):
        self._chunks = chunks
        self.calls = []

    def create_chat_completion(self, messages, temperature, max_tokens, stream):
        self.calls.append({"messages": messages, "temperature": temperature, "max_tokens": max_tokens, "stream": stream})
        return iter(self._chunks)


def _translator_with_llm(llm):
    # __init__ braucht Modelldatei + llama_cpp – fuer den Stream-Test nicht noetig
    t = LocalTranslator.__new__(LocalTranslator)
    t.llm = llm
    return t


def test_translate_stream_joins_text_chunks_only():
    """Regression: delta.content als Liste von Content-Chunks darf keinen
    TypeError (str.join) werfen – nur Text-Chunks landen im Ergebnis."""
    chunks = [
        {"choices": [{"delta": {"content": [{"type": "text", "text": "Hallo "}, {"type": "reference", "reference_ids": [0]}]}}]},
        {"choices": [{"delta": {"content": [{"type": "thinking", "thinking": [{"type": "text", "text": "hm"}]}]}}]},
        {"choices": [{"delta": {"content": "Welt"}}]},
    ]
    t = _translator_with_llm(FakeLlm(chunks))
    tokens = []
    # message content als Liste (TranslateGemma-Format) wird korrekt gezaehlt
    text = t.translate_stream(
        [{"role": "user", "content": [{"type": "text", "source_lang_code": "en", "target_lang_code": "de", "text": "Hello world"}]}],
        temperature=0.3,
        on_token=tokens.append,
    )
    assert text == "Hallo Welt"
    assert tokens == ["Hallo ", "Welt"]
    call = t.llm.calls[0]
    assert call["stream"] is True
    assert call["max_tokens"] >= 1024


def test_translate_stream_plain_strings():
    chunks = [
        {"choices": [{"delta": {"content": "Ein "}}]},
        {"choices": [{"delta": {"content": None}}]},
        {"choices": [{"delta": {"content": "Satz."}}]},
    ]
    t = _translator_with_llm(FakeLlm(chunks))
    assert t.translate_stream([{"role": "user", "content": "abc"}], temperature=0.0) == "Ein Satz."


def test_llama_loadable_frozen_uses_probe_flag(monkeypatch):
    import sys

    from gideons_uebersetzer import translator_local

    seen = []

    class R:
        returncode = 0

    def fake_run(cmd, **kwargs):
        seen.append((cmd, kwargs))
        return R()

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(translator_local.subprocess, "run", fake_run)
    assert translator_local.llama_loadable() is True
    assert seen and seen[0][0] == [sys.executable, "--probe-llama"]


def test_app_probe_llama_fast_path(monkeypatch):
    import sys
    import types

    from gideons_uebersetzer import app

    monkeypatch.setattr(sys, "argv", ["Gideons-Uebersetzer", "--probe-llama"])
    monkeypatch.setitem(sys.modules, "llama_cpp", types.ModuleType("llama_cpp"))
    assert app.main() == 0

    monkeypatch.setitem(sys.modules, "llama_cpp", None)
    assert app.main() == 1


def test_local_translator_close_calls_llm_close():
    closed = []

    class CloseableLlm(FakeLlm):
        def close(self):
            closed.append(True)

    t = _translator_with_llm(CloseableLlm([]))
    t.close()
    assert closed == [True]
    assert not hasattr(t, "llm")
