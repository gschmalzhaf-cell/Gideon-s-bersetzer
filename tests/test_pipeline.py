import threading

import pytest

from gideons_uebersetzer import pdf_reader, settings as settings_mod
from gideons_uebersetzer.cache import TranslationCache
from gideons_uebersetzer.pipeline import (
    CancelledError,
    PipelineListener,
    TranslationPipeline,
)
from gideons_uebersetzer.translator_base import CancelledError as BaseCancelled


class ScriptedTranslator:
    """Übersetzt auf Basis des erkannten Quelltexts (enthält 'Abschnitt N')."""

    _streams = True

    def __init__(self, behavior="ok"):
        self.behavior = behavior
        self.attempts: dict[str, int] = {}
        self.sent_chars = 0

    def translate_stream(self, messages, temperature, on_token=None, cancel_event=None):
        source = messages[1]["content"]
        self.sent_chars += len(source)
        key = source.split('"""')[1]  # nur der Quelltext, unabhängig vom Retry-Hinweis
        self.attempts[key] = self.attempts.get(key, 0) + 1
        if cancel_event is not None and cancel_event.is_set():
            raise BaseCancelled()
        n = self.attempts[key]
        if self.behavior == "always_fail":
            return "Hier ist die Übersetzung: kaputt", 0
        if self.behavior == "fail_twice":
            if n <= 2:
                return "", 0  # leere Antwort -> Qualitätsprüfung schlägt fehl
        if "Abschnitt 1" in source and self.behavior == "short":
            return "kurz", 0
        text = ("Deutscher Übersetzungstext für diesen Abschnitt. " * 12)[:400]
        if on_token:
            on_token(text[:50])
            on_token(text[50:])
        return text, self.sent_chars


def _make_pipeline(tmp_path, sample_pdf, translator, cache=None, listener=None):
    book = pdf_reader.extract_book(sample_pdf)
    s = settings_mod.Settings(chunk_size=40, output_dir=str(tmp_path))
    if cache is None:
        cache = TranslationCache(sample_pdf, TranslationCache.cache_file_for(sample_pdf, tmp_path))
    pipe = TranslationPipeline(
        book=book,
        translator=translator,
        settings=s,
        cache=cache,
        listener=listener or PipelineListener(),
        cancel_event=threading.Event(),
    )
    return pipe, book


def test_pipeline_full_run(tmp_path, sample_pdf):
    pipe, book = _make_pipeline(tmp_path, sample_pdf, ScriptedTranslator())
    result = pipe.run()
    assert result.output_path.is_file()
    assert result.chunks_failed == 0
    assert result.chunks_done == result.chunks_total
    assert result.pages == book.page_count
    assert result.words == book.word_count
    assert result.duration_seconds >= 0
    assert result.chars_sent > 0  # Zeichenzählung (API-Betrieb) läuft mit
    # Zwischenspeicher bleibt standardmäßig für Post-Editing/Rebuild erhalten (keep_cache_after_success=True)
    assert pipe.cache.cache_file.is_file()


def test_pipeline_cover_setting_disables_cover(tmp_path, sample_pdf):
    import zipfile

    book = pdf_reader.extract_book(sample_pdf)
    s = settings_mod.Settings(chunk_size=40, output_dir=str(tmp_path), cover_enabled=False)
    cache = TranslationCache(sample_pdf, TranslationCache.cache_file_for(sample_pdf, tmp_path))
    pipe = TranslationPipeline(
        book=book, translator=ScriptedTranslator(), settings=s, cache=cache, cancel_event=threading.Event()
    )
    assert pipe.cover_png is None
    result = pipe.run()
    with zipfile.ZipFile(result.output_path) as zf:
        assert not any("cover" in name for name in zf.namelist())


def test_pipeline_clears_cache_when_disabled(tmp_path, sample_pdf):
    book = pdf_reader.extract_book(sample_pdf)
    s = settings_mod.Settings(chunk_size=40, output_dir=str(tmp_path), keep_cache_after_success=False)
    cache = TranslationCache(sample_pdf, TranslationCache.cache_file_for(sample_pdf, tmp_path))
    pipe = TranslationPipeline(
        book=book, translator=ScriptedTranslator(), settings=s, cache=cache, cancel_event=threading.Event()
    )
    result = pipe.run()
    assert result.chunks_failed == 0
    assert not pipe.cache.cache_file.exists()


