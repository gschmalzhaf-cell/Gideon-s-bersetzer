import sys
import types
from pathlib import Path

from gideons_uebersetzer import tts


def _install_fake_piper(monkeypatch, tmp_path):
    """Fake-piper-Modul + bereits vorhandene Stimme (kein Netz)."""
    mod = types.ModuleType("piper")

    class SynthesisConfig:
        def __init__(self, **kw):
            self.kw = kw

    class PiperVoice:
        @staticmethod
        def load(model_path, **kw):
            assert Path(model_path).is_file()
            return PiperVoice()

        def synthesize_wav(self, text, wav_file, syn_config=None):
            assert text.strip()
            wav_file.setnchannels(1)
            wav_file.setsampwidth(2)
            wav_file.setframerate(22050)
            wav_file.writeframes(b"RIFF-fake-wav")

    mod.PiperVoice = PiperVoice
    mod.SynthesisConfig = SynthesisConfig
    monkeypatch.setitem(sys.modules, "piper_tts", None)
    monkeypatch.setitem(sys.modules, "piper", mod)
    monkeypatch.setattr(tts, "piper_available", lambda: True)
    voice = tmp_path / "voices" / "de_DE-thorsten-medium"
    voice.mkdir(parents=True)
    (voice / "de_DE-thorsten-medium.onnx").write_bytes(b"x")
    (voice / "de_DE-thorsten-medium.onnx.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(tts, "voices_dir", lambda: tmp_path / "voices")
    return mod


def test_voice_id_for_lang_defaults():
    assert tts.voice_id_for_lang("de") == "de_DE-thorsten-medium"
    assert tts.voice_id_for_lang("en") == "en_US-lessac-medium"
    assert tts.voice_id_for_lang("de", "custom-x-high") == "custom-x-high"


def test_voice_files_paths():
    onnx, js = tts._voice_files("de_DE-thorsten-medium")
    assert onnx == "de/de_DE/thorsten/medium/de_DE-thorsten-medium.onnx"
    assert js == "de/de_DE/thorsten/medium/de_DE-thorsten-medium.onnx.json"


def test_piper_unavailable_raises(monkeypatch):
    monkeypatch.setattr(tts, "piper_available", lambda: False)
    try:
        tts.ensure_voice("de_DE-thorsten-medium")
        raise AssertionError("sollte TtsUnavailableError werfen")
    except tts.TtsUnavailableError as exc:
        assert "piper-tts" in str(exc)


def test_synthesize_text_writes_wav(monkeypatch, tmp_path):
    _install_fake_piper(monkeypatch, tmp_path)
    out = tts.synthesize_text("Hallo Welt.", tmp_path / "out.wav", "de_DE-thorsten-medium", speed=1.5)
    data = out.read_bytes()
    assert out.is_file() and data.startswith(b"RIFF") and b"fake-wav" in data


def test_synthesize_text_prefers_piper_tts_package(monkeypatch, tmp_path):
    """Piper >= 1.9.0 nutzt den Paketnamen piper_tts und SynthesisConfig.sentence_silence."""
    mod = types.ModuleType("piper_tts")
    seen_cfg = []

    class SynthesisConfig:
        def __init__(self, length_scale=1.0, sentence_silence=0.0):
            self.length_scale = length_scale
            self.sentence_silence = sentence_silence

    class PiperVoice:
        @staticmethod
        def load(model_path, **kw):
            assert Path(model_path).is_file()
            return PiperVoice()

        def synthesize_wav(self, text, wav_file, syn_config=None):
            seen_cfg.append(syn_config)
            wav_file.setnchannels(1)
            wav_file.setsampwidth(2)
            wav_file.setframerate(22050)
            wav_file.writeframes(b"RIFF-new-piper")

    mod.PiperVoice = PiperVoice
    mod.SynthesisConfig = SynthesisConfig
    monkeypatch.setitem(sys.modules, "piper_tts", mod)
    monkeypatch.setitem(sys.modules, "piper", None)
    monkeypatch.setattr(tts, "piper_available", lambda: True)
    voice = tmp_path / "voices" / "de_DE-thorsten-medium"
    voice.mkdir(parents=True)
    (voice / "de_DE-thorsten-medium.onnx").write_bytes(b"x")
    (voice / "de_DE-thorsten-medium.onnx.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(tts, "voices_dir", lambda: tmp_path / "voices")

    out = tts.synthesize_text("Hallo neue Welt.", tmp_path / "out_new.wav", "de_DE-thorsten-medium", speed=1.0)
    assert out.is_file()
    assert seen_cfg and seen_cfg[0].sentence_silence == 0.2


def test_ensure_voice_uses_hf_nested_download_path(monkeypatch, tmp_path):
    """Regression: hf_hub_download(..., local_dir=dest) legt Unterordner an – ensure_voice muss den echten Pfad liefern."""
    import huggingface_hub

    monkeypatch.setattr(tts, "piper_available", lambda: True)
    monkeypatch.setattr(tts, "voices_dir", lambda: tmp_path / "voices")
    downloaded_calls = []

    def fake_download(repo_id, filename, revision=None, local_dir=None):
        downloaded_calls.append(filename)
        target = Path(local_dir) / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"voice-data")
        return str(target)

    monkeypatch.setattr(huggingface_hub, "hf_hub_download", fake_download)
    model_path = tts.ensure_voice("de_DE-thorsten-medium")
    assert model_path.is_file()
    assert model_path.with_name(model_path.name + ".json").is_file()
    assert len(downloaded_calls) == 2


def test_synthesize_book_chapters_and_playlist(monkeypatch, tmp_path, sample_pdf):
    _install_fake_piper(monkeypatch, tmp_path)
    from gideons_uebersetzer import pdf_reader
    from gideons_uebersetzer.translator_base import split_into_chunks

    book = pdf_reader.extract_book(sample_pdf)
    chunks = split_into_chunks(book.chapters, 60)
    translations = {c.index: f"Kapiteltext Nummer {c.index}." for c in chunks}
    out_dir = tmp_path / "hörbuch"
    progress = []
    result = tts.synthesize_book(
        book, chunks, translations, out_dir, "de_DE-thorsten-medium",
        progress_cb=lambda i, n: progress.append((i, n)),
        chapter_titles={0: "Erstes Kapitel"},
    )
    wavs = sorted(result.glob("*.wav"))
    assert wavs, "pro Kapitel eine WAV"
    assert any("Erstes Kapitel" in w.name for w in wavs)
    m3u = (result / "playlist.m3u").read_text(encoding="utf-8")
    assert m3u.startswith("#EXTM3U") and m3u.count(".wav") == len(wavs)
    assert progress and progress[-1] == (len(book.chapters), len(book.chapters))


def test_synthesize_book_cancel(monkeypatch, tmp_path, sample_pdf):
    import threading
    import pytest

    _install_fake_piper(monkeypatch, tmp_path)
    from gideons_uebersetzer import pdf_reader
    from gideons_uebersetzer.translator_base import CancelledError, split_into_chunks

    book = pdf_reader.extract_book(sample_pdf)
    chunks = split_into_chunks(book.chapters, 60)
    translations = {c.index: f"Kapiteltext {c.index}." for c in chunks}
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(CancelledError):
        tts.synthesize_book(book, chunks, translations, tmp_path / "hb", "de_DE-thorsten-medium", cancel_event=cancel)
