"""Post-Editing-Dialog: übersetzte Abschnitte nachbearbeiten, EPUB neu erzeugen,
plus nicht-blockierende KI-Recherche zu markierten Begriffen (Eigenname/Lehnwort/Slang/Fachbegriff …).

Öffnet den Zwischenspeicher (cache) eines Dokuments, erlaubt das Editieren einzelner
Übersetzungen und baut das EPUB anschließend ohne Neu-Übersetzung neu.
"""

from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QThread, Signal
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from . import document_reader, epub_check, intelligence
from .cache import STATUS_DONE, TranslationCache
from .pipeline import _effective_chunk_size, rebuild_epub_from_cache
from .settings import Settings, app_data_dir, save_settings
from .translator_base import sanitize_translation


def _adapt_messages_for_translator(messages: list[dict], translator, settings: Settings) -> list[dict]:
    """Vermeidet system-Role für TranslateGemma-Templates, die nur user/assistant erlauben."""
    fmt = getattr(translator, "prompt_format", "")
    is_tg = fmt == "translategemma" or (
        settings.tool != "api" and "translategemma" in settings.resolved_model_path().name.lower()
    )
    if not is_tg:
        return messages
    sys_parts = [m["content"] for m in messages if m.get("role") == "system"]
    user_parts = [m["content"] for m in messages if m.get("role") != "system"]
    combined = "\n\n".join([*sys_parts, *user_parts]).strip()
    return [{"role": "user", "content": combined}]


class _ResearchWorker(QObject):
    """Führt die KI-Begriffsrecherche im Hintergrund aus, damit das Fenster bedienbar bleibt."""

    finished = Signal(str, str, dict)  # term, src_lang, parsed
    failed = Signal(str)

    def __init__(self, term: str, source_text: str, settings: Settings):
        super().__init__()
        self.term = term
        self.source_text = source_text
        self.settings = settings
        self.cancel_event = threading.Event()

    def cancel(self) -> None:
        self.cancel_event.set()

    def _make_translator(self):
        if self.settings.tool == "api":
            if not self.settings.online_enabled:
                raise RuntimeError(
                    "Online-Betrieb ist ausgeschaltet – Recherche über API nicht möglich. "
                    "Bitte Offline-Modell verwenden oder Online-Betrieb einschalten."
                )
            from .translator_api import ApiTranslator

            return ApiTranslator(
                self.settings.api_key,
                self.settings.api_model,
                self.settings.api_endpoint,
                self.settings.temperature,
            )
        from .translator_local import LocalTranslator

        return LocalTranslator(self.settings.resolved_model_path())

    def run(self) -> None:
        translator = None
        try:
            translator = self._make_translator()
            src_lang = intelligence.resolve_source_language(
                self.settings.source_lang,
                self.source_text[:1800],
                target_lang=self.settings.target_lang,
            )
            messages = intelligence.build_research_messages(
                self.term,
                source_lang=src_lang,
                target_lang=self.settings.target_lang,
                context=self.source_text[:300],
            )
            messages = _adapt_messages_for_translator(messages, translator, self.settings)
            res = translator.translate_stream(messages, temperature=0.2, cancel_event=self.cancel_event)
            raw = res[0] if isinstance(res, tuple) else res
            parsed = intelligence.parse_research_answer(sanitize_translation(raw))
            self.finished.emit(self.term, src_lang, parsed)
        except Exception as exc:
            self.failed.emit(str(exc))
        finally:
            if translator is not None and hasattr(translator, "close"):
                try:
                    translator.close()
                except Exception:
                    pass