def test_pipeline_retries_then_succeeds(tmp_path, sample_pdf):
    pipe, _ = _make_pipeline(tmp_path, sample_pdf, ScriptedTranslator("fail_twice"))
    result = pipe.run()
    assert result.chunks_failed == 0
    # jeder Chunk wurde 3x versucht (2 Fehlschläge + Erfolg)
    assert all(n == 3 for n in pipe.translator.attempts.values())


def test_pipeline_marks_failed_after_retries(tmp_path, sample_pdf):
    listener = PipelineListener()
    pipe, _ = _make_pipeline(tmp_path, sample_pdf, ScriptedTranslator("always_fail"), listener=listener)
    result = pipe.run()
    assert result.chunks_failed == result.chunks_total
    assert result.chunks_done == 0
    # Notiz landet im EPUB
    import zipfile

    with zipfile.ZipFile(result.output_path) as zf:
        all_html = b"".join(zf.read(n) for n in zf.namelist() if n.endswith(".xhtml"))
    assert "konnte nicht übersetzt werden" in all_html.decode("utf-8")


def test_pipeline_resume_from_cache(tmp_path, sample_pdf):
    cache = TranslationCache(sample_pdf, TranslationCache.cache_file_for(sample_pdf, tmp_path), tool="offline")
    # ersten Lauf: bricht nach dem ersten Chunk ab
    pipe, book = _make_pipeline(tmp_path, sample_pdf, ScriptedTranslator(), cache=cache)

    class CancellingListener(PipelineListener):
        def __init__(self):
            self.count = 0

        def on_chunk_done(self, chunk, translation, done, total, problem):
            self.count += 1
            if self.count == 1:
                pipe.cancel_event.set()

    listener = CancellingListener()
    pipe.listener = listener
    with pytest.raises(CancelledError):
        pipe.run()
    assert cache.cache_file.is_file()
    assert cache.done_count == 1

    # zweiter Lauf: lädt Cache, übersetzt den Rest
    loaded = TranslationCache.load(sample_pdf, base_dir=tmp_path)
    assert loaded is not None and loaded.done_count == 1
    pipe2, _ = _make_pipeline(tmp_path, sample_pdf, ScriptedTranslator(), cache=loaded)
    result = pipe2.run()
    assert result.resumed is True
    assert result.chunks_done == result.chunks_total
    assert result.output_path.is_file()


def test_pipeline_cancel_via_event(tmp_path, sample_pdf):
    pipe, _ = _make_pipeline(tmp_path, sample_pdf, ScriptedTranslator())
    pipe.cancel_event.set()
    with pytest.raises(CancelledError):
        pipe.run()


def test_pipeline_sanitizes_marker_answers(tmp_path, sample_pdf):
    class MarkerTranslator:
        def translate_stream(self, messages, temperature, on_token=None, cancel_event=None):
            text = ("Deutscher Übersetzungstext für diesen Abschnitt. " * 12)[:400]
            return f'Translation:\n"""\n{text}\n"""', 0

    pipe, _book = _make_pipeline(tmp_path, sample_pdf, MarkerTranslator())
    result = pipe.run()
    assert result.chunks_failed == 0
    assert result.chunks_done == result.chunks_total


def test_pipeline_retry_uses_temperature_zero(tmp_path, sample_pdf):
    temps = []

    class FlakyTranslator:
        def __init__(self):
            self.n = 0

        def translate_stream(self, messages, temperature, on_token=None, cancel_event=None):
            temps.append(temperature)
            self.n += 1
            if self.n == 1:
                return "", 0  # leere Antwort -> Qualitätsprüfung schlägt fehl -> Retry
            return ("Deutscher Text für den Abschnitt. " * 20)[:400], 0

    pipe, _book = _make_pipeline(tmp_path, sample_pdf, FlakyTranslator())
    result = pipe.run()
    assert result.chunks_failed == 0
    assert temps[0] == 0.3  # erster Versuch mit eingestellter Temperatur
    assert temps[1] == 0.0  # Retry deterministisch


def test_pipeline_uses_translategemma_prompt_format(tmp_path, sample_pdf):
    seen = []

    class InspectTranslator:
        def translate_stream(self, messages, temperature, on_token=None, cancel_event=None):
            seen.append(messages)
            return ("Deutscher Text für den Abschnitt. " * 20)[:400], 0

    s = settings_mod.Settings(chunk_size=40, output_dir=str(tmp_path), hf_filename="translategemma-12b-it.Q4_K_M.gguf")
    book = pdf_reader.extract_book(sample_pdf)
    cache = TranslationCache(sample_pdf, TranslationCache.cache_file_for(sample_pdf, tmp_path))
    pipe = TranslationPipeline(book=book, translator=InspectTranslator(), settings=s, cache=cache,
                               listener=PipelineListener(), cancel_event=threading.Event())
    result = pipe.run()
    assert result.chunks_failed == 0
    assert seen and all(m[0]["role"] == "user" and isinstance(m[0]["content"], list) for m in seen)


