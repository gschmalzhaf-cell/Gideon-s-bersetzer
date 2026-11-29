"""Post-Editing-Dialog: übersetzte Abschnitte nachbearbeiten, EPUB neu erzeugen,
plus KI-Recherche zu markierten Begriffen (Eigenname/Lehnwort/Slang/Fachbegriff …).

Öffnet den Zwischenspeicher (cache) eines Dokuments, erlaubt das Editieren einzelner
Übersetzungen und baut das EPUB anschließend ohne Neu-Übersetzung neu.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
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
from .pipeline import rebuild_epub_from_cache
from .settings import Settings, app_data_dir, save_settings
from .translator_base import sanitize_translation


class PostEditDialog(QDialog):
    """Abschnittsweises Nachbearbeiten der Übersetzung eines Dokuments."""

    def __init__(self, doc_path: Path, settings: Settings, parent=None):
        super().__init__(parent)
        self.doc_path = Path(doc_path)
        self.settings = settings
        self.setWindowTitle(f"Nachbearbeiten: {self.doc_path.name}")
        self.resize(1000, 640)

        self.cache = TranslationCache.load(self.doc_path)
        try:
            self.book = document_reader.read_book(self.doc_path, ocr=False)
        except Exception as exc:
            QMessageBox.critical(self, "Fehler", f"Dokument konnte nicht gelesen werden: {exc}")
            self.book = None

        layout = QVBoxLayout(self)
        self.lbl_info = QLabel()
        layout.addWidget(self.lbl_info)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.lst_chunks = QListWidget()
        self.lst_chunks.currentRowChanged.connect(self._on_select)
        splitter.addWidget(self.lst_chunks)

        right = QWidget()
        rlay = QVBoxLayout(right)
        rlay.addWidget(QLabel("Original:"))
        self.txt_source = QPlainTextEdit()
        self.txt_source.setReadOnly(True)
        rlay.addWidget(self.txt_source, 1)
        rlay.addWidget(QLabel("Übersetzung (bearbeitbar):"))
        self.txt_translation = QPlainTextEdit()
        rlay.addWidget(self.txt_translation, 1)
        splitter.addWidget(right)
        splitter.setSizes([280, 720])
        layout.addWidget(splitter, 1)

        self.lbl_research = QLabel("KI-Recherche: Begriff im Original markieren, dann „Recherche starten“.")
        self.lbl_research.setWordWrap(True)
        layout.addWidget(self.lbl_research)

        btn_row = QHBoxLayout()
        self.btn_save = QPushButton("Abschnitt speichern")
        self.btn_save.clicked.connect(self._save_current)
        self.btn_research = QPushButton("Recherche starten …")
        self.btn_research.clicked.connect(self._research)
        self.btn_glossar = QPushButton("Empfehlung ins Glossar übernehmen")
        self.btn_glossar.clicked.connect(self._adopt_glossary)
        self.btn_glossar.setEnabled(False)
        self.btn_rebuild = QPushButton("EPUB neu erzeugen")
        self.btn_rebuild.clicked.connect(self._rebuild)
        for b in (self.btn_save, self.btn_research, self.btn_glossar, self.btn_rebuild):
            btn_row.addWidget(b)
        btn_row.addStretch(1)
        layout.addLayout(btn_row)

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self._chunks = []
        self._current_index = -1
        self._last_recommendation = ""
        self._populate()

    # --- Daten ---

    def _populate(self) -> None:
        self.lst_chunks.clear()
        self._chunks = []
        if self.book is None or self.cache is None:
            self.lbl_info.setText("Kein Zwischenspeicher vorhanden – bitte das Dokument zuerst (teilweise) übersetzen.")
            for b in (self.btn_save, self.btn_research, self.btn_rebuild):
                b.setEnabled(False)
            return
        from .translator_base import split_into_chunks

        self._chunks = split_into_chunks(self.book.chapters, self.settings.chunk_size)
        done = self.cache.done_count()
        total = len(self._chunks)
        self.lbl_info.setText(
            f"{self.doc_path.name}: {total} Abschnitte, {done} übersetzt (Zwischenspeicher). "
            "Änderungen werden in den Zwischenspeicher geschrieben."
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
        self.txt_source.setPlainText(chunk.text)
        entry = self.cache.get(chunk.index) if self.cache else None
        self.txt_translation.setPlainText(entry.translation if entry and entry.translation else "")

    def _save_current(self) -> None:
        if self.cache is None or self._current_index < 0:
            return
        chunk = self._chunks[self._current_index]
        self.cache.record(chunk.index, chunk.text, self.txt_translation.toPlainText().strip(), STATUS_DONE)
        self.cache.save()
        self.lst_chunks.item(self._current_index).setText(
            f"✓ Abschnitt {chunk.index + 1} (Seite {chunk.page}, {chunk.word_count} Wörter) – gespeichert"
        )
        self.lbl_info.setText(f"Abschnitt {chunk.index + 1} gespeichert ({self.cache.done_count()} übersetzt).")

    # --- KI-Recherche ---

    def _make_translator(self):
        if self.settings.tool == "api":
            if not self.settings.online_enabled:
                raise RuntimeError("Online-Betrieb ist ausgeschaltet – Recherche lokal nicht möglich, "
                                   "bitte Offline-Modell verwenden oder Online-Betrieb einschalten.")
            from .translator_api import ApiTranslator

            return ApiTranslator(self.settings.api_key, self.settings.api_model, self.settings.api_endpoint, self.settings.temperature)
        from .translator_local import LocalTranslator

        return LocalTranslator(self.settings.resolved_model_path())

    def _research(self) -> None:
        term = self.txt_source.textCursor().selectedText().strip()
        if not term:
            term = self.txt_source.toPlainText().strip().split()[0] if self.txt_source.toPlainText().strip() else ""
        if not term:
            QMessageBox.information(self, "Recherche", "Bitte zuerst einen Begriff im Original markieren.")
            return
        try:
            translator = self._make_translator()
        except Exception as exc:
            QMessageBox.warning(self, "Recherche nicht möglich", str(exc))
            return
        from PySide6.QtWidgets import QApplication

        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            src_lang = intelligence.resolve_source_language(
                self.settings.source_lang, self.txt_source.toPlainText()[:1800], target_lang=self.settings.target_lang
            )
            messages = intelligence.build_research_messages(
                term, source_lang=src_lang, target_lang=self.settings.target_lang, context=self.txt_source.toPlainText()[:300]
            )
            import threading

            res = translator.translate_stream(messages, temperature=0.2, cancel_event=threading.Event())
            raw = res[0] if isinstance(res, tuple) else res
            parsed = intelligence.parse_research_answer(sanitize_translation(raw))
        finally:
            QApplication.restoreOverrideCursor()
            if hasattr(translator, "close"):
                translator.close()
        self._last_recommendation = parsed["recommendation"]
        self.lbl_research.setText(
            f"„{term}“ ({src_lang} → {self.settings.target_lang}) — Kategorie: {parsed['category'] or '–'} | "
            f"Empfehlung: {parsed['recommendation'] or '–'} | Alternativen: {parsed['alternatives'] or '–'} | "
            f"{parsed['reason']}"
        )
        self._last_term = term
        self.btn_glossar.setEnabled(bool(parsed["recommendation"]))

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
        try:
            out = rebuild_epub_from_cache(self.book, self.settings, self.cache)
        except Exception as exc:
            QMessageBox.critical(self, "Fehler", f"EPUB konnte nicht neu erzeugt werden: {exc}")
            return
        chk = epub_check.check_epub(out)
        QMessageBox.information(self, "EPUB neu erzeugt", f"{out}\n{chk.summary_line()}")
