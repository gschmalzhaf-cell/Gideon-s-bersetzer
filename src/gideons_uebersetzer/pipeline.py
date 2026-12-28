"""Übersetzungs-Pipeline: steuert den Ablauf Abschnitt für Abschnitt.

Wird von der Kommandozeile (M1/M2) und der GUI (M3) gemeinsam verwendet.
- übersetzt Chunk für Chunk mit Stützkontext (letzte 1–2 übersetzte Absätze)
- wiederholt misslungene Abschnitte bis zu zweimal, markiert sie danach als fehlgeschlagen
- sichert jeden Abschnitt sofort im JSON-Zwischenspeicher (Fortsetzen möglich)
- meldet Fortschritt inkl. Seite, Restdauer und Live-Textprobe
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import cover as cover_mod, epub_builder, intelligence, vocab_export
from .cache import STATUS_DONE, STATUS_FAILED, TranslationCache
from .pdf_reader import PdfBook
from .settings import TARGET_LANG_IDS
from .translator_base import (
    MAX_RETRIES,
    CancelledError,
    Chunk,
    build_messages,
    content_to_str,
    load_glossary,
    prompt_format_for,
    quality_check,
    sanitize_translation,
    split_into_chunks,
)

TRANSLATEGEMMA_MAX_CHUNK_WORDS = 750


def _effective_chunk_size(settings) -> int:
    """Effektive Chunk-Größe in Wörtern (schützt TranslateGemmas 2K-Token-Kontextfenster)."""
    size = int(getattr(settings, "chunk_size", 1500) or 1500)
    if prompt_format_for(settings) == "translategemma":
        return min(size, TRANSLATEGEMMA_MAX_CHUNK_WORDS)
    return size


@dataclass
class ProgressInfo:
    done: int
    total: int
    page: int
    chunk_index: int
    elapsed_seconds: float
    eta_seconds: float
    preview: str = ""


@dataclass
class RunResult:
    output_path: Path | None
    pages: int
    words: int
    chunks_total: int
    chunks_done: int
    chunks_failed: int
    duration_seconds: float
    chars_sent: int  # nur im API-Betrieb > 0
    resumed: bool
    cancelled: bool
    vocab_rows: list = field(default_factory=list)  # Glossar-basierte Vokabeln (Anki-Export)
    audio_dir: str = ""  # Hörbuch-Ordner (WAVs), falls TTS aktiv und erfolgreich


class PipelineListener:
    """ Rückrufe der Pipeline; die GUI/CLI überschreibt die gewünschten Methoden."""

    def on_start(self, total_chunks: int, resumed: bool) -> None: ...

    def on_chunk_start(self, chunk: Chunk, done: int, total: int) -> None: ...

    def on_token(self, text: str) -> None: ...  # Live-Textprobe

    def on_chunk_done(self, chunk: Chunk, translation: str | None, done: int, total: int, problem: str | None) -> None: ...

    def on_progress(self, info: ProgressInfo) -> None: ...

    def on_log(self, message: str) -> None: ...

    def on_finished(self, result: RunResult) -> None: ...


class TranslationPipeline:
    def __init__(
        self,
        book: PdfBook,
        translator,  # LocalTranslator oder ApiTranslator
        settings,
        cache: TranslationCache,
        listener: PipelineListener | None = None,
        cancel_event: threading.Event | None = None,
        glossary: list[tuple[str, str]] | None = None,
        output_path: str | Path | None = None,
        cover_png: bytes | None = None,
        retry_failed: bool = False,
        keep_cache: bool | None = None,
        cover_enabled: bool | None = None,
    ):
        self.book = book
        self.translator = translator
        self.settings = settings
        self.cache = cache
        self.listener = listener or PipelineListener()
        self.cancel_event = cancel_event or threading.Event()
        self.retry_failed = retry_failed
        self.keep_cache = (
            bool(keep_cache)
            if keep_cache is not None
            else bool(getattr(settings, "keep_cache_after_success", True))
        )
        user_glossary = glossary if glossary is not None else load_glossary(settings.glossary_path)
        self._effective_chunk_words = _effective_chunk_size(settings)
        self.chunks = split_into_chunks(book.chapters, self._effective_chunk_words)

        # Automatisches Buch-Glossar (Eigennamen/Orte vorab extrahieren, Nutzer-Glossar hat Vorrang)
        if getattr(settings, "auto_glossary", True):
            auto_entries = intelligence.extract_auto_glossary([c.text for c in self.chunks])
            self.auto_glossary_count = len(auto_entries)
            self.glossary = intelligence.merge_glossaries(user_glossary, auto_entries)
        else:
            self.auto_glossary_count = 0
            self.glossary = list(user_glossary)

        # Ausgangs- und Zielsprache bestimmen (auto -> en/fr/es/it/de, nie gleich der Zielsprache)
        sample_text = " ".join(c.text for c in self.chunks[:2])[:1800]
        self._sample_text = sample_text
        self.target_lang = getattr(settings, "target_lang", "de")
        if self.target_lang not in TARGET_LANG_IDS:
            self.target_lang = "de"
        self.source_lang = intelligence.resolve_source_language(
            getattr(settings, "source_lang", "auto"), sample_text, target_lang=self.target_lang
        )
        self.style_profile = getattr(settings, "style_profile", "literary")
        self.bilingual = bool(getattr(settings, "bilingual", False))

        # Cache-Zielsprache abgleichen (alte Caches ohne target_lang bleiben nutzbar)
        cache_lang = getattr(self.cache, "target_lang", "") or ""
        self._cache_lang_mismatch = bool(cache_lang and cache_lang != self.target_lang)
        if not cache_lang:
            self.cache.target_lang = self.target_lang

        if output_path is None:
            out_dir = settings.resolved_output_dir()
            output_path = out_dir / epub_builder.output_filename(
                book.title, bilingual=self.bilingual, target_lang=self.target_lang
            )
        self.output_path = Path(output_path)
        if cover_enabled is None:
            cover_enabled = bool(getattr(settings, "cover_enabled", True))
        self.cover_png = cover_mod.resolve_cover_png(book, cover_png) if cover_enabled else None

    def _cancelled(self) -> bool:
        return self.cancel_event.is_set()

    def _translate_single(self, text: str, chunk_index: int, context: list[str]) -> tuple[str, int]:
        """Übersetzt einen Textblock mit Qualitätsprüfung und bis zu MAX_RETRIES Wiederholungen."""
        hint = ""
        last_problem = None
        fmt = prompt_format_for(self.settings)
        relevant_glossary = intelligence.filter_relevant_glossary(self.glossary, text)
        for attempt in range(1 + MAX_RETRIES):
            if self._cancelled():
                raise CancelledError("Übersetzung abgebrochen.")
            # Beim letzten Versuch ohne vorherigen Kontext versuchen (falls dieser verwirrt hat)
            use_context = context if attempt < MAX_RETRIES else []
            messages = build_messages(
                text,
                use_context,
                relevant_glossary,
                extra_hint=hint,
                fmt=fmt,
                style_profile=self.style_profile,
                source_lang=self.source_lang,
                target_lang=self.target_lang,
            )
            # Wiederholungen deterministisch (Temperatur 0), damit ein einmaliger
            # Aussetzer nicht dreimal reproduziert wird.
            temperature = self.settings.temperature if attempt == 0 else 0.0
            result = self.translator.translate_stream(
                messages,
                temperature=temperature,
                on_token=self.listener.on_token,
                cancel_event=self.cancel_event,
            )
            if isinstance(result, tuple):
                translation, chars = result
            else:
                translation, chars = result, 0
            # defensiv: falls ein Translator content als Liste geliefert hat
            translation = content_to_str(translation)
            translation = sanitize_translation(translation)
            problem = quality_check(text, translation, source_lang=self.source_lang, target_lang=self.target_lang)
            if problem is None:
                return translation, chars
            last_problem = problem
            self.listener.on_log(
                f"Abschnitt {chunk_index + 1}: Qualitätsprüfung fehlgeschlagen ({problem}) – Versuch {attempt + 1} von {1 + MAX_RETRIES}."
            )
            tgt_name = intelligence.LANGUAGE_NAMES_DE.get(self.target_lang, self.target_lang)
            hint = (
                f"Antworte ausschließlich mit der reinen Übersetzung ({tgt_name}) des zu übersetzenden "
                "Textes – ohne Einleitung, ohne „Translation:“-Zeile, ohne Code-Fences und ohne "
                f"Anführungszeichen um den gesamten Text. Übersetze JEDEN Satz vollständig in {tgt_name}."
            )
        raise ChunkFailedError(last_problem or "Unbekannter Fehler")

    @staticmethod
    def _split_in_half(text: str) -> tuple[str, str] | None:
        """Teilt einen längeren Text sauber in zwei Hälften (an Absatz- oder Satzgrenze)."""
        paras = [p.strip() for p in text.split("\n\n") if p.strip()]
        if len(paras) >= 2:
            mid = len(paras) // 2
            return "\n\n".join(paras[:mid]), "\n\n".join(paras[mid:])
        words = text.split()
        if len(words) < 250:
            return None
        from .translator_base import _split_long_paragraph

        parts = _split_long_paragraph(text, max(120, len(words) // 2))
        if len(parts) >= 2:
            mid = len(parts) // 2
            return " ".join(parts[:mid]), " ".join(parts[mid:])
        return None

    def _translate_chunk(self, chunk: Chunk, context: list[str]) -> tuple[str, int]:
        """Ein Chunk inkl. Qualitätsprüfung, Wiederholung und automatischem Halbieren als Fallback."""
        try:
            return self._translate_single(chunk.text, chunk.index, context)
        except ChunkFailedError:
            # Nur bei größeren Abschnitten (>= 250 Wörter) als Rettungsversuch halbieren
            if chunk.word_count < 250:
                raise
            halves = self._split_in_half(chunk.text)
            if halves is None:
                raise
            left, right = halves
            self.listener.on_log(
                f"Abschnitt {chunk.index + 1}: wird zur Fehlervermeidung automatisch in zwei kleinere Teile aufgeteilt …"
            )
            t_left, c_left = self._translate_single(left, chunk.index, context)
            t_right, c_right = self._translate_single(right, chunk.index, [t_left])
            return f"{t_left}\n\n{t_right}", c_left + c_right

    def _translate_chapter_titles(self) -> tuple[dict[int, str], int]:
        """Übersetzt erkannte Kapitelüberschriften gebündelt in einem Aufruf.

        Fällt bei Fehlern oder unvollständigem Format geräuschlos auf die Original-Überschriften zurück.
        """
        indexed = [(i, ch.title.strip()) for i, ch in enumerate(self.book.chapters) if ch.title and ch.title.strip()]
        if not indexed:
            return {}, 0
        block = intelligence.build_headings_block([t for _, t in indexed])
        fmt = prompt_format_for(self.settings)
        tgt_name = intelligence.LANGUAGE_NAMES_DE.get(self.target_lang, self.target_lang)
        hint = (
            f"Übersetze jede nummerierte Kapitelüberschrift in {tgt_name} und behalte exakt das "
            "Nummerierungsformat '[1] ...', '[2] ...' zeilenweise bei."
        )
        chars_total = 0
        for attempt in range(1 + MAX_RETRIES):
            if self._cancelled():
                raise CancelledError("Übersetzung abgebrochen.")
            messages = build_messages(
                block,
                [],
                self.glossary[:10],
                extra_hint=hint,
                fmt=fmt,
                style_profile=self.style_profile,
                source_lang=self.source_lang,
                target_lang=self.target_lang,
            )
            try:
                res = self.translator.translate_stream(
                    messages,
                    temperature=0.0,
                    on_token=None,
                    cancel_event=self.cancel_event,
                )
            except CancelledError:
                raise
            except Exception:
                return {}, chars_total
            if isinstance(res, tuple):
                raw, chars = res
            else:
                raw, chars = res, 0
            chars_total += chars
            cleaned = sanitize_translation(content_to_str(raw))
            if not cleaned:
                continue
            parsed = intelligence.parse_translated_headings(cleaned, len(indexed))
            if parsed:
                mapped = {indexed[k][0]: v for k, v in parsed.items()}
                self.listener.on_log(f"{len(mapped)} Kapitelüberschrift(en) automatisch übersetzt ({tgt_name}).")
                return mapped, chars_total
            # Fallback: wenn Modell ohne Nummerierung geantwortet hat, aber Zeilenanzahl passt
            lines = [ln.strip() for ln in cleaned.splitlines() if ln.strip()]
            if len(lines) == len(indexed):
                mapped = {indexed[k][0]: lines[k] for k in range(len(indexed))}
                self.listener.on_log(f"{len(mapped)} Kapitelüberschrift(en) automatisch übersetzt ({tgt_name}).")
                return mapped, chars_total
            break
        return {}, chars_total

    def _make_summaries(self) -> dict[int, str]:
        """Erzeugt pro Kapitel eine kurze Zusammenfassung in der Zielsprache."""
        summaries: dict[int, str] = {}
        fmt = prompt_format_for(self.settings)
        tgt_name = intelligence.LANGUAGE_NAMES_DE.get(self.target_lang, self.target_lang)
        hint = (
            f"Fasse den folgenden Text (ein Kapitel eines Buches) in höchstens 5 Sätzen "
            f"auf {tgt_name} zusammen. Antworte nur mit der Zusammenfassung, ohne Einleitung."
        )
        for ci in range(len(self.book.chapters)):
            if self._cancelled():
                raise CancelledError("Übersetzung abgebrochen.")
            src = "\n\n".join(c.text for c in self.chunks if c.chapter_index == ci)
            if not src.strip():
                continue
            msgs = build_messages(
                src[:4000], [], self.glossary[:5], extra_hint=hint, fmt=fmt,
                style_profile=self.style_profile, source_lang=self.source_lang,
                target_lang=self.target_lang,
            )
            try:
                res = self.translator.translate_stream(msgs, temperature=0.0, on_token=None, cancel_event=self.cancel_event)
            except CancelledError:
                raise
            except Exception:
                continue
            raw = res[0] if isinstance(res, tuple) else res
            text = sanitize_translation(content_to_str(raw)).strip()
            if text:
                summaries[ci] = text
        if summaries:
            self.listener.on_log(f"{len(summaries)} Kapitel-Zusammenfassung(en) erstellt.")
        return summaries

    def run(self) -> RunResult:
        """Führt die Übersetzung aus. Liefert das Ergebnis; wirft CancelledError bei Abbruch."""
        started = time.monotonic()
        total = len(self.chunks)
        translations: dict[int, str | None] = {}
        chars_sent = 0

        # Vorab-Spracherkennung & Hinweise (zielsprach-abhängig)
        tgt_name = intelligence.LANGUAGE_NAMES_DE.get(self.target_lang, self.target_lang)
        if intelligence.is_likely_language(self._sample_text, self.target_lang):
            self.listener.on_log(
                f"Hinweis: Der Quelltext wirkt bereits überwiegend in der Zielsprache ({tgt_name}) – "
                "bitte prüfen, ob Dokument und Zielsprache stimmen."
            )
        else:
            lang_name = intelligence.LANGUAGE_NAMES_DE.get(self.source_lang, self.source_lang)
            self.listener.on_log(
                f"Ausgangssprache: {lang_name} → Zielsprache: {tgt_name} · Stil-Profil: {self.style_profile}"
            )
        if prompt_format_for(self.settings) == "translategemma" and int(getattr(self.settings, "chunk_size", 1500)) > TRANSLATEGEMMA_MAX_CHUNK_WORDS:
            self.listener.on_log(
                f"TranslateGemma-Kontextschutz: Abschnittsgröße auf {self._effective_chunk_words} Wörter begrenzt (2K-Token-Fenster)."
            )
        if self.auto_glossary_count:
            self.listener.on_log(
                f"Auto-Glossar: {self.auto_glossary_count} wiederkehrende Begriffe/Eigennamen erkannt."
            )

        if self._cache_lang_mismatch:
            self.listener.on_log(
                f"Hinweis: Vorhandener Zwischenspeicher war für Zielsprache „{self.cache.target_lang}“ – "
                f"Übersetzung startet neu für „{self.target_lang}“."
            )
            self.cache.chunks.clear()
            self.cache.chapter_titles.clear()
            self.cache.summaries.clear()
            self.cache.target_lang = self.target_lang

        resumed = any(
            (cached := self.cache.get(c.index)) is not None and cached.status == STATUS_DONE
            for c in self.chunks
        )
        self.listener.on_start(total, resumed)
        self.listener.on_log(
            f"{total} Abschnitte zu übersetzen"
            + (
                " (gezieltes Nachübersetzen fehlgeschlagener Abschnitte)."
                if self.retry_failed
                else (
                    " (Fortsetzung: bereits übersetzte Abschnitte werden aus dem Zwischenspeicher übernommen)."
                    if resumed
                    else "."
                )
            )
        )

        context: list[str] = []
        done = 0
        chunk_times: list[float] = []

        for chunk in self.chunks:
            if self._cancelled():
                raise CancelledError("Übersetzung abgebrochen.")
            cached = self.cache.get(chunk.index)
            if cached is not None:
                if cached.status == STATUS_DONE:
                    translations[chunk.index] = cached.translation
                    context.extend(p for p in cached.translation.split("\n\n") if p.strip())
                    context = context[-2:]
                    done += 1
                    continue
                if cached.status == STATUS_FAILED and not self.retry_failed:
                    translations[chunk.index] = None
                    done += 1
                    continue

            self.listener.on_chunk_start(chunk, done, total)
            chunk_started = time.monotonic()
            translation: str | None = None
            problem: str | None = None
            try:
                translation, chars = self._translate_chunk(chunk, context)
                chars_sent += chars
                self.cache.record(chunk.index, chunk.text, translation, STATUS_DONE)
                translations[chunk.index] = translation
                context.extend(p for p in translation.split("\n\n") if p.strip())
                context = context[-2:]
            except CancelledError:
                raise
            except ChunkFailedError as exc:
                problem = str(exc)
                self.cache.record(chunk.index, chunk.text, "", STATUS_FAILED, problem=problem)
                translations[chunk.index] = None
                self.listener.on_log(
                    f"Abschnitt {chunk.index + 1} konnte nach {1 + MAX_RETRIES} Versuchen nicht übersetzt werden "
                    f"({problem}). Er wird im EPUB mit einer Notiz versehen."
                )
            except Exception as exc:
                problem = str(exc) or exc.__class__.__name__
                self.cache.record(chunk.index, chunk.text, "", STATUS_FAILED, problem=problem)
                translations[chunk.index] = None
                self.listener.on_log(
                    f"Abschnitt {chunk.index + 1} ist fehlgeschlagen ({problem}). Er wird im EPUB mit einer Notiz versehen."
                )
            finally:
                chunk_times.append(time.monotonic() - chunk_started)
                done += 1
                elapsed = time.monotonic() - started
                remaining = total - done
                eta = (sum(chunk_times) / len(chunk_times) * remaining) if chunk_times and remaining else 0.0
                self.listener.on_chunk_done(chunk, translation, done, total, problem)
                self.listener.on_progress(
                    ProgressInfo(
                        done=done,
                        total=total,
                        page=chunk.page,
                        chunk_index=chunk.index,
                        elapsed_seconds=elapsed,
                        eta_seconds=eta,
                    )
                )

        if self._cancelled():
            raise CancelledError("Übersetzung abgebrochen.")

        chapter_titles_de, heading_chars = self._translate_chapter_titles()
        chars_sent += heading_chars

        summaries = self._make_summaries() if getattr(self.settings, "summaries", False) else None

        # Übersetzte Kapitelüberschriften & Zusammenfassungen für Post-Editing/Rebuild im Cache sichern
        self.cache.target_lang = self.target_lang
        if chapter_titles_de:
            self.cache.chapter_titles = dict(chapter_titles_de)
        if summaries:
            self.cache.summaries = dict(summaries)

        first_idx = next((i for i, ch in enumerate(self.book.chapters) if ch.title), None)
        title_de = (
            chapter_titles_de.get(first_idx)
            if first_idx is not None
            else None
        ) or self.book.first_chapter_title or self.book.title

        result = epub_builder.build_epub(
            self.book,
            self.chunks,
            translations,
            self.output_path,
            title_de=title_de,
            cover_png=self.cover_png,
            chapter_titles_de=chapter_titles_de,
            bilingual=self.bilingual,
            target_lang=self.target_lang,
            source_lang=self.source_lang,
            summaries=summaries,
        )
        # optional Hörbuch (Piper-TTS, WAV pro Kapitel) – nach dem EPUB-Export
        audio_dir = ""
        if getattr(self.settings, "tts", False):
            from . import tts

            try:
                voice_id = tts.voice_id_for_lang(self.target_lang, getattr(self.settings, "tts_voice", ""))
                speed = float(getattr(self.settings, "tts_speed", 1.0) or 1.0)
                audio_dir = str(
                    tts.synthesize_book(
                        self.book,
                        self.chunks,
                        translations,
                        self.output_path.parent / f"{self.output_path.stem} (hörbuch)",
                        voice_id=voice_id,
                        speed=speed,
                        progress_cb=lambda i, n: self.listener.on_log(f"Hörbuch: Kapitel {i}/{n} vertont."),
                        cancel_event=self.cancel_event,
                        chapter_titles=chapter_titles_de,
                    )
                )
                self.listener.on_log(f"Hörbuch fertig: {audio_dir}")
            except CancelledError:
                raise
            except tts.TtsUnavailableError as exc:
                self.listener.on_log(f"TTS übersprungen: {exc}")
            except Exception as exc:
                self.listener.on_log(f"TTS fehlgeschlagen ({exc}) – EPUB ist trotzdem fertig.")

        if result.failed_chunks == 0:
            if self.keep_cache:
                self.cache.save()
            else:
                self.cache.clear()
        else:
            self.cache.save()
            self.listener.on_log(
                f"Zwischenspeicher für {result.failed_chunks} fehlgeschlagene(n) Abschnitt(e) behalten – "
                "gezieltes Nachübersetzen möglich."
            )
        run_result = RunResult(
            output_path=result.path,
            pages=self.book.page_count,
            words=self.book.word_count,
            chunks_total=total,
            chunks_done=sum(1 for v in translations.values() if v is not None),
            chunks_failed=result.failed_chunks,
            duration_seconds=time.monotonic() - started,
            chars_sent=chars_sent,
            resumed=resumed,
            cancelled=False,
            vocab_rows=vocab_export.collect_vocab_rows(self.book, self.glossary, translations),
            audio_dir=audio_dir,
        )
        self.listener.on_finished(run_result)
        return run_result


class ChunkFailedError(Exception):
    """Ein Abschnitt blieb nach allen Versuchen ohne brauchbares Ergebnis."""


def rebuild_epub_from_cache(
    book, settings, cache, cover_png: bytes | None = None, cover_enabled: bool | None = None
) -> Path:
    """Baut das EPUB erneut aus dem Zwischenspeicher (z. B. nach Post-Editing im Dialog).

    Nutzt nur bereits erfolgreiche Übersetzungen (STATUS_DONE); fehlgeschlagene
    Abschnitte erscheinen als Notiz im EPUB. Übernimmt gespeicherte übersetzte
    Kapitelüberschriften, Zusammenfassungen und bei PDFs das Deckbild.
    """
    chunks = split_into_chunks(book.chapters, _effective_chunk_size(settings))
    translations: dict[int, str | None] = {}
    for c in chunks:
        entry = cache.get(c.index)
        translations[c.index] = entry.translation if entry is not None and entry.status == STATUS_DONE else None
    sample = " ".join(c.text for c in chunks[:2])[:1800]
    target_lang = getattr(cache, "target_lang", "") or getattr(settings, "target_lang", "de")
    if target_lang not in TARGET_LANG_IDS:
        target_lang = "de"
    source_lang = intelligence.resolve_source_language(getattr(settings, "source_lang", "auto"), sample, target_lang=target_lang)
    out_path = settings.resolved_output_dir() / epub_builder.output_filename(
        book.title, bilingual=bool(getattr(settings, "bilingual", False)), target_lang=target_lang
    )
    if cover_enabled is None:
        cover_enabled = bool(getattr(settings, "cover_enabled", True))
    cover_png = cover_mod.resolve_cover_png(book, cover_png) if cover_enabled else None
    chapter_titles_de = getattr(cache, "chapter_titles", None) or None
    summaries = getattr(cache, "summaries", None) or None
    result = epub_builder.build_epub(
        book,
        chunks,
        translations,
        out_path,
        cover_png=cover_png,
        chapter_titles_de=chapter_titles_de,
        bilingual=bool(getattr(settings, "bilingual", False)),
        target_lang=target_lang,
        source_lang=source_lang,
        summaries=summaries,
    )
    return result.path