class PostEditDialog(QDialog):
    """Abschnittsweises Nachbearbeiten der Übersetzung eines Dokuments."""

    def __init__(self, doc_path: Path, settings: Settings, parent=None):
        super().__init__(parent)
        self.doc_path = Path(doc_path)
        self.settings = settings
        self.setWindowTitle(f"Nachbearbeiten: {self.doc_path.name}")
        self.resize(1060, 680)
        self.setMinimumSize(780, 520)

        self.cache = TranslationCache.load(self.doc_path)
        self.book = self._load_book()

        self._dirty = False
        self._loading_chunk = False
        self._research_thread: QThread | None = None
        self._research_worker: _ResearchWorker | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        # Kopfleiste
        header_card = QFrame()
        header_card.setObjectName("infoCard")
        header_lay = QHBoxLayout(header_card)
        header_lay.setContentsMargins(12, 8, 12, 8)
        self.lbl_info = QLabel()
        self.lbl_info.setWordWrap(True)
        self.lbl_dirty = QLabel("Gespeichert")
        self.lbl_dirty.setObjectName("versionBadge")
        header_lay.addWidget(self.lbl_info, 1)
        header_lay.addWidget(self.lbl_dirty, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(header_card)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.lst_chunks = QListWidget()
        self.lst_chunks.currentRowChanged.connect(self._on_select)
        splitter.addWidget(self.lst_chunks)

        right = QWidget()
        rlay = QVBoxLayout(right)
        rlay.setContentsMargins(6, 0, 0, 0)
        rlay.setSpacing(6)

        src_hdr = QHBoxLayout()
        lbl_src_title = QLabel("Original")
        lbl_src_title.setStyleSheet("font-weight: 700;")
        self.lbl_src_words = QLabel("")
        self.lbl_src_words.setObjectName("hintLabel")
        src_hdr.addWidget(lbl_src_title)
        src_hdr.addStretch(1)
        src_hdr.addWidget(self.lbl_src_words)
        rlay.addLayout(src_hdr)

        self.txt_source = QPlainTextEdit()
        self.txt_source.setObjectName("previewText")
        self.txt_source.setReadOnly(True)
        rlay.addWidget(self.txt_source, 1)

        tgt_hdr = QHBoxLayout()
        lbl_tgt_title = QLabel("Übersetzung (bearbeitbar)")
        lbl_tgt_title.setStyleSheet("font-weight: 700;")
        self.lbl_tgt_words = QLabel("")
        self.lbl_tgt_words.setObjectName("hintLabel")
        tgt_hdr.addWidget(lbl_tgt_title)
        tgt_hdr.addStretch(1)
        tgt_hdr.addWidget(self.lbl_tgt_words)
        rlay.addLayout(tgt_hdr)

        self.txt_translation = QPlainTextEdit()
        self.txt_translation.setObjectName("previewText")
        self.txt_translation.textChanged.connect(self._on_translation_changed)
        rlay.addWidget(self.txt_translation, 1)

        splitter.addWidget(right)
        splitter.setSizes([290, 740])
        layout.addWidget(splitter, 1)

        # KI-Recherche-Ergebniskarte
        research_card = QFrame()
        research_card.setObjectName("researchCard")
        research_lay = QVBoxLayout(research_card)
        research_lay.setContentsMargins(12, 8, 12, 8)
        self.lbl_research = QLabel("KI-Recherche: Begriff im Original markieren, dann „Recherche starten …“ klicken.")
        self.lbl_research.setObjectName("hintLabel")
        self.lbl_research.setWordWrap(True)
        research_lay.addWidget(self.lbl_research)
        layout.addWidget(research_card)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.btn_save = QPushButton("Abschnitt speichern")
        self.btn_save.clicked.connect(self._save_current)
        self.btn_research = QPushButton("Recherche starten …")
        self.btn_research.clicked.connect(self._research)
        self.btn_glossar = QPushButton("Ins Glossar übernehmen")
        self.btn_glossar.clicked.connect(self._adopt_glossary)
        self.btn_glossar.setEnabled(False)
        self.btn_rebuild = QPushButton("EPUB neu erzeugen")
        self.btn_rebuild.setObjectName("primaryButton")
        self.btn_rebuild.clicked.connect(self._rebuild)
        btn_row.addWidget(self.btn_save)
        btn_row.addWidget(self.btn_research)
        btn_row.addWidget(self.btn_glossar)
        btn_row.addStretch(1)
        btn_row.addWidget(self.btn_rebuild)
        layout.addLayout(btn_row)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        btn_close = buttons.button(QDialogButtonBox.StandardButton.Close)
        if btn_close is not None:
            btn_close.setText("Schließen")
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self._chunks = []
        self._current_index = -1
        self._last_recommendation = ""
        self._populate()

    def _load_book(self):
        ocr_backend = self.settings.effective_ocr_backend(self.settings.tool, self.settings.online_enabled)
        try:
            return document_reader.read_book(
                self.doc_path,
                ocr=self.settings.ocr_enabled,
                ocr_backend=ocr_backend,
                api_key=self.settings.api_key,
            )
        except Exception:
            try:
                return document_reader.read_book(self.doc_path, ocr=False)
            except Exception as exc:
                QMessageBox.critical(self, "Fehler", f"Dokument konnte nicht gelesen werden: {exc}")
                return None

    # --- Daten ---

    def _populate(self) -> None:
        self.lst_chunks.clear()
        self._chunks = []
        if self.book is None or self.cache is None:
            self.lbl_info.setText("Kein Zwischenspeicher vorhanden – bitte das Dokument zuerst (teilweise) übersetzen.")
            self.lbl_dirty.setText("Kein Cache")
            for b in (self.btn_save, self.btn_research, self.btn_rebuild):
                b.setEnabled(False)
            return
        from .translator_base import split_into_chunks

        self._chunks = split_into_chunks(self.book.chapters, _effective_chunk_size(self.settings))
        done = self.cache.done_count
        total = len(self._chunks)
        self.lbl_info.setText(
            f"{self.doc_path.name} · {total} Abschnitte, {done} übersetzt (Zwischenspeicher). "
            "Änderungen werden direkt im Zwischenspeicher gesichert."
        )
        for c in self._chunks:
            entry = self.cache.get(c.index)
            mark = "✓" if entry and entry.status == STATUS_DONE else ("✗" if entry else "…")
            self.lst_chunks.addItem(f"{mark} Abschnitt {c.index + 1} (Seite {c.page}, {c.word_count} Wörter)")
        if self._chunks:
            self.lst_chunks.setCurrentRow(0)

    def _on_select(self, row: int) -> None:
        if row < 0 or row >= len(self._chunks):
            return
        self._current_index = row
        chunk = self._chunks[row]
        self._loading_chunk = True
        try:
            self.txt_source.setPlainText(chunk.text)
            entry = self.cache.get(chunk.index) if self.cache else None
            translated = entry.translation if entry and entry.translation else ""
            self.txt_translation.setPlainText(translated)
        finally:
            self._loading_chunk = False
        self._dirty = False
        self.lbl_dirty.setText("Gespeichert")
        self.lbl_src_words.setText(f"Seite {chunk.page} · {len(chunk.text.split())} Wörter")
        self._update_tgt_word_count()

    def _on_translation_changed(self) -> None:
        self._update_tgt_word_count()
        if not self._loading_chunk:
            self._dirty = True
            self.lbl_dirty.setText("● Ungespeichert")

    def _update_tgt_word_count(self) -> None:
        words = len(self.txt_translation.toPlainText().split())
        self.lbl_tgt_words.setText(f"{words} Wörter")

    def _save_current(self) -> None:
        if self.cache is None or self._current_index < 0:
            return
        chunk = self._chunks[self._current_index]
        self.cache.record(chunk.index, chunk.text, self.txt_translation.toPlainText().strip(), STATUS_DONE)
        self.cache.save()
        self._dirty = False
        self.lbl_dirty.setText("✓ Gespeichert")
        self.lst_chunks.item(self._current_index).setText(
            f"✓ Abschnitt {chunk.index + 1} (Seite {chunk.page}, {chunk.word_count} Wörter) – gespeichert"
        )
        self.lbl_info.setText(f"Abschnitt {chunk.index + 1} gespeichert ({self.cache.done_count} übersetzt).")

    # --- KI-Recherche (nicht-blockierend im QThread) ---

    def _research(self) -> None:
        term = self.txt_source.textCursor().selectedText().strip()
        if not term:
            plain = self.txt_source.toPlainText().strip()
            term = plain.split()[0] if plain else ""
        if not term:
            QMessageBox.information(self, "Recherche", "Bitte zuerst einen Begriff im Original markieren.")
            return
        self.btn_research.setEnabled(False)
        self.btn_glossar.setEnabled(False)
        self.lbl_research.setText(f"Recherchiere „{term}“ im Hintergrund …")

        worker = _ResearchWorker(term, self.txt_source.toPlainText(), self.settings)
        thread = QThread(self)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.finished.connect(self._on_research_finished)
        worker.failed.connect(self._on_research_failed)
        self._research_worker = worker
        self._research_thread = thread
        thread.start()

    def _stop_research_thread(self) -> None:
        if self._research_thread is not None:
            self._research_thread.quit()
            self._research_thread.wait(3000)
            self._research_thread = None
        self._research_worker = None

    def _on_research_finished(self, term: str, src_lang: str, parsed: dict) -> None:
        self._stop_research_thread()
        self.btn_research.setEnabled(True)
        self._last_recommendation = parsed.get("recommendation", "")
        self._last_term = term
        self.lbl_research.setText(
            f"„{term}“ ({src_lang} → {self.settings.target_lang})  ·  "
            f"Kategorie: {parsed.get('category') or '–'}  |  "
            f"Empfehlung: {parsed.get('recommendation') or '–'}  |  "
            f"Alternativen: {parsed.get('alternatives') or '–'}\n"
            f"{parsed.get('reason') or ''}"
        )
        self.btn_glossar.setEnabled(bool(self._last_recommendation))

    def _on_research_failed(self, message: str) -> None:
        self._stop_research_thread()
        self.btn_research.setEnabled(True)
        self.lbl_research.setText(f"Recherche nicht möglich: {message}")
        QMessageBox.warning(self, "Recherche nicht möglich", message)

    def _adopt_glossary(self) -> None:
        term = getattr(self, "_last_term", "")
        rec = self._last_recommendation
        if not term or not rec:
            return
        gpath = Path(self.settings.glossary_path) if self.settings.glossary_path else app_data_dir() / "glossar.txt"
        gpath.parent.mkdir(parents=True, exist_ok=True)
        existing = gpath.read_text(encoding="utf-8") if gpath.exists() else ""
        if f"{term.lower()} =" not in existing.lower():
            with gpath.open("a", encoding="utf-8") as fh:
                fh.write(f"{term} = {rec}\n")
        if not self.settings.glossary_path:
            self.settings.glossary_path = str(gpath)
            save_settings(self.settings)
        QMessageBox.information(self, "Glossar", f"Übernommen: {term} = {rec}\n({gpath})")
        self.btn_glossar.setEnabled(False)

    # --- EPUB neu bauen ---

    def _rebuild(self) -> None:
        if self.book is None or self.cache is None:
            return
        if self._dirty:
            self._save_current()
        try:
            out = rebuild_epub_from_cache(self.book, self.settings, self.cache)
        except Exception as exc:
            QMessageBox.critical(self, "Fehler", f"EPUB konnte nicht neu erzeugt werden: {exc}")
            return
        chk = epub_check.check_epub(out)
        QMessageBox.information(self, "EPUB neu erzeugt", f"{out}\n{chk.summary_line()}")

    def closeEvent(self, event) -> None:
        if self._research_worker is not None:
            self._research_worker.cancel()
        self._stop_research_thread()
        super().closeEvent(event)
