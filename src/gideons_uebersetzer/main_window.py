"""Hauptfenster der Anwendung (PySide6/Qt 6) im „Cozy Literary Atelier“-Design.

- Dokument-Import (PDF, EPUB, DOCX) per Dateidialog und Drag & Drop mit illustrierter Dropzone
- Warteschlange mit Drag-&-Drop-Neusortierung (persistiert in queue.json)
- Fortschrittsbalken, aktuelle Seite, Abschnitte, geschätzte Restdauer, Live-Textprobe (Serife)
- Abbrechen-Knopf & sicheres Schließen während laufender Übersetzung (Zwischenspeicher bleibt erhalten)
- Einstellungen (3 Reiter, persistiert in settings.json) inkl. Modellverwaltung, TTS & API-Verbindungstest
- Abschluss-Zusammenfassung mit 2×2-Kennzahlen, EPUB-Prüfung, Vokabel-Export & „Ablageordner öffnen“
- Alle Fehlermeldungen auf Deutsch, nie nackte Stapelverfolgungen
"""

from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QTextCursor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QProgressDialog,
    QPushButton,
    QSpinBox,
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from . import (
    __version__,
    epub_check,
    intelligence,
    model_manager,
    queue_store,
    report as report_mod,
    vocab_export,
)
from . import theme as theme_mod
from .cache import TranslationCache
from .pipeline import CancelledError, PipelineListener, TranslationPipeline
from .settings import (
    LEGACY_HF_FILENAMES,
    MODEL_PRESETS,
    SOURCE_LANGUAGES,
    STYLE_PROFILES,
    TARGET_LANGUAGES,
    Settings,
    model_preset_index,
    models_dir,
    save_settings,
)
from .translator_base import load_glossary
from .wizard import DownloadWorker, FirstStartWizard, _scale_progress_permille

_STYLE_SHORT = {"literary": "Roman", "nonfiction": "Sachbuch", "technical": "Fachbuch"}
_LANG_SHORT = {"auto": "Auto", "de": "DE", "en": "EN", "fr": "FR", "es": "ES", "it": "IT"}