def test_pipeline_api_mode_uses_plain_string_content(tmp_path, sample_pdf):
    seen = []

    class InspectTranslator:
        def translate_stream(self, messages, temperature, on_token=None, cancel_event=None):
            seen.append(messages)
            return ("Deutscher Text für den Abschnitt. " * 20)[:400], 0

    s = settings_mod.Settings(tool="api", chunk_size=40, output_dir=str(tmp_path), hf_filename="translategemma-12b-it.Q4_K_M.gguf")
    book = pdf_reader.extract_book(sample_pdf)
    cache = TranslationCache(sample_pdf, TranslationCache.cache_file_for(sample_pdf, tmp_path))
    pipe = TranslationPipeline(book=book, translator=InspectTranslator(), settings=s, cache=cache,
                               listener=PipelineListener(), cancel_event=threading.Event())
    result = pipe.run()
    assert result.chunks_failed == 0
    assert seen and all(len(m) == 2 and m[0]["role"] == "system" for m in seen)
    assert all(isinstance(m[1]["content"], str) for m in seen)


def test_pipeline_summaries_and_vocab_rows(tmp_path, sample_pdf):
    import zipfile

    book = pdf_reader.extract_book(sample_pdf)
    s = settings_mod.Settings(chunk_size=40, output_dir=str(tmp_path), summaries=True, auto_glossary=False)
    cache = TranslationCache(sample_pdf, TranslationCache.cache_file_for(sample_pdf, tmp_path))
    pipe = TranslationPipeline(
        book=book, translator=ScriptedTranslator(), settings=s, cache=cache, cancel_event=threading.Event()
    )
    result = pipe.run()
    assert isinstance(result.vocab_rows, list)
    with zipfile.ZipFile(result.output_path) as zf:
        assert "EPUB/chap_summaries.xhtml" in zf.namelist()
        content = zf.read("EPUB/chap_summaries.xhtml").decode("utf-8")
        assert "Zusammenfassungen" in content


def test_rebuild_epub_from_cache(tmp_path, sample_pdf):
    import zipfile

    from gideons_uebersetzer.pipeline import rebuild_epub_from_cache

    book = pdf_reader.extract_book(sample_pdf)
    s = settings_mod.Settings(chunk_size=40, output_dir=str(tmp_path), auto_glossary=False)
    cache = TranslationCache(sample_pdf, TranslationCache.cache_file_for(sample_pdf, tmp_path))
    pipe = TranslationPipeline(
        book=book, translator=ScriptedTranslator(), settings=s, cache=cache, cancel_event=threading.Event()
    )
    result = pipe.run()
    assert result.chunks_failed == 0
    # Cache bleibt nach erfolgreichem Lauf erhalten -> editieren + neu bauen inkl. Metadaten/Cover
    from gideons_uebersetzer.cache import STATUS_DONE

    loaded = TranslationCache.load(sample_pdf, base_dir=tmp_path)
    assert loaded is not None
    loaded.chapter_titles = {0: "Übersetzter Kapiteltitel"}
    loaded.summaries = {0: "Gespeicherte Zusammenfassung."}
    for c in pipe.chunks:
        loaded.record(c.index, c.text, f"Editierter Text {c.index}.", STATUS_DONE)
    loaded.save()
    out = rebuild_epub_from_cache(book, s, loaded)
    assert out.is_file() and out.name.endswith("(deutsch).epub")
    with zipfile.ZipFile(out) as zf:
        names = set(zf.namelist())
        chap0 = zf.read("EPUB/chap_0.xhtml").decode("utf-8")
        assert "Editierter Text" in chap0
        assert "Übersetzter Kapiteltitel" in chap0
        assert "EPUB/chap_summaries.xhtml" in names
        assert "Gespeicherte Zusammenfassung." in zf.read("EPUB/chap_summaries.xhtml").decode("utf-8")
        assert any("cover" in n for n in names)

    s.cover_enabled = False
    out = rebuild_epub_from_cache(book, s, loaded)
    with zipfile.ZipFile(out) as zf:
        assert not any("cover" in name for name in zf.namelist())