def fmt_duration(seconds: float) -> str:
    seconds = max(0, int(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"ca. {h} h {m} min"
    if m:
        return f"ca. {m} min {s} s"
    return f"ca. {s} s"


def _repolish(widget: QWidget) -> None:
    style = widget.style()
    if style is not None:
        style.unpolish(widget)
        style.polish(widget)
    widget.update()


class _Worker(QThread):
    """Führt Extraktion + Übersetzung der Warteschlange im Hintergrund aus (ein Translator für alle Dokumente)."""

    log = Signal(str)
    status = Signal(str)
    progress = Signal(int, int)
    page_info = Signal(int)
    eta = Signal(float)
    preview = Signal(str)
    finished = Signal(object)  # list[dict]: {path, ok, result, error}
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, paths, settings: Settings, parent=None, resume: bool = True, retry_failed: bool = False):
        super().__init__(parent)
        self.paths = [Path(p) for p in paths]
        self.settings = settings
        self.resume = resume
        self.retry_failed = retry_failed
        self.cancel_event = threading.Event()
        self._translator = None

    def cancel(self) -> None:
        self.cancel_event.set()

    def _make_translator(self):
        if self.settings.tool == "api":
            if not self.settings.online_enabled:
                raise RuntimeError(
                    "Der Online-Betrieb ist ausgeschaltet. Bitte in den Einstellungen bewusst einschalten "
                    "(dann wird der Buchtext an Mistral übertragen) oder den Offline-Modus wählen."
                )
            from .translator_api import ApiTranslator

            return ApiTranslator(
                self.settings.api_key, self.settings.api_model, self.settings.api_endpoint, self.settings.temperature
            )
        from .translator_local import LocalTranslator

        return LocalTranslator(self.settings.resolved_model_path())

    def run(self) -> None:
        from . import document_reader

        try:
            try:
                self._translator = self._make_translator()
            except FileNotFoundError as exc:
                self.failed.emit(f"{exc}\nTipp: Modell laden über Einstellungen → „Gewähltes Modell laden“.")
                return
            except Exception as exc:
                self.failed.emit(str(exc))
                return
            if getattr(self._translator, "gpu_warning", None):
                self.log.emit(f"Warnung: {self._translator.gpu_warning}")

            ocr_backend = self.settings.effective_ocr_backend(self.settings.tool, self.settings.online_enabled)
            if self.settings.ocr_backend == "mistral" and ocr_backend != "mistral":
                self.log.emit("Hinweis: Mistral OCR ist nur im Online-Betrieb verfügbar – lokales OCR wird verwendet.")

            results = []
            total = len(self.paths)
            for i, doc_path in enumerate(self.paths, start=1):
                if self.cancel_event.is_set():
                    break
                self.status.emit(f"Dokument {i}/{total}: {doc_path.name}")
                self.log.emit(f"=== Dokument {i}/{total}: {doc_path.name} ===")

                def _extract_progress(page_nr, page_total, modus, _p=doc_path):
                    if modus == "OCR":
                        self.log.emit(f"{_p.name} – Seite {page_nr}/{page_total}: OCR (gescannte Seite) …")

                try:
                    book = document_reader.read_book(
                        doc_path,
                        ocr=self.settings.ocr_enabled,
                        progress_cb=_extract_progress,
                        ocr_backend=ocr_backend,
                        api_key=self.settings.api_key,
                    )
                    if doc_path.suffix.lower() == ".pdf":
                        self.log.emit(
                            f"PDF geladen: {book.title} – {book.page_count} Seiten, {book.word_count} Wörter, "
                            f"{len(book.chapters)} Kapitel erkannt."
                        )
                    else:
                        self.log.emit(
                            f"Dokument geladen: {book.title} – {book.word_count} Wörter, {len(book.chapters)} Kapitel erkannt."
                        )
                    cache = TranslationCache.load(doc_path) if (self.resume or self.retry_failed) else None
                    if cache is not None:
                        self.log.emit(f"Zwischenspeicher für „{doc_path.name}“ gefunden – wird fortgesetzt.")
                    else:
                        cache = TranslationCache(doc_path, TranslationCache.cache_file_for(doc_path), tool=self.settings.tool)
                    pipeline = TranslationPipeline(
                        book=book,
                        translator=self._translator,
                        settings=self.settings,
                        cache=cache,
                        listener=_GuiListener(self),
                        cancel_event=self.cancel_event,
                        glossary=load_glossary(self.settings.glossary_path),
                        retry_failed=self.retry_failed,
                        cover_enabled=self.settings.cover_enabled,
                    )
                    result = pipeline.run()
                    results.append({"path": doc_path, "ok": True, "result": result, "error": None})
                    self.log.emit(f"EPUB geschrieben: {result.output_path}")
                except CancelledError:
                    raise
                except Exception as exc:
                    self.log.emit(f"Fehler bei {doc_path.name}: {exc}")
                    results.append({"path": doc_path, "ok": False, "result": None, "error": str(exc)})
            self.finished.emit(results)
        except CancelledError:
            self.cancelled.emit()
        except Exception as exc:
            self.failed.emit(f"Unerwarteter Fehler: {exc}")
        finally:
            if self._translator is not None and hasattr(self._translator, "close"):
                try:
                    self._translator.close()
                except Exception:
                    pass


class _UpdateCheckWorker(QObject):
    """Prüft im Hintergrund auf ein neues GitHub-Release, ohne die GUI zu blockieren."""

    finished = Signal(object)  # dict | None
    failed = Signal(str)

    def run(self) -> None:
        from . import updater

        try:
            release = updater.check_for_update()
        except updater.UpdateError as exc:
            self.failed.emit(str(exc))
            return
        except Exception as exc:
            self.failed.emit(f"Unerwarteter Fehler: {exc}")
            return
        self.finished.emit(release)


class _UpdateWorker(QObject):
    """Lädt den Update-Installer im Hintergrund (mit 64-Bit-sicherem Fortschritt/Abbruch)."""

    progress = Signal(object, object, float)
    finished = Signal(str)
    failed = Signal(str)

    def __init__(self, release: dict, dest_dir: Path):
        super().__init__()
        self.release = release
        self.dest_dir = dest_dir
        self.cancel_event = threading.Event()

    def cancel(self) -> None:
        self.cancel_event.set()

    def run(self) -> None:
        from . import updater

        try:
            dest = updater.download_installer(
                self.release["asset_url"],
                self.dest_dir,
                asset_name=self.release["asset_name"],
                progress_cb=lambda d, t, s: self.progress.emit(d, t, s),
                cancel_event=self.cancel_event,
                expected_sha256=self.release.get("asset_digest", ""),
            )
        except updater.UpdateCancelled:
            self.failed.emit("abgebrochen")
            return
        except updater.UpdateError as exc:
            self.failed.emit(str(exc))
            return
        except Exception as exc:
            self.failed.emit(f"Unerwarteter Fehler: {exc}")
            return
        self.finished.emit(str(dest))


class _ApiTestWorker(QObject):
    """Prüft die Mistral-API-Verbindung im Hintergrund (blockiert die GUI nicht)."""

    done = Signal(object)  # translator_api.ConnectionCheck

    def __init__(self, api_key: str, model: str, endpoint: str):
        super().__init__()
        self.api_key = api_key
        self.model = model
        self.endpoint = endpoint

    def run(self) -> None:
        from .translator_api import ConnectionCheck, check_connection

        try:
            result = check_connection(self.api_key, self.model, self.endpoint)
        except Exception as exc:
            result = ConnectionCheck(False, f"Unerwarteter Fehler: {exc}")
        self.done.emit(result)


class _GuiListener(PipelineListener):
    def __init__(self, worker: _Worker):
        self.worker = worker

    def on_start(self, total_chunks: int, resumed: bool) -> None:
        self.worker.status.emit(
            f"{total_chunks} Abschnitte zu übersetzen" + (" (Fortsetzung aus Zwischenspeicher)" if resumed else "")
        )

    def on_chunk_start(self, chunk, done: int, total: int) -> None:
        self.worker.status.emit(f"Abschnitt {done + 1} von {total} (ab Seite {chunk.page}) …")
        self.worker.page_info.emit(chunk.page)
        self.worker.preview.emit("\n")

    def on_token(self, text: str) -> None:
        self.worker.preview.emit(text)

    def on_chunk_done(self, chunk, translation, done: int, total: int, problem) -> None:
        self.worker.progress.emit(done, total)
        if problem:
            self.worker.log.emit(f"Abschnitt {chunk.index + 1} fehlgeschlagen ({problem}) – Notiz im EPUB.")

    def on_progress(self, info) -> None:
        self.worker.progress.emit(info.done, info.total)
        self.worker.eta.emit(info.eta_seconds)
        self.worker.status.emit(
            f"Abschnitt {info.done}/{info.total} – Seite {info.page} – "
            f"verstrichen {fmt_duration(info.elapsed_seconds)}"
        )

    def on_log(self, message: str) -> None:
        self.worker.log.emit(message)


class SettingsDialog(QDialog):
    """Einstellungen – übersichtlich in 3 Reitern gegliedert und persistiert in settings.json."""

    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle("Einstellungen – Gideon's Übersetzer")
        self.resize(760, 730)
        self.setMinimumSize(740, 700)
        self._dl_worker: DownloadWorker | None = None
        self._dl_thread: QThread | None = None

        self.tabs = QTabWidget(self)

        # --- Reiter 1: Allgemein & Modus ---
        tab_general = QWidget()
        layout_general = QVBoxLayout(tab_general)
        layout_general.setSpacing(10)

        grp_look = QGroupBox("Darstellung, Sprachen && Ablage")
        form_look = QFormLayout(grp_look)
        form_look.setSpacing(8)

        self.cmb_theme = QComboBox()
        for tid, label in theme_mod.THEME_CHOICES:
            self.cmb_theme.addItem(label, tid)
        idx = next((i for i, (tid, _l) in enumerate(theme_mod.THEME_CHOICES) if tid == settings.theme), 0)
        self.cmb_theme.setCurrentIndex(idx)
        form_look.addRow("Design:", self.cmb_theme)

        self.cmb_source_lang = QComboBox()
        for sid, label in SOURCE_LANGUAGES:
            self.cmb_source_lang.addItem(label, sid)
        s_idx = next((i for i, (sid, _l) in enumerate(SOURCE_LANGUAGES) if sid == settings.source_lang), 0)
        self.cmb_source_lang.setCurrentIndex(s_idx)
        form_look.addRow("Ausgangssprache:", self.cmb_source_lang)

        self.cmb_target_lang = QComboBox()
        for tid, label in TARGET_LANGUAGES:
            self.cmb_target_lang.addItem(label, tid)
        t_idx = next((i for i, (tid, _l) in enumerate(TARGET_LANGUAGES) if tid == settings.target_lang), 0)
        self.cmb_target_lang.setCurrentIndex(t_idx)
        form_look.addRow("Zielsprache:", self.cmb_target_lang)

        out_row = QHBoxLayout()
        self.txt_output = QLineEdit(str(settings.resolved_output_dir()))
        btn_out = QPushButton("Wählen …")
        btn_out.clicked.connect(self._pick_output)
        out_row.addWidget(self.txt_output, 1)
        out_row.addWidget(btn_out)
        form_look.addRow("Zielordner (EPUB):", out_row)

        glossar_row = QHBoxLayout()
        self.txt_glossar = QLineEdit(settings.glossary_path)
        self.txt_glossar.setPlaceholderText("Optional: Textdatei mit „Begriff = Übersetzung“ pro Zeile")
        btn_glossar = QPushButton("Wählen …")
        btn_glossar.clicked.connect(self._pick_glossar)
        glossar_row.addWidget(self.txt_glossar, 1)
        glossar_row.addWidget(btn_glossar)
        form_look.addRow("Glossar-Datei:", glossar_row)

        self.chk_auto_queue = QCheckBox(
            "Warteschlange beim Start automatisch fortsetzen (offene Dokumente)"
        )
        self.chk_auto_queue.setToolTip("Arbeitet offene Einträge aus queue.json beim Programmstart automatisch weiter ab")
        self.chk_auto_queue.setChecked(settings.auto_continue_queue)
        form_look.addRow("Verhalten:", self.chk_auto_queue)
        layout_general.addWidget(grp_look)

        grp_mode = QGroupBox("Übersetzungs-Modus")
        mode_box = QVBoxLayout(grp_mode)
        mode_box.setSpacing(8)

        form_mode_top = QFormLayout()
        form_mode_top.setSpacing(8)
        self.cmb_tool = QComboBox()
        self.cmb_tool.addItem("Offline (lokal auf diesem Gerät, empfohlen)", "offline")
        self.cmb_tool.addItem("Mistral-API (Online-Notnagel)", "api")
        self.cmb_tool.setCurrentIndex(0 if settings.tool == "offline" else 1)
        self.cmb_tool.currentIndexChanged.connect(self._sync_mode_fields)
        form_mode_top.addRow("Werkzeug:", self.cmb_tool)

        self.chk_online = QCheckBox("Online-Betrieb bewusst einschalten")
        self.chk_online.setChecked(settings.online_enabled)
        self.chk_online.toggled.connect(self._sync_mode_fields)
        form_mode_top.addRow("Online-Schutz:", self.chk_online)
        mode_box.addLayout(form_mode_top)

        warn_card = QFrame()
        warn_card.setObjectName("warningCard")
        warn_lay = QVBoxLayout(warn_card)
        warn_lay.setContentsMargins(12, 8, 12, 8)
        self.lbl_online_warning = QLabel(
            "ACHTUNG: Eingeschaltet wird der Buchtext an Mistral (api.mistral.ai) übertragen. "
            "Ohne Häkchen verlässt kein Buchinhalt das Gerät."
        )
        self.lbl_online_warning.setObjectName("hintLabel")
        self.lbl_online_warning.setWordWrap(True)
        warn_lay.addWidget(self.lbl_online_warning)
        mode_box.addWidget(warn_card)

        form_mode = QFormLayout()
        form_mode.setSpacing(8)
        self.txt_api_key = QLineEdit(settings.api_key)
        self.txt_api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.txt_api_key.setPlaceholderText("Mistral-API-Schlüssel (nur für Online-Betrieb)")
        form_mode.addRow("API-Schlüssel:", self.txt_api_key)
        self.txt_api_model = QLineEdit(settings.api_model)
        form_mode.addRow("API-Modell:", self.txt_api_model)
        api_btn_row = QHBoxLayout()
        self.btn_api_test = QPushButton("Verbindung testen …")
        self.btn_api_test.setToolTip(
            "Prüft die Mistral-API: Erreichbarkeit, API-Schlüssel (GET /v1/models) und ob das "
            "konfigurierte Modell antwortet (Mini-Testaufruf). Es wird kein Buchtext übertragen."
        )
        self.btn_api_test.clicked.connect(self._test_api_connection)
        api_btn_row.addWidget(self.btn_api_test)
        api_btn_row.addStretch(1)
        form_mode.addRow("", api_btn_row)
        self.lbl_api_test = QLabel("")
        self.lbl_api_test.setObjectName("hintLabel")
        self.lbl_api_test.setWordWrap(True)
        self.lbl_api_test.setVisible(False)
        form_mode.addRow("", self.lbl_api_test)
        mode_box.addLayout(form_mode)
        layout_general.addWidget(grp_mode)
        layout_general.addStretch(1)

        # --- Reiter 2: Offline-Modell ---
        tab_model = QWidget()
        layout_model = QVBoxLayout(tab_model)
        layout_model.setSpacing(10)

        grp_model = QGroupBox("Lokales Sprachmodell (GGUF)")
        form_model = QFormLayout(grp_model)
        form_model.setSpacing(8)

        self.cmb_model = QComboBox()
        for p in MODEL_PRESETS:
            self.cmb_model.addItem(p["label"], p["id"])
        idx = model_preset_index(settings.hf_repo, settings.hf_filename)
        self.cmb_model.setCurrentIndex(idx if idx >= 0 else 0)
        self.cmb_model.currentIndexChanged.connect(self._on_model_preset_changed)
        form_model.addRow("Modell-Auswahl:", self.cmb_model)

        model_row = QHBoxLayout()
        # Wichtig: leer lassen, wenn Standard-Preset aktiv ist, damit Preset-Wechsel nicht überschrieben wird!
        self.txt_model = QLineEdit(settings.model_path)
        self.txt_model.textChanged.connect(self._refresh_usage)
        btn_model_file = QPushButton("Eigene Datei …")
        btn_model_file.clicked.connect(self._pick_model_file)
        model_row.addWidget(self.txt_model, 1)
        model_row.addWidget(btn_model_file)
        form_model.addRow("Eigener Pfad (opt.):", model_row)

        self.lbl_model_hint = QLabel("")
        self.lbl_model_hint.setObjectName("hintLabel")
        self.lbl_model_hint.setWordWrap(True)
        form_model.addRow("", self.lbl_model_hint)

        self.lbl_model_usage = QLabel("")
        self.lbl_model_usage.setWordWrap(True)
        form_model.addRow("Speicherstatus:", self.lbl_model_usage)

        self._hw_rec = intelligence.recommend_model_preset()
        rec_row = QHBoxLayout()
        self.lbl_hw_recommendation = QLabel(self._hw_rec.reason)
        self.lbl_hw_recommendation.setObjectName("hintLabel")
        self.lbl_hw_recommendation.setWordWrap(True)
        self.btn_apply_recommendation = QPushButton("Empfehlung wählen")
        self.btn_apply_recommendation.setToolTip("Wählt automatisch das für Ihren Rechner empfohlene Modell-Preset aus")
        self.btn_apply_recommendation.clicked.connect(self._apply_hw_recommendation)
        rec_row.addWidget(self.lbl_hw_recommendation, 1)
        rec_row.addWidget(self.btn_apply_recommendation, 0, Qt.AlignmentFlag.AlignTop)
        form_model.addRow("Hardware-Tipp:", rec_row)

        model_btn_row = QHBoxLayout()
        self.btn_model_download = QPushButton("Gewähltes Modell laden")
        self.btn_model_download.setObjectName("primaryButton")
        self.btn_model_delete = QPushButton("Modell löschen")
        self.btn_model_delete.setObjectName("dangerButton")
        self.btn_model_download.clicked.connect(self._download_model)
        self.btn_model_delete.clicked.connect(self._delete_model)
        model_btn_row.addWidget(self.btn_model_download)
        model_btn_row.addWidget(self.btn_model_delete)
        model_btn_row.addStretch(1)
        form_model.addRow("", model_btn_row)
        layout_model.addWidget(grp_model)

        grp_wiz = QGroupBox("Einrichtungs-Hilfe")
        wiz_layout = QVBoxLayout(grp_wiz)
        wiz_hint = QLabel("Führt Schritt für Schritt durch die Wahl zwischen Offline-Modell und Online-Notnagel.")
        wiz_hint.setObjectName("hintLabel")
        wiz_hint.setWordWrap(True)
        self.btn_wizard = QPushButton("Erststart-Assistenten erneut öffnen …")
        self.btn_wizard.clicked.connect(self._rerun_wizard)
        wiz_layout.addWidget(wiz_hint)
        wiz_layout.addWidget(self.btn_wizard)
        layout_model.addWidget(grp_wiz)
        layout_model.addStretch(1)

        # --- Reiter 3: Qualität, Hörbuch & OCR ---
        tab_quality = QWidget()
        layout_quality = QVBoxLayout(tab_quality)
        layout_quality.setSpacing(10)

        grp_quality = QGroupBox("Übersetzungs-Feineinstellungen && Hörbuch")
        form_quality = QFormLayout(grp_quality)
        form_quality.setSpacing(8)

        self.cmb_style = QComboBox()
        for pid, label in STYLE_PROFILES:
            self.cmb_style.addItem(label, pid)
        st_idx = next((i for i, (pid, _l) in enumerate(STYLE_PROFILES) if pid == settings.style_profile), 0)
        self.cmb_style.setCurrentIndex(st_idx)
        form_quality.addRow("Stil-Profil:", self.cmb_style)

        self.chk_auto_glossary = QCheckBox("Automatisches Buch-Glossar (Eigennamen && Begriffe vorab erkennen)")
        self.chk_auto_glossary.setChecked(settings.auto_glossary)
        form_quality.addRow("Auto-Glossar:", self.chk_auto_glossary)

        self.chk_bilingual = QCheckBox("Zweisprachiges EPUB erzeugen (Original && Zielsprache untereinander)")
        self.chk_bilingual.setChecked(settings.bilingual)
        form_quality.addRow("Ausgabeformat:", self.chk_bilingual)

        self.chk_cover = QCheckBox("Deckbilder übernehmen oder automatisch generieren")
        self.chk_cover.setToolTip("Ausgeschaltet werden sowohl vorhandene als auch automatisch generierte Deckbilder.")
        self.chk_cover.setChecked(settings.cover_enabled)
        form_quality.addRow("Cover:", self.chk_cover)

        self.chk_summaries = QCheckBox("Kapitel-Zusammenfassungen als Extra-Kapitel ans EPUB anhängen")
        self.chk_summaries.setChecked(settings.summaries)
        form_quality.addRow("Zusammenfassungen:", self.chk_summaries)

        self.chk_tts = QCheckBox("Hörbuch erzeugen (WAV pro Kapitel, lokale Piper-TTS)")
        self.chk_tts.setToolTip("Erzeugt WAV-Audiodateien pro Kapitel + M3U-Playlist via Piper-TTS (pip install piper-tts nötig)")
        self.chk_tts.setChecked(settings.tts)
        self.chk_tts.toggled.connect(self._sync_tts_fields)
        form_quality.addRow("Hörbuch (TTS):", self.chk_tts)

        tts_opts_row = QHBoxLayout()
        self.txt_tts_voice = QLineEdit(settings.tts_voice)
        self.txt_tts_voice.setPlaceholderText("Standard je Zielsprache (z. B. de_DE-thorsten-medium)")
        self.spin_tts_speed = QDoubleSpinBox()
        self.spin_tts_speed.setRange(0.5, 2.0)
        self.spin_tts_speed.setSingleStep(0.05)
        self.spin_tts_speed.setSuffix(" ×")
        self.spin_tts_speed.setValue(settings.tts_speed)
        self.spin_tts_speed.setToolTip("Sprechtempo des Hörbuchs (1,0 = normal, > 1,0 = schneller)")
        tts_opts_row.addWidget(self.txt_tts_voice, 1)
        tts_opts_row.addWidget(QLabel("Tempo:"))
        tts_opts_row.addWidget(self.spin_tts_speed)
        form_quality.addRow("TTS-Stimme / Tempo:", tts_opts_row)

        self.spin_temp = QDoubleSpinBox()
        self.spin_temp.setRange(0.0, 1.0)
        self.spin_temp.setSingleStep(0.05)
        self.spin_temp.setValue(settings.temperature)
        self.spin_temp.setToolTip("Niedriger (z. B. 0,2–0,3) = sachlicher und treuer am Original")
        form_quality.addRow("Temperatur:", self.spin_temp)

        self.spin_chunk = QSpinBox()
        self.spin_chunk.setRange(200, 5000)
        self.spin_chunk.setSingleStep(100)
        self.spin_chunk.setValue(settings.chunk_size)
        self.spin_chunk.setToolTip("Größere Abschnitte geben mehr Zusammenhang, brauchen aber mehr Speicher")
        form_quality.addRow("Wörter pro Abschnitt:", self.spin_chunk)
        layout_quality.addWidget(grp_quality)

        grp_ocr = QGroupBox("Texterkennung für gescannte PDFs (OCR)")
        form_ocr = QFormLayout(grp_ocr)
        form_ocr.setSpacing(8)

        self.chk_ocr = QCheckBox("Gescannte PDF-Seiten automatisch per OCR erkennen")
        self.chk_ocr.setChecked(settings.ocr_enabled)
        form_ocr.addRow("OCR aktiv:", self.chk_ocr)

        self.cmb_ocr_backend = QComboBox()
        self.cmb_ocr_backend.addItem("Lokal (RapidOCR – kein Datenversand)", "local")
        self.cmb_ocr_backend.addItem("Mistral OCR (nur im Online-Betrieb – Seitenbilder an Mistral)", "mistral")
        self.cmb_ocr_backend.setCurrentIndex(1 if settings.ocr_backend == "mistral" else 0)
        form_ocr.addRow("OCR-Backend:", self.cmb_ocr_backend)
        layout_quality.addWidget(grp_ocr)
        layout_quality.addStretch(1)

        self.tabs.addTab(tab_general, "Allgemein && Modus")
        self.tabs.addTab(tab_model, "Offline-Modell")
        self.tabs.addTab(tab_quality, "Qualität && OCR")

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        btn_ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        if btn_ok is not None:
            btn_ok.setText("Speichern")
            btn_ok.setObjectName("primaryButton")
        btn_cancel = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        if btn_cancel is not None:
            btn_cancel.setText("Abbrechen")
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)
        layout.addWidget(self.tabs, 1)
        layout.addWidget(buttons)
        self._sync_mode_fields()
        self._sync_tts_fields()
        self._on_model_preset_changed()

    def _selected_preset(self) -> dict:
        idx = max(0, min(self.cmb_model.currentIndex(), len(MODEL_PRESETS) - 1))
        return MODEL_PRESETS[idx]

    def _selected_preset_path(self) -> Path:
        return models_dir() / self._selected_preset()["filename"]

    def _effective_model_path(self) -> Path:
        custom = self.txt_model.text().strip()
        return Path(custom) if custom else self._selected_preset_path()

    def _on_model_preset_changed(self) -> None:
        preset_path = self._selected_preset_path()
        self.txt_model.setPlaceholderText(f"Automatisch (Preset): {preset_path}")
        self._update_model_hint()
        self._refresh_usage()

    def _apply_hw_recommendation(self) -> None:
        self.txt_model.clear()
        self.cmb_model.setCurrentIndex(self._hw_rec.preset_index)

    def _sync_mode_fields(self) -> None:
        is_api = self.cmb_tool.currentData() == "api"
        online = self.chk_online.isChecked()
        self.txt_api_key.setEnabled(is_api or online)
        self.txt_api_model.setEnabled(is_api or online)
        self.btn_api_test.setEnabled(is_api or online)

    def _sync_tts_fields(self) -> None:
        enabled = self.chk_tts.isChecked()
        self.txt_tts_voice.setEnabled(enabled)
        self.spin_tts_speed.setEnabled(enabled)

    def _pick_glossar(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Glossar-Datei wählen", "", "Textdateien (*.txt);;Alle Dateien (*)")
        if path:
            self.txt_glossar.setText(path)

    def _pick_output(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Zielordner wählen", self.txt_output.text())
        if path:
            self.txt_output.setText(path)

    def _pick_model_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "GGUF-Modell wählen", "", "GGUF-Modelle (*.gguf);;Alle Dateien (*)")
        if path:
            self.txt_model.setText(path)

    def _refresh_usage(self) -> None:
        model_path = self._effective_model_path()
        usage = model_manager.model_disk_usage(model_path)
        parent = model_path.parent if model_path.parent.exists() else Path.home()
        free = model_manager.free_space_bytes(parent)
        present = model_manager.is_model_present(model_path)
        state = "✓ Bereit (lokal vorhanden)" if present else "Noch nicht heruntergeladen"
        self.lbl_model_usage.setText(
            f"{state}\nPfad: {model_path}\nBelegt: {model_manager.format_bytes(usage)} · "
            f"frei auf Laufwerk: {model_manager.format_bytes(free)}"
        )

    def _update_model_hint(self) -> None:
        current = self._effective_model_path().name
        if current in LEGACY_HF_FILENAMES:
            self.lbl_model_hint.setText(
                "Hinweis: Es ist ein älteres Modell geladen. Für deutlich bessere Übersetzungen "
                "oben ein aktuelles Modell wählen und „Gewähltes Modell laden“ klicken."
            )
        else:
            self.lbl_model_hint.setText("")

    def _download_model(self) -> None:
        preset = self._selected_preset()
        s = Settings(**self.settings.to_dict())
        s.hf_repo = preset["repo"]
        s.hf_filename = preset["filename"]
        dest = self._effective_model_path()
        # Wenn kein eigener Pfad gesetzt wurde, Ziel explizit auf das gewählte Preset setzen
        s.model_path = str(dest)
        if model_manager.is_model_present(dest):
            QMessageBox.information(self, "Modell laden", f"Das gewählte Modell ist bereits vorhanden:\n{dest}")
            return
        progress = QProgressDialog(f"Modell wird geladen: {preset['filename']}", "Abbrechen", 0, 1000, self)
        progress.setWindowTitle("Modell-Download")
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(0)
        progress.setValue(0)
        worker = DownloadWorker(s)
        thread = QThread(self)
        self._dl_worker = worker
        self._dl_thread = thread
        worker.moveToThread(thread)
        thread.started.connect(worker.run)

        def _on_progress(d, t, sp):
            if t > 0:
                if progress.maximum() != 1000:
                    progress.setRange(0, 1000)
                progress.setValue(_scale_progress_permille(d, t))
            else:
                progress.setRange(0, 0)
            eta_s = fmt_duration((t - d) / sp) if (sp > 0 and t > d) else "…"
            progress.setLabelText(
                f"{preset['filename']}\n"
                f"{model_manager.format_bytes(d)} von {model_manager.format_bytes(t)} "
                f"({model_manager.format_bytes(sp)}/s · Restdauer {eta_s})"
            )

        def _stop():
            progress.reset()
            progress.hide()
            thread.quit()
            thread.wait(3000)
            self._dl_worker = None
            self._dl_thread = None
            self._refresh_usage()

        worker.progress.connect(_on_progress)
        worker.finished.connect(lambda p: (_stop(), QMessageBox.information(self, "Modell geladen", f"Fertig:\n{p}")))
        worker.failed.connect(
            lambda m: (_stop(), None if m == "abgebrochen" else QMessageBox.warning(self, "Download fehlgeschlagen", m))
        )
        worker.cancelled.connect(lambda: _stop())
        progress.canceled.connect(worker.cancel)
        progress.show()
        thread.start()

    def _delete_model(self) -> None:
        model_path = self._effective_model_path()
        if not model_manager.is_model_present(model_path):
            QMessageBox.information(self, "Modell löschen", "Es ist kein Modell an diesem Pfad vorhanden.")
            return
        answer = QMessageBox.question(
            self,
            "Modell löschen",
            f"Soll das Modell wirklich gelöscht werden?\n{model_path}\n"
            "(Es kann später jederzeit erneut heruntergeladen werden.)",
        )
        if answer == QMessageBox.StandardButton.Yes:
            freed = model_manager.delete_model(model_path)
            QMessageBox.information(self, "Modell gelöscht", f"Freigegeben: {model_manager.format_bytes(freed)}")
            self._refresh_usage()

    def _rerun_wizard(self) -> None:
        wiz = FirstStartWizard(self.settings, self)
        wiz.exec()

    def _test_api_connection(self) -> None:
        """Mistral-Verbindung im Hintergrund testen und das Ergebnis im Dialog anzeigen."""
        key = self.txt_api_key.text().strip()
        model = self.txt_api_model.text().strip() or self.settings.api_model
        endpoint = self.settings.api_endpoint
        self.btn_api_test.setEnabled(False)
        self.lbl_api_test.setVisible(True)
        self.lbl_api_test.setObjectName("hintLabel")
        _repolish(self.lbl_api_test)
        self.lbl_api_test.setText(f"Teste Verbindung zu {endpoint} (Modell: {model}) …")
        worker = _ApiTestWorker(key, model, endpoint)
        thread = QThread(self)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        self._api_test_worker = worker
        self._api_test_thread = thread

        def _finish(result) -> None:
            thread.quit()
            thread.wait(5000)
            prefix = "OK – " if result.ok else "Fehler – "
            text = prefix + result.message
            if result.details:
                text += f"\n{result.details}"
            self.lbl_api_test.setObjectName("statusOk" if result.ok else "statusErr")
            _repolish(self.lbl_api_test)
            self.lbl_api_test.setText(text)
            self._sync_mode_fields()

        worker.done.connect(_finish)
        thread.start()

    def _accept(self) -> None:
        s = self.settings
        s.theme = self.cmb_theme.currentData()
        s.source_lang = self.cmb_source_lang.currentData()
        s.target_lang = self.cmb_target_lang.currentData()
        s.auto_continue_queue = self.chk_auto_queue.isChecked()
        s.style_profile = self.cmb_style.currentData()
        s.auto_glossary = self.chk_auto_glossary.isChecked()
        s.bilingual = self.chk_bilingual.isChecked()
        s.cover_enabled = self.chk_cover.isChecked()
        s.summaries = self.chk_summaries.isChecked()
        s.tts = self.chk_tts.isChecked()
        s.tts_voice = self.txt_tts_voice.text().strip()
        s.tts_speed = round(self.spin_tts_speed.value(), 2)
        s.tool = self.cmb_tool.currentData()
        s.online_enabled = self.chk_online.isChecked()
        s.api_key = self.txt_api_key.text().strip()
        s.api_model = self.txt_api_model.text().strip() or "mistral-small-latest"
        s.temperature = self.spin_temp.value()
        s.chunk_size = self.spin_chunk.value()
        s.ocr_enabled = self.chk_ocr.isChecked()
        s.ocr_backend = self.cmb_ocr_backend.currentData()
        preset = self._selected_preset()
        s.hf_repo = preset["repo"]
        s.hf_filename = preset["filename"]
        s.glossary_path = self.txt_glossar.text().strip()
        s.output_dir = self.txt_output.text().strip()
        custom_model = self.txt_model.text().strip()
        # Wenn ein anderes Preset gewählt wurde (ohne benutzerdefinierten Pfad), passenden Preset-Pfad nutzen
        if custom_model:
            s.model_path = custom_model
        elif preset["id"] != MODEL_PRESETS[0]["id"]:
            s.model_path = str(models_dir() / preset["filename"])
        else:
            s.model_path = ""
        save_settings(s)
        self.accept()


class SummaryDialog(QDialog):
    """Zusammenfassung nach Abschluss mit 2×2-Kennzahlen, EPUB-Prüfung, Vokabel-Export & Ablageordner."""

    def __init__(self, result, tool: str, parent=None, epub_check_summary: str | None = None):
        super().__init__(parent)
        self.setWindowTitle("Übersetzung abgeschlossen")
        self.resize(620, 420)
        self.retry_requested = False
        self._result = result

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 14)
        layout.setSpacing(12)

        # Kopfbereich mit Nano-Banana-Emblem
        hdr = QHBoxLayout()
        hdr.setSpacing(12)
        emblem = theme_mod.load_pixmap("app_icon_256.png", size=(48, 48))
        if emblem is not None:
            lbl_icon = QLabel()
            lbl_icon.setPixmap(emblem)
            hdr.addWidget(lbl_icon, 0, Qt.AlignmentFlag.AlignVCenter)
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        heading = "Ihr Tolino-EPUB ist bereit!" if result.chunks_failed == 0 else "Übersetzung mit Hinweisen abgeschlossen"
        lbl_h = QLabel(heading)
        lbl_h.setObjectName("headerTitle")
        lbl_sub = QLabel(Path(result.output_path).name)
        lbl_sub.setObjectName("headerSubtitle")
        title_box.addWidget(lbl_h)
        title_box.addWidget(lbl_sub)
        hdr.addLayout(title_box, 1)
        layout.addLayout(hdr)

        # 2x2 KPI-Karten
        grid = QGridLayout()
        grid.setSpacing(10)
        words_fmt = f"{result.words:,}".replace(",", ".")
        chunk_val = f"{result.chunks_done} / {result.chunks_total}"
        if result.chunks_failed > 0:
            chunk_val += f" ({result.chunks_failed} offen)"
        metrics = [
            ("Seiten", str(result.pages)),
            ("Wörter", words_fmt),
            ("Abschnitte", chunk_val),
            ("Dauer", fmt_duration(result.duration_seconds)),
        ]
        for idx, (label, val) in enumerate(metrics):
            card = QFrame()
            card.setObjectName("metricCard")
            clay = QVBoxLayout(card)
            clay.setContentsMargins(12, 9, 12, 9)
            clay.setSpacing(2)
            l_val = QLabel(val)
            l_val.setObjectName("metricValue")
            l_lbl = QLabel(label)
            l_lbl.setObjectName("metricLabel")
            clay.addWidget(l_val)
            clay.addWidget(l_lbl)
            grid.addWidget(card, idx // 2, idx % 2)
        layout.addLayout(grid)

        # Details-Karte (Speicherort, EPUB-Prüfung, API-Verbrauch)
        detail_card = QFrame()
        detail_card.setObjectName("infoCard")
        dlay = QVBoxLayout(detail_card)
        dlay.setContentsMargins(12, 10, 12, 10)
        dlay.setSpacing(5)
        lines = [f"Gespeichert unter: {result.output_path}"]
        if epub_check_summary:
            lines.append(f"EPUB-Prüfung: {epub_check_summary}")
        if tool == "api":
            chars_fmt = f"{result.chars_sent:,}".replace(",", ".")
            lines.append(f"An Mistral gesendete Zeichen: {chars_fmt} (zur Kostenschätzung)")
        lbl_detail = QLabel("\n".join(lines))
        lbl_detail.setWordWrap(True)
        dlay.addWidget(lbl_detail)
        layout.addWidget(detail_card)

        if result.chunks_failed > 0:
            warn_card = QFrame()
            warn_card.setObjectName("warningCard")
            wlay = QVBoxLayout(warn_card)
            wlay.setContentsMargins(12, 8, 12, 8)
            lbl_warn = QLabel(
                "Hinweis: Der Zwischenspeicher wurde behalten – Sie können die fehlgeschlagenen "
                "Abschnitte jetzt gezielt nachübersetzen."
            )
            lbl_warn.setObjectName("hintLabel")
            lbl_warn.setWordWrap(True)
            wlay.addWidget(lbl_warn)
            layout.addWidget(warn_card)

        layout.addStretch(1)

        row = QHBoxLayout()
        row.setSpacing(8)
        if result.chunks_failed > 0:
            self.btn_retry = QPushButton("Fehlgeschlagene nachübersetzen")
            self.btn_retry.clicked.connect(self._request_retry)
            row.addWidget(self.btn_retry)
        if getattr(result, "vocab_rows", None):
            self.btn_summary_vocab = QPushButton("Vokabeln exportieren …")
            self.btn_summary_vocab.clicked.connect(self._export_vocab)
            row.addWidget(self.btn_summary_vocab)
        row.addStretch(1)
        btn_open = QPushButton("Ablageordner öffnen")
        btn_open.setObjectName("primaryButton")
        btn_open.clicked.connect(self._open_folder)
        btn_close = QPushButton("Schließen")
        btn_close.clicked.connect(self.accept)
        row.addWidget(btn_open)
        row.addWidget(btn_close)
        layout.addLayout(row)

    def _request_retry(self) -> None:
        self.retry_requested = True
        self.accept()

    def _open_folder(self) -> None:
        folder = str(Path(self._result.output_path).parent)
        QDesktopServices.openUrl(QUrl.fromLocalFile(folder))

    def _export_vocab(self) -> None:
        rows = getattr(self._result, "vocab_rows", [])
        if not rows:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Vokabeln als Anki-CSV speichern", "vokabeln.csv", "CSV (*.csv)"
        )
        if not path:
            return
        out = vocab_export.write_vocab_csv(rows, path)
        QMessageBox.information(self, "Vokabeln exportiert", f"{len(rows)} Einträge gespeichert unter:\n{out}")