def test_pipeline_tts_audio_dir(monkeypatch, tmp_path, sample_pdf):
    from test_tts import _install_fake_piper

    _install_fake_piper(monkeypatch, tmp_path)
    book = pdf_reader.extract_book(sample_pdf)
    s = settings_mod.Settings(chunk_size=40, output_dir=str(tmp_path), tts=True, auto_glossary=False)
    cache = TranslationCache(sample_pdf, TranslationCache.cache_file_for(sample_pdf, tmp_path))
    pipe = TranslationPipeline(
        book=book, translator=ScriptedTranslator(), settings=s, cache=cache, cancel_event=threading.Event()
    )
    result = pipe.run()
    assert result.audio_dir
    from pathlib import Path

    adir = Path(result.audio_dir)
    assert adir.is_dir() and list(adir.glob("*.wav")) and (adir / "playlist.m3u").is_file()


def test_pipeline_normalizes_list_translation_result(tmp_path, sample_pdf):
    """Regression zu 'sequence item 0: expected str instance, list found':
    Liefert ein Translator das Ergebnis als Content-Chunk-Liste, darf die
    Pipeline nicht mit TypeError abstuerzen, sondern normalisiert zu Text."""

    class ListTranslator:
        def translate_stream(self, messages, temperature, on_token=None, cancel_event=None):
            return [{"type": "text", "text": "Deutscher Text fuer den Abschnitt. " * 20}], 0

    pipe, _book = _make_pipeline(tmp_path, sample_pdf, ListTranslator())
    result = pipe.run()
    assert result.chunks_failed == 0
    assert result.chunks_done == result.chunks_total


def test_pipeline_make_summaries_reraises_cancelled(tmp_path, sample_pdf):
    class CancelOnSummaryTranslator:
        def translate_stream(self, messages, temperature, on_token=None, cancel_event=None):
            if "Fasse den folgenden Text" in messages[-1]["content"]:
                raise BaseCancelled("abgebrochen")
            return ("Deutscher Text für den Abschnitt. " * 20)[:400], 0

    book = pdf_reader.extract_book(sample_pdf)
    s = settings_mod.Settings(chunk_size=40, output_dir=str(tmp_path), summaries=True, auto_glossary=False)
    cache = TranslationCache(sample_pdf, TranslationCache.cache_file_for(sample_pdf, tmp_path))
    pipe = TranslationPipeline(
        book=book, translator=CancelOnSummaryTranslator(), settings=s, cache=cache, cancel_event=threading.Event()
    )
    with pytest.raises(CancelledError):
        pipe.run()


def test_pipeline_translategemma_caps_chunk_words(tmp_path):
    from gideons_uebersetzer.pdf_reader import Chapter, Paragraph, PdfBook

    long_para = " ".join(f"Word{i}." for i in range(1200))
    book = PdfBook(path=tmp_path / "b.pdf", title="B", author="A", page_count=1,
                   chapters=[Chapter(title="Ch 1", paragraphs=[Paragraph(long_para, 1)])])
    s = settings_mod.Settings(chunk_size=1500, output_dir=str(tmp_path), hf_filename="translategemma-12b-it.Q4_K_M.gguf")
    cache = TranslationCache(tmp_path / "b.pdf", tmp_path / "c.json")
    pipe = TranslationPipeline(book=book, translator=ScriptedTranslator(), settings=s, cache=cache)
    assert pipe._effective_chunk_words == 750
    assert len(pipe.chunks) >= 2


def test_pipeline_target_lang_warning_matches_target(tmp_path):
    from gideons_uebersetzer.pdf_reader import Chapter, Paragraph, PdfBook

    german_text = (
        "Der schnelle braune Fuchs springt über den faulen Hund und läuft durch den Wald "
        "mit seinen Freunden bis in die Nacht hinein, weil er nicht mehr warten kann."
    )
    book = PdfBook(path=tmp_path / "de.pdf", title="DE", author="A", page_count=1,
                   chapters=[Chapter(title="Kapitel 1", paragraphs=[Paragraph(german_text, 1)])])
    logs = []

    class LogListener(PipelineListener):
        def on_log(self, msg):
            logs.append(msg)

    class EnTranslator:
        def translate_stream(self, messages, temperature, on_token=None, cancel_event=None):
            return "The quick brown fox jumps over the lazy dog and runs through the forest with friends.", 0

    s = settings_mod.Settings(source_lang="de", target_lang="en", output_dir=str(tmp_path), auto_glossary=False)
    cache = TranslationCache(tmp_path / "de.pdf", tmp_path / "c.json")
    pipe = TranslationPipeline(book=book, translator=EnTranslator(), settings=s, cache=cache, listener=LogListener())
    pipe.run()
    assert not any("wirkt bereits überwiegend" in m for m in logs)