class MainWindow(QMainWindow):
    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle(theme_mod.window_title(settings.theme))
        self.resize(980, 800)
        self.setMinimumSize(820, 680)
        self.setAcceptDrops(True)
        self._worker: _Worker | None = None
        self._update_check_thread: QThread | None = None
        self._update_check_worker: _UpdateCheckWorker | None = None
        self._last_vocab_rows: list = []

        central = QWidget(self)
        central.setObjectName("central")  # transparent, damit der Farbverlauf des Fensters sichtbar bleibt
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(10)

        # --- Brand-Kopfbereich: Nano-Banana-Emblem, Titel, Chips & Schnellzugriffe ---
        header_card = QFrame()
        header_card.setObjectName("brandHeader")
        header_row = QHBoxLayout(header_card)
        header_row.setContentsMargins(14, 10, 14, 10)
        header_row.setSpacing(12)

        emblem_pm = theme_mod.load_pixmap("app_icon_256.png", size=(48, 48))
        self.lbl_brand_icon = QLabel()
        if emblem_pm is not None:
            self.lbl_brand_icon.setPixmap(emblem_pm)
            self.lbl_brand_icon.setFixedSize(48, 48)
            header_row.addWidget(self.lbl_brand_icon, 0, Qt.AlignmentFlag.AlignVCenter)

        title_col = QVBoxLayout()
        title_col.setSpacing(4)
        title_line = QHBoxLayout()
        title_line.setSpacing(8)
        self.lbl_title = QLabel("Gideon's Übersetzer")
        self.lbl_title.setObjectName("headerTitle")
        self.lbl_version = QLabel(f"v{__version__}")
        self.lbl_version.setObjectName("versionBadge")
        # saisonaler Gruß (z. B. "🍂 Herbst") als Pill-Badge im automatischen Design
        self.lbl_season = QLabel(theme_mod.season_label(settings.theme))
        self.lbl_season.setObjectName("seasonBadge")
        self.lbl_season.setVisible(bool(self.lbl_season.text()))
        title_line.addWidget(self.lbl_title)
        title_line.addWidget(self.lbl_version, 0, Qt.AlignmentFlag.AlignVCenter)
        title_line.addWidget(self.lbl_season, 0, Qt.AlignmentFlag.AlignVCenter)
        title_line.addStretch(1)

        meta_line = QHBoxLayout()
        meta_line.setSpacing(8)
        self.lbl_subtitle = QLabel("PDF · EPUB · DOCX lokal übersetzen → Tolino-EPUB")
        self.lbl_subtitle.setObjectName("headerSubtitle")
        self.lbl_lang_chip = QLabel()
        self.lbl_lang_chip.setObjectName("langChip")
        meta_line.addWidget(self.lbl_subtitle, 0, Qt.AlignmentFlag.AlignVCenter)
        meta_line.addWidget(self.lbl_lang_chip, 0, Qt.AlignmentFlag.AlignVCenter)
        meta_line.addStretch(1)

        title_col.addLayout(title_line)
        title_col.addLayout(meta_line)
        header_row.addLayout(title_col, 1)

        self.btn_update = QPushButton("Update")
        self.btn_update.setObjectName("ghostButton")
        self.btn_update.setToolTip("Manuell nach neuer Version auf GitHub suchen (kontaktiert api.github.com)")
        self.btn_update.clicked.connect(self._check_update)
        self.btn_report = QPushButton("Diagnose")
        self.btn_report.setObjectName("ghostButton")
        self.btn_report.setToolTip("Diagnose-Report als Markdown-Datei speichern (kein API-Schlüssel, keine Buchinhalte)")
        self.btn_report.clicked.connect(self._create_report)
        self.btn_settings = QPushButton("Einstellungen …")
        self.btn_settings.setToolTip("Design, Sprachen, Offline-Modell, Online-Notnagel, Hörbuch und OCR konfigurieren")
        self.btn_settings.clicked.connect(self._open_settings)
        header_row.addWidget(self.btn_update, 0, Qt.AlignmentFlag.AlignVCenter)
        header_row.addWidget(self.btn_report, 0, Qt.AlignmentFlag.AlignVCenter)
        header_row.addWidget(self.btn_settings, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(header_card)

        # --- Schritt 1: Dokumente auswählen (Warteschlange + illustrierte Dropzone) ---
        self.grp_queue = QGroupBox("1. Dokumente auswählen (Warteschlange)")
        queue_layout = QVBoxLayout(self.grp_queue)
        queue_layout.setSpacing(7)

        queue_row = QHBoxLayout()
        queue_row.setSpacing(10)

        self.queue_stack = QStackedWidget()

        # Seite 0: Illustrierte Empty-State Dropzone (Nano Banana)
        self.drop_zone_card = QFrame()
        self.drop_zone_card.setObjectName("dropZoneCard")
        self.drop_zone_card.setProperty("dragActive", False)
        dz_layout = QHBoxLayout(self.drop_zone_card)
        dz_layout.setContentsMargins(16, 12, 16, 12)
        dz_layout.setSpacing(16)

        eq_pm = theme_mod.load_pixmap("empty_queue.png", size=(240, 120))
        self.lbl_empty_art = QLabel()
        if eq_pm is not None:
            self.lbl_empty_art.setPixmap(eq_pm)
            self.lbl_empty_art.setAlignment(Qt.AlignmentFlag.AlignCenter)
            dz_layout.addWidget(self.lbl_empty_art, 0, Qt.AlignmentFlag.AlignVCenter)

        dz_text_col = QVBoxLayout()
        dz_text_col.setSpacing(4)
        dz_title = QLabel("Bücher hier ablegen (Drag & Drop)")
        dz_title.setObjectName("dropZoneTitle")
        self.lbl_drop_hint = QLabel(
            "Ziehen Sie PDF-, EPUB- oder DOCX-Dateien direkt in dieses Fenster – "
            "mehrere Bücher werden automatisch nacheinander übersetzt."
        )
        self.lbl_drop_hint.setObjectName("hintLabel")
        self.lbl_drop_hint.setWordWrap(True)
        self.btn_drop_add = QPushButton("+ Dokumente auswählen …")
        self.btn_drop_add.clicked.connect(self._add_files)
        dz_text_col.addStretch(1)
        dz_text_col.addWidget(dz_title)
        dz_text_col.addWidget(self.lbl_drop_hint)
        dz_btn_row = QHBoxLayout()
        dz_btn_row.addWidget(self.btn_drop_add)
        dz_btn_row.addStretch(1)
        dz_text_col.addSpacing(4)
        dz_text_col.addLayout(dz_btn_row)
        dz_text_col.addStretch(1)
        dz_layout.addLayout(dz_text_col, 1)

        # Seite 1: Warteschlangen-Liste (mit Drag-&-Drop-Neusortierung)
        self.list_files = QListWidget()
        self.list_files.setToolTip(
            "Dokumente in dieser Reihenfolge übersetzen (PDF, EPUB, DOCX) – per Ziehen umsortierbar"
        )
        self.list_files.setMinimumHeight(130)
        self.list_files.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.list_files.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.list_files.model().rowsInserted.connect(self._sync_queue_view)
        self.list_files.model().rowsRemoved.connect(self._sync_queue_view)
        self.list_files.model().rowsMoved.connect(self._on_queue_reordered)
        self.list_files.model().modelReset.connect(self._sync_queue_view)

        self.queue_stack.addWidget(self.drop_zone_card)
        self.queue_stack.addWidget(self.list_files)
        self.queue_stack.setMinimumHeight(140)

        queue_btns = QVBoxLayout()
        queue_btns.setSpacing(6)
        self.btn_add = QPushButton("+ Dokumente hinzufügen …")
        self.btn_add.clicked.connect(self._add_files)
        self.btn_remove = QPushButton("Auswahl entfernen")
        self.btn_remove.clicked.connect(self._remove_selected)
        self.btn_clear = QPushButton("Liste leeren")
        self.btn_clear.clicked.connect(self._clear_files)
        self.btn_postedit = QPushButton("Nachbearbeiten …")
        self.btn_postedit.setToolTip(
            "Übersetzung eines Dokuments aus der Liste nachbearbeiten (Zwischenspeicher) + KI-Recherche zu Begriffen"
        )
        self.btn_postedit.clicked.connect(self._post_edit)
        for b in (self.btn_add, self.btn_remove, self.btn_clear, self.btn_postedit):
            queue_btns.addWidget(b)
        queue_btns.addStretch(1)

        queue_row.addWidget(self.queue_stack, 1)
        queue_row.addLayout(queue_btns)
        queue_layout.addLayout(queue_row)
        self.lbl_queue_summary = QLabel("Noch keine Dokumente in der Warteschlange.")
        self.lbl_queue_summary.setObjectName("hintLabel")
        queue_layout.addWidget(self.lbl_queue_summary)
        layout.addWidget(self.grp_queue)

        # --- Schritt 2: Ausgabe & Optionen ---
        self.grp_options = QGroupBox("2. Ausgabe && Übersetzungsmodus")
        opts_form = QFormLayout(self.grp_options)
        opts_form.setSpacing(7)

        out_row = QHBoxLayout()
        self.txt_output = QLineEdit(str(settings.resolved_output_dir()))
        self.txt_output.setToolTip("Hier werden die fertigen Tolino-EPUB-Dateien abgelegt")
        btn_out = QPushButton("Ordner wählen …")
        btn_out.clicked.connect(lambda: self._pick_dir(self.txt_output))
        btn_open_out = QPushButton("Ordner öffnen")
        btn_open_out.setToolTip("Zielordner im Datei-Explorer öffnen")
        btn_open_out.clicked.connect(self._open_output_dir)
        out_row.addWidget(self.txt_output, 1)
        out_row.addWidget(btn_out)
        out_row.addWidget(btn_open_out)
        opts_form.addRow("Zielordner (EPUB):", out_row)

        glossar_row = QHBoxLayout()
        self.txt_glossar = QLineEdit(settings.glossary_path)
        self.txt_glossar.setPlaceholderText("Optional: eigene Wortliste („Begriff = Übersetzung“ pro Zeile)")
        btn_glossar = QPushButton("Datei wählen …")
        btn_glossar.clicked.connect(
            lambda: self._pick_file(self.txt_glossar, "Glossar wählen", "Textdateien (*.txt);;Alle (*)")
        )
        glossar_row.addWidget(self.txt_glossar, 1)
        glossar_row.addWidget(btn_glossar)
        opts_form.addRow("Glossar (optional):", glossar_row)

        mode_row = QHBoxLayout()
        self.lbl_tool = QLabel()
        self.lbl_tool.setObjectName("modeBadge")
        btn_change_mode = QPushButton("Modus / Modell ändern …")
        btn_change_mode.clicked.connect(self._open_settings)
        mode_row.addWidget(self.lbl_tool, 1)
        mode_row.addWidget(btn_change_mode)
        opts_form.addRow("Aktives Werkzeug:", mode_row)
        layout.addWidget(self.grp_options)

        # --- Schritt 3: Start, Fortschritt & Live-Einblick ---
        self.grp_run = QGroupBox("3. Übersetzung && Live-Einblick")
        run_layout = QVBoxLayout(self.grp_run)
        run_layout.setSpacing(8)

        action_row = QHBoxLayout()
        action_row.setSpacing(8)
        self.btn_start = QPushButton("Übersetzen starten")
        self.btn_start.setObjectName("primaryButton")
        self.btn_start.clicked.connect(self._start)
        self.btn_cancel = QPushButton("Abbrechen")
        self.btn_cancel.setObjectName("dangerButton")
        self.btn_cancel.setEnabled(False)
        self.btn_cancel.clicked.connect(self._cancel)
        self.btn_vocab = QPushButton("Vokabeln exportieren …")
        self.btn_vocab.setToolTip("Erkannte Begriffe & Vokabeln des letzten übersetzten Buchs als Anki-CSV exportieren")
        self.btn_vocab.setEnabled(False)
        self.btn_vocab.clicked.connect(self._export_vocab)

        action_row.addWidget(self.btn_start)
        action_row.addWidget(self.btn_cancel)
        action_row.addSpacing(6)
        self.progress = QProgressBar()
        self.progress.setValue(0)
        action_row.addWidget(self.progress, 1)
        action_row.addSpacing(6)
        action_row.addWidget(self.btn_vocab)
        run_layout.addLayout(action_row)

        status_row = QHBoxLayout()
        self.lbl_status = QLabel("Bereit – Dokumente hinzufügen und „Übersetzen starten“ klicken.")
        self.lbl_eta = QLabel("")
        self.lbl_eta.setObjectName("hintLabel")
        status_row.addWidget(self.lbl_status, 1)
        status_row.addWidget(self.lbl_eta)
        run_layout.addLayout(status_row)

        # Reiter für Live-Textprobe (Serife) und Protokoll (Monospace)
        self.output_tabs = QTabWidget()
        self.output_tabs.setMinimumHeight(140)
        self.txt_preview = QPlainTextEdit()
        self.txt_preview.setObjectName("previewText")
        self.txt_preview.setReadOnly(True)
        self.txt_preview.setPlaceholderText(
            "Hier erscheint während der Übersetzung live der übersetzte Text des aktuellen Abschnitts …"
        )
        self.txt_log = QPlainTextEdit()
        self.txt_log.setObjectName("logText")
        self.txt_log.setReadOnly(True)
        self.txt_log.setMaximumBlockCount(500)
        self.txt_log.setPlaceholderText("Schritte, Kapitel-Erkennung, EPUB-Prüfung und Hinweise werden hier protokolliert …")
        self.output_tabs.addTab(self.txt_preview, "Live-Textprobe (aktueller Abschnitt)")
        self.output_tabs.addTab(self.txt_log, "Protokoll && Details")
        run_layout.addWidget(self.output_tabs, 1)
        layout.addWidget(self.grp_run, 1)

        self._refresh_tool_label()
        self._refresh_lang_chip()
        self._load_persisted_queue()
        self._sync_queue_view()
        if self.settings.auto_continue_queue:
            pending = queue_store.paths_of(queue_store.load_queue(), only_pending=True)
            if pending:
                # erst rendern lassen, dann automatisch starten
                QTimer.singleShot(0, self._start)

    # --- Anzeige ---

    def _sync_queue_view(self, *_args) -> None:
        has_items = self.list_files.count() > 0
        self.queue_stack.setCurrentIndex(1 if has_items else 0)
        self.btn_remove.setEnabled(has_items)
        self.btn_clear.setEnabled(has_items)
        self.btn_postedit.setEnabled(has_items)
        if hasattr(self, "lbl_queue_summary"):
            self._refresh_queue_summary()

    def _on_queue_reordered(self, *_args) -> None:
        self._save_queue()
        self._refresh_queue_summary()

    def _refresh_lang_chip(self) -> None:
        src = _LANG_SHORT.get(self.settings.source_lang, self.settings.source_lang.upper())
        tgt = _LANG_SHORT.get(self.settings.target_lang, self.settings.target_lang.upper())
        style = _STYLE_SHORT.get(self.settings.style_profile, self.settings.style_profile)
        self.lbl_lang_chip.setText(f"{src} → {tgt} · {style}")

    def _on_worker_log(self, message: str) -> None:
        report_mod.add_log_line(message)
        self.txt_log.appendPlainText(message)

    def _create_report(self) -> None:
        try:
            path = report_mod.write_report(self.settings)
        except OSError as exc:
            QMessageBox.warning(self, "Report", f"Report konnte nicht gespeichert werden: {exc}")
            return
        QMessageBox.information(
            self,
            "Report erstellt",
            f"Diagnose-Report gespeichert unter:\n{path}\n\n"
            "Zum Fehlerfinden/Qualität verbessern einfach diese Markdown-Datei weitergeben "
            "(enthält keinen API-Schlüssel und keine Buchinhalte).",
        )

    def _check_update(self) -> None:
        if self._update_check_thread is not None and self._update_check_thread.isRunning():
            return
        self.btn_update.setEnabled(False)
        self.lbl_status.setText("Prüfe auf neue Version (GitHub) …")
        worker = _UpdateCheckWorker()
        thread = QThread(self)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.finished.connect(self._on_update_check_finished)
        worker.failed.connect(self._on_update_check_failed)
        self._update_check_worker = worker
        self._update_check_thread = thread
        thread.start()

    def _stop_update_check_thread(self) -> None:
        if self._update_check_thread is not None:
            self._update_check_thread.quit()
            self._update_check_thread.wait(3000)
            self._update_check_thread = None
        self._update_check_worker = None
        self.btn_update.setEnabled(True)

    def _on_update_check_finished(self, release) -> None:
        self._stop_update_check_thread()
        if release is None:
            self.lbl_status.setText(f"Version {__version__} ist aktuell.")
            QMessageBox.information(self, "Update", f"Version {__version__} ist aktuell – kein Update verfügbar.")
            return
        self.lbl_status.setText(f"Update verfügbar: v{release['version']}")
        answer = QMessageBox.question(
            self,
            "Update verfügbar",
            f"Neue Version v{release['version']} ist verfügbar (installiert: v{__version__}).\n\n"
            f"Jetzt {release['asset_name']} herunterladen und installieren?\n"
            "Hinweis: Dafür wurde api.github.com kontaktiert; der Installer wird von github.com geladen.",
        )
        if answer == QMessageBox.StandardButton.Yes:
            self._download_update(release)

    def _on_update_check_failed(self, message: str) -> None:
        self._stop_update_check_thread()
        self.lbl_status.setText("Update-Prüfung fehlgeschlagen.")
        QMessageBox.warning(self, "Update", f"Update-Prüfung fehlgeschlagen: {message}")

    def _download_update(self, release: dict) -> None:
        from . import updater

        self._update_progress = QProgressDialog(f"Update v{release['version']} wird geladen …", "Abbrechen", 0, 1000, self)
        self._update_progress.setWindowTitle("Update")
        self._update_progress.setWindowModality(Qt.WindowModality.WindowModal)
        self._update_progress.setValue(0)
        self._update_thread = QThread(self)
        self._update_worker = _UpdateWorker(release, updater.default_download_dir())
        self._update_worker.moveToThread(self._update_thread)
        self._update_thread.started.connect(self._update_worker.run)
        self._update_worker.progress.connect(self._on_update_progress)
        self._update_worker.finished.connect(self._on_update_finished)
        self._update_worker.failed.connect(self._on_update_failed)
        self._update_progress.canceled.connect(self._update_worker.cancel)
        self._update_progress.setMinimumDuration(0)
        self._update_progress.show()
        self._update_thread.start()

    def _on_update_progress(self, done: int, total: int, speed: float) -> None:
        if total > 0:
            if self._update_progress.maximum() != 1000:
                self._update_progress.setRange(0, 1000)
            self._update_progress.setValue(_scale_progress_permille(done, total))
        else:
            self._update_progress.setRange(0, 0)
        self._update_progress.setLabelText(
            f"{model_manager.format_bytes(done)} / {model_manager.format_bytes(total)} "
            f"({model_manager.format_bytes(speed)}/s)"
        )

    def _on_update_finished(self, path: str) -> None:
        self._update_progress.reset()
        self._update_progress.hide()
        self._update_thread.quit()
        self._update_thread.wait(3000)
        from . import updater

        answer = QMessageBox.question(
            self,
            "Update heruntergeladen",
            f"Installer gespeichert: {path}\n\nJetzt installieren? Die App wird dabei beendet und aktualisiert.",
        )
        if answer == QMessageBox.StandardButton.Yes:
            updater.run_installer(Path(path))
            QApplication.quit()

    def _on_update_failed(self, message: str) -> None:
        self._update_progress.reset()
        self._update_progress.hide()
        self._update_thread.quit()
        self._update_thread.wait(3000)
        if message != "abgebrochen":
            QMessageBox.warning(self, "Update", f"Update-Download fehlgeschlagen: {message}")

    def _refresh_tool_label(self) -> None:
        if self.settings.tool == "api":
            if self.settings.online_enabled:
                self.lbl_tool.setText(f"Mistral-API ({self.settings.api_model}) · Online EIN – sendet Buchtext")
                self.lbl_tool.setToolTip("Online-Betrieb aktiv: Buchtext wird zur Übersetzung an api.mistral.ai gesendet.")
                self.lbl_tool.setProperty("state", "online")
            else:
                self.lbl_tool.setText("Mistral-API · Online AUS (inaktiv)")
                self.lbl_tool.setToolTip("Online-Betrieb ist ausgeschaltet – es werden keine Daten übertragen.")
                self.lbl_tool.setProperty("state", "warn")
        else:
            model_path = self.settings.resolved_model_path()
            present = model_manager.is_model_present(model_path)
            if present:
                self.lbl_tool.setText(f"OFFLINE · Bereit ({model_path.name}) · 100 % lokal")
                self.lbl_tool.setToolTip(f"Lokales Modell bereit ({model_path}) – kein Buchinhalt verlässt das Gerät.")
                self.lbl_tool.setProperty("state", "ready")
            else:
                self.lbl_tool.setText("OFFLINE · Modell noch nicht geladen · 100 % lokal")
                self.lbl_tool.setToolTip("Empfohlener Offline-Modus – Modell über „Modus / Modell ändern …“ laden.")
                self.lbl_tool.setProperty("state", "warn")
        _repolish(self.lbl_tool)

    def _open_output_dir(self) -> None:
        folder = Path(self.txt_output.text().strip() or str(self.settings.resolved_output_dir()))
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    # --- Persistente Warteschlange (queue.json) ---

    def _listed_paths(self) -> list[Path]:
        return [Path(self.list_files.item(i).text()) for i in range(self.list_files.count())]

    def _load_persisted_queue(self) -> None:
        """Lädt die gespeicherte Warteschlange in die Liste (Reihenfolge bleibt erhalten)."""
        entries = queue_store.load_queue()
        for e in entries:
            p = e.path
            if not self.list_files.findItems(p, Qt.MatchFlag.MatchExactly):
                self.list_files.addItem(p)
        self._refresh_queue_summary()

    def _save_queue(self) -> None:
        """Speichert die aktuelle Liste als Warteschlange; Status aus queue.json bleibt erhalten."""
        old = {str(Path(e.path).expanduser()): e.status for e in queue_store.load_queue()}
        entries = []
        for p in self._listed_paths():
            key = str(p.expanduser())
            entries.append(queue_store.QueueEntry(path=str(p), status=old.get(key, queue_store.STATUS_PENDING)))
        queue_store.save_queue(entries)

    def _add_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Dokumente zur Warteschlange hinzufügen",
            "",
            "Dokumente (*.pdf *.epub *.docx);;Alle Dateien (*)",
        )
        for p in paths:
            if not self.list_files.findItems(p, Qt.MatchFlag.MatchExactly):
                self.list_files.addItem(p)
        self._save_queue()
        self._refresh_queue_summary()

    def _post_edit(self) -> None:
        from .postedit import PostEditDialog

        item = self.list_files.currentItem() or (self.list_files.item(0) if self.list_files.count() else None)
        if item is None:
            QMessageBox.information(self, "Nachbearbeiten", "Bitte zuerst ein Dokument in der Warteschlange auswählen.")
            return
        dlg = PostEditDialog(Path(item.text()), self.settings, self)
        dlg.exec()
        self._refresh_queue_summary()

    def _remove_selected(self) -> None:
        for item in self.list_files.selectedItems():
            self.list_files.takeItem(self.list_files.row(item))
        self._save_queue()
        self._refresh_queue_summary()

    def _clear_files(self) -> None:
        self.list_files.clear()
        self._save_queue()
        self._refresh_queue_summary()

    def _refresh_queue_summary(self) -> None:
        paths = self._listed_paths()
        if not paths:
            self.lbl_queue_summary.setText("Noch keine Dokumente in der Warteschlange.")
            return
        summary = intelligence.summarize_queue(paths, cache_loader=TranslationCache.load)
        parts = [
            f"{summary.file_count} Dokument(e)",
            f"gesamt {model_manager.format_bytes(summary.total_bytes)}",
        ]
        status_map = {str(Path(e.path).expanduser()): e.status for e in queue_store.load_queue()}
        done = sum(1 for p in paths if status_map.get(str(p.expanduser())) == queue_store.STATUS_DONE)
        if done:
            parts.append(f"{done} bereits fertig")
        if summary.cached_count:
            parts.append(f"{summary.cached_count} mit Zwischenspeicher (fortsetzbar)")
        if summary.missing_count:
            parts.append(f"{summary.missing_count} Datei(en) nicht gefunden")
        self.lbl_queue_summary.setText("Warteschlange: " + " · ".join(parts))

    def _pick_file(self, edit: QLineEdit, title: str, filt: str) -> None:
        path, _ = QFileDialog.getOpenFileName(self, title, "", filt)
        if path:
            edit.setText(path)

    def _pick_dir(self, edit: QLineEdit) -> None:
        path = QFileDialog.getExistingDirectory(self, "Zielordner wählen", edit.text())
        if path:
            edit.setText(path)

    def _set_drag_highlight(self, active: bool) -> None:
        self.drop_zone_card.setProperty("dragActive", active)
        _repolish(self.drop_zone_card)

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls() and any(
            u.toLocalFile().lower().endswith((".pdf", ".epub", ".docx")) for u in event.mimeData().urls()
        ):
            self._set_drag_highlight(True)
            event.acceptProposedAction()

    def dragLeaveEvent(self, event) -> None:
        self._set_drag_highlight(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:
        self._set_drag_highlight(False)
        added = False
        for url in event.mimeData().urls():
            local = url.toLocalFile()
            if local.lower().endswith((".pdf", ".epub", ".docx")):
                if not self.list_files.findItems(local, Qt.MatchFlag.MatchExactly):
                    self.list_files.addItem(local)
                added = True
        if added:
            self._save_queue()
            self._refresh_queue_summary()
            event.acceptProposedAction()

    # --- Einstellungen ---

    def _open_settings(self) -> None:
        dlg = SettingsDialog(self.settings, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.txt_glossar.setText(self.settings.glossary_path)
            self.txt_output.setText(str(self.settings.resolved_output_dir()))
            self._refresh_tool_label()
            self._refresh_lang_chip()
            # Design live übernehmen (saisonale Palette, Fenstertitel, Gruß-Label)
            if QApplication.instance() is not None:
                theme_mod.apply_theme(QApplication.instance(), self.settings.theme)
            self.setWindowTitle(theme_mod.window_title(self.settings.theme))
            self.lbl_season.setText(theme_mod.season_label(self.settings.theme))
            self.lbl_season.setVisible(bool(self.lbl_season.text()))

    # --- Übersetzung starten / abbrechen ---

    def _start(self) -> None:
        paths = [Path(self.list_files.item(i).text()) for i in range(self.list_files.count())]
        paths = [p for p in paths if p.is_file()]
        if not paths:
            QMessageBox.warning(
                self, "Keine Dokumente", "Bitte zuerst Dokumente (PDF, EPUB oder DOCX) zur Warteschlange hinzufügen."
            )
            return
        if self.settings.tool == "offline" and not model_manager.is_model_present(self.settings.resolved_model_path()):
            answer = QMessageBox.question(
                self,
                "Modell fehlt",
                "Das Offline-Modell ist noch nicht geladen. Jetzt laden?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if answer == QMessageBox.StandardButton.Yes:
                self._open_settings()
            return
        if self.settings.tool == "api" and not self.settings.online_enabled:
            QMessageBox.information(
                self,
                "Online-Betrieb ausgeschaltet",
                "Der Online-Betrieb ist ausgeschaltet. Bitte in den Einstellungen bewusst einschalten "
                "(der Buchtext wird dann an Mistral übertragen) oder den Offline-Modus verwenden.",
            )
            return

        self.settings.glossary_path = self.txt_glossar.text().strip()
        self.settings.output_dir = self.txt_output.text().strip()
        save_settings(self.settings)

        resume = True
        existing = [p for p in paths if TranslationCache.load(p) is not None]
        if existing:
            answer = QMessageBox.question(
                self,
                "Übersetzung fortsetzen?",
                f"Für {len(existing)} Dokument(e) existiert ein Zwischenspeicher mit bereits übersetzten Abschnitten.\n\n"
                "Soll fortgesetzt werden?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            resume = answer == QMessageBox.StandardButton.Yes

        self._start_worker(paths, resume=resume, retry_failed=False)

    def _start_worker(self, paths: list[Path], resume: bool = True, retry_failed: bool = False) -> None:
        self.txt_preview.clear()
        self.txt_log.clear()
        self.progress.setValue(0)
        self.btn_start.setEnabled(False)
        self.btn_cancel.setEnabled(True)
        if retry_failed:
            self.lbl_status.setText(f"Fehlgeschlagene Abschnitte nachübersetzen: {paths[0].name} …")
        else:
            self.lbl_status.setText(f"Warteschlange: {len(paths)} Dokument(e) …")

        self._worker = _Worker(paths, self.settings, self, resume=resume, retry_failed=retry_failed)
        w = self._worker
        w.log.connect(self._on_worker_log)
        w.status.connect(self.lbl_status.setText)
        w.progress.connect(self._on_progress)
        w.eta.connect(lambda e: self.lbl_eta.setText(f"Geschätzte Restdauer: {fmt_duration(e)}" if e else ""))
        w.preview.connect(self._append_preview)
        w.finished.connect(self._on_finished)
        w.failed.connect(self._on_failed)
        w.cancelled.connect(self._on_cancelled)
        w.start()

    def _on_progress(self, done: int, total: int) -> None:
        self.progress.setMaximum(total)
        self.progress.setValue(done)

    def _append_preview(self, text: str) -> None:
        self.txt_preview.moveCursor(QTextCursor.MoveOperation.End)
        self.txt_preview.insertPlainText(text)
        plain = self.txt_preview.toPlainText()
        if len(plain) > 4000:
            self.txt_preview.setPlainText(plain[-4000:])

    def _cancel(self) -> None:
        if self._worker is not None:
            self.btn_cancel.setEnabled(False)
            self.lbl_status.setText("Abbruch wird wirksam …")
            self._worker.cancel()

    def _on_finished(self, results) -> None:
        self.btn_start.setEnabled(True)
        self.btn_cancel.setEnabled(False)
        self.lbl_eta.setText("")
        # Status der Warteschlange persistieren (queue.json)
        entries = queue_store.load_queue()
        for r in results:
            queue_store.mark_status(
                entries, r["path"], queue_store.STATUS_DONE if r["ok"] else queue_store.STATUS_FAILED
            )
        queue_store.save_queue(entries)
        self._refresh_queue_summary()
        ok = [r for r in results if r["ok"]]
        failed = [r for r in results if not r["ok"]]
        # Vokabeln des letzten erfolgreichen Laufs für den Export-Button merken
        self._last_vocab_rows = list(getattr(ok[-1]["result"], "vocab_rows", []) or []) if ok else []
        self.btn_vocab.setEnabled(bool(self._last_vocab_rows))
        # EPUB-Strukturprüfung direkt nach dem Export ins Protokoll schreiben
        last_check_summary: str | None = None
        for r in ok:
            try:
                chk = epub_check.check_epub(r["result"].output_path)
                last_check_summary = chk.summary_line()
                self.txt_log.appendPlainText(last_check_summary)
                for e in chk.errors[:5]:
                    self.txt_log.appendPlainText("  FEHLER: " + e)
            except Exception as exc:
                self.txt_log.appendPlainText(f"EPUB-Prüfung übersprungen: {exc}")
        self.lbl_status.setText(f"Fertig: {len(ok)}/{len(results)} erfolgreich.")
        if len(results) == 1 and ok:
            result = ok[0]["result"]
            doc_path = ok[0]["path"]
            self.txt_log.appendPlainText("EPUB geschrieben: " + str(result.output_path))
            dlg = SummaryDialog(result, self.settings.tool, self, epub_check_summary=last_check_summary)
            dlg.exec()
            if dlg.retry_requested:
                self._start_worker([doc_path], resume=True, retry_failed=True)
            return
        lines = []
        for r in results:
            if r["ok"]:
                lines.append(f"OK: {r['path'].name} → {r['result'].output_path.name}")
            else:
                lines.append(f"FEHLER: {r['path'].name} – {r['error']}")
        QMessageBox.information(
            self,
            "Warteschlange fertig",
            f"{len(ok)}/{len(results)} erfolgreich, {len(failed)} fehlgeschlagen.\n\n" + "\n".join(lines),
        )

    def _export_vocab(self) -> None:
        rows = getattr(self, "_last_vocab_rows", [])
        if not rows:
            QMessageBox.information(self, "Keine Vokabeln", "Bitte zuerst ein Buch erfolgreich übersetzen.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Vokabeln als Anki-CSV speichern", "vokabeln.csv", "CSV (*.csv)"
        )
        if not path:
            return
        out = vocab_export.write_vocab_csv(rows, path)
        QMessageBox.information(self, "Vokabeln exportiert", f"{len(rows)} Einträge gespeichert unter:\n{out}")

    def _on_failed(self, message: str) -> None:
        self.btn_start.setEnabled(True)
        self.btn_cancel.setEnabled(False)
        self.lbl_eta.setText("")
        self.lbl_status.setText("Fehler.")
        self.txt_log.appendPlainText("Fehler: " + message)
        QMessageBox.critical(self, "Fehler", message)

    def _on_cancelled(self) -> None:
        self.btn_start.setEnabled(True)
        self.btn_cancel.setEnabled(False)
        self.lbl_eta.setText("")
        self.lbl_status.setText("Abgebrochen.")
        self.txt_log.appendPlainText(
            "Übersetzung abgebrochen. Zwischenspeicher gesichert – beim erneuten Start desselben Dokuments "
            "kann fortgesetzt werden."
        )
        QMessageBox.information(
            self,
            "Abgebrochen",
            "Die Übersetzung wurde abgebrochen. Die bisher übersetzten Abschnitte sind gesichert; "
            "beim erneuten Start desselben Dokuments wird angeboten, fortzusetzen.",
        )

    def closeEvent(self, event) -> None:
        if self._worker is not None and self._worker.isRunning():
            answer = QMessageBox.question(
                self,
                "Übersetzung läuft noch",
                "Es läuft gerade eine Übersetzung. Wirklich abbrechen und das Fenster schließen?\n\n"
                "Die bisher übersetzten Abschnitte bleiben im Zwischenspeicher erhalten.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self._worker.cancel()
            self._worker.wait(4000)
        self._stop_update_check_thread()
        super().closeEvent(event)
