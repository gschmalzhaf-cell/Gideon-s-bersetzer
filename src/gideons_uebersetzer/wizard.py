"""Erststart-Assistent: OFFLINE steht an erster Stelle (Standard), der
Online-Notnagel (Mistral-API) ist optional und wird nur nach bewusstem
Einschalten aktiv. In maximal zwei Klicks ist der Offline-Weg betriebsbereit:
"Weiter" (Offline ist vorausgewählt) → "Modell jetzt laden".
"""

from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QThread, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWizard,
    QWizardPage,
)

from . import intelligence, model_manager
from . import theme as theme_mod
from .settings import Settings, save_settings


def _fmt_eta(seconds: float) -> str:
    sec = max(0, int(seconds))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"ca. {h} h {m} min"
    if m:
        return f"ca. {m} min {s} s"
    return f"ca. {s} s"


def _scale_progress_permille(done: int, total: int) -> int:
    """Skaliert beliebige 64-Bit-Bytewerte sicher auf 0..1000 (vermeidet Qt 32-Bit-int-Überlauf > 2,14 GB)."""
    if total <= 0:
        return 0
    return max(0, min(1000, int((done * 1000) // total)))


def _make_hero_banner(parent=None) -> QLabel | None:
    pm = theme_mod.load_pixmap("wizard_hero.png", size=(580, 145), rounded_radius=10)
    if pm is None:
        return None
    lbl = QLabel(parent)
    lbl.setPixmap(pm)
    lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
    lbl.setMinimumHeight(pm.height())
    return lbl


class DownloadWorker(QObject):
    progress = Signal(object, object, float)  # bytes (64-bit-sicher), gesamt (64-bit-sicher), tempo
    finished = Signal(str)  # pfad
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, settings: Settings):
        super().__init__()
        self.settings = settings
        self.cancel_event = threading.Event()

    def cancel(self) -> None:
        self.cancel_event.set()

    def run(self) -> None:
        try:
            dest = model_manager.download_model(
                self.settings.hf_repo,
                self.settings.hf_filename,
                self.settings.resolved_model_path().parent,
                progress_cb=lambda d, t, s: self.progress.emit(d, t, s),
                cancel_event=self.cancel_event,
            )
        except model_manager.DownloadCancelled:
            self.cancelled.emit()
            return
        except model_manager.ModelError as exc:
            self.failed.emit(str(exc))
            return
        except Exception as exc:  # nie einen nackten Traceback zeigen
            self.failed.emit(f"Unerwarteter Fehler beim Modell-Download: {exc}")
            return
        self.finished.emit(str(dest))


class ModelPage(QWizardPage):
    """Seite zum einmaligen Modell-Download (Offline-Weg)."""

    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.setTitle("Offline-Modell laden")
        self.setSubTitle("Einmalig ca. 4–5 GB von Hugging Face – danach läuft alles lokal ohne Internet.")

        grp = QGroupBox("Lokales Übersetzungsmodell")
        grp_layout = QVBoxLayout(grp)
        grp_layout.setSpacing(8)
        self.info_label = QLabel()
        self.info_label.setWordWrap(True)

        hw_card = QFrame()
        hw_card.setObjectName("infoCard")
        hw_layout = QVBoxLayout(hw_card)
        hw_layout.setContentsMargins(10, 8, 10, 8)
        self.hw_label = QLabel("Hardware-Tipp: " + intelligence.recommend_model_preset().reason)
        self.hw_label.setObjectName("hintLabel")
        self.hw_label.setWordWrap(True)
        hw_layout.addWidget(self.hw_label)

        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.setVisible(False)
        self.status_label = QLabel("")
        self.status_label.setObjectName("hintLabel")
        self.status_label.setWordWrap(True)
        self.btn_download = QPushButton("Modell jetzt laden")
        self.btn_download.setObjectName("primaryButton")
        self.btn_cancel = QPushButton("Abbrechen")
        self.btn_cancel.setObjectName("dangerButton")
        self.btn_cancel.setVisible(False)
        self.btn_download.clicked.connect(self._start_download)
        self.btn_cancel.clicked.connect(self._cancel_download)
        self._worker = None
        self._thread = None

        grp_layout.addWidget(self.info_label)
        grp_layout.addWidget(hw_card)
        grp_layout.addWidget(self.progress)
        grp_layout.addWidget(self.status_label)
        row = QHBoxLayout()
        row.addWidget(self.btn_download)
        row.addWidget(self.btn_cancel)
        row.addStretch(1)
        grp_layout.addLayout(row)

        layout = QVBoxLayout(self)
        layout.addWidget(grp)
        layout.addStretch(1)
        self._update_info()

    def _update_info(self) -> None:
        model_path = self.settings.resolved_model_path()
        try:
            info = model_manager.model_file_info(self.settings.hf_repo, self.settings.hf_filename)
            size = model_manager.format_bytes(info["size"])
        except model_manager.ModelError as exc:
            size = f"(Größe unbekannt: {exc})"
        if model_manager.is_model_present(model_path):
            self.info_label.setText(
                f"Modell ist bereits vorhanden:\n{model_path}\n"
                f"Belegt: {model_manager.format_bytes(model_manager.model_disk_usage(model_path))}"
            )
            self.btn_download.setText("Erneut laden (falls beschädigt)")
        else:
            parent = model_path.parent if model_path.parent.exists() else Path.home()
            free = model_manager.free_space_bytes(parent)
            self.info_label.setText(
                f"Modell: {self.settings.hf_repo} / {self.settings.hf_filename}\n"
                f"Größe: ca. {size} – Ziel: {model_path}\n"
                f"Freier Speicherplatz: {model_manager.format_bytes(free)}\n\n"
                "Der Download kann jederzeit abgebrochen und später nahtlos fortgesetzt werden."
            )

    def _start_download(self) -> None:
        self.btn_download.setEnabled(False)
        self.progress.setRange(0, 0)
        self.progress.setVisible(True)
        self.btn_cancel.setVisible(True)
        self.status_label.setText("Verbinde mit Hugging Face …")
        self._worker = DownloadWorker(self.settings)
        self._thread = QThread(self)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.progress.connect(self._on_progress)
        self._worker.finished.connect(self._on_finished)
        self._worker.failed.connect(self._on_failed)
        self._worker.cancelled.connect(self._on_cancelled)
        self._thread.start()

    def _cancel_download(self) -> None:
        if self._worker is not None:
            self._worker.cancel()

    def _on_progress(self, done: int, total: int, speed: float) -> None:
        if total > 0:
            if self.progress.maximum() != 1000:
                self.progress.setRange(0, 1000)
            self.progress.setValue(_scale_progress_permille(done, total))
            pct = min(100.0, (done * 100.0) / total)
            self.progress.setFormat(f"{pct:.0f} %")
        else:
            self.progress.setRange(0, 0)
        eta_str = _fmt_eta((total - done) / speed) if (speed > 0 and total > done) else "…"
        self.status_label.setText(
            f"{model_manager.format_bytes(done)} von {model_manager.format_bytes(total)} "
            f"({model_manager.format_bytes(speed)}/s · Restdauer {eta_str})"
        )

    def _on_finished(self, path: str) -> None:
        self.progress.setRange(0, 1000)
        self.progress.setValue(1000)
        self.progress.setFormat("100 %")
        self.status_label.setText(f"Modell bereit: {path}")
        self.btn_cancel.setVisible(False)
        self.btn_download.setEnabled(True)
        self.btn_download.setText("Erneut laden")
        if self._thread is not None:
            self._thread.quit()
            self._thread.wait(3000)

    def _on_failed(self, message: str) -> None:
        self.status_label.setText(f"Fehler: {message}")
        self.btn_cancel.setVisible(False)
        self.btn_download.setEnabled(True)
        QMessageBox.warning(self, "Modell-Download fehlgeschlagen", message)
        if self._thread is not None:
            self._thread.quit()
            self._thread.wait(3000)

    def _on_cancelled(self) -> None:
        self.status_label.setText("Abgebrochen. Die bereits geladenen Daten bleiben erhalten – später fortsetzbar.")
        self.btn_cancel.setVisible(False)
        self.btn_download.setEnabled(True)
        if self._thread is not None:
            self._thread.quit()
            self._thread.wait(3000)


class ModePage(QWizardPage):
    """Wahl des Werkzeugs: OFFLINE (Standard, erste Stelle) oder NOTNAGEL (API)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setTitle("Wie soll übersetzt werden?")
        self.setSubTitle("Der Offline-Weg ist empfohlen, privat und an erster Stelle vorausgewählt.")

        grp_offline = QGroupBox("Empfohlen: Lokal auf Ihrem Gerät")
        off_layout = QVBoxLayout(grp_offline)
        off_layout.setSpacing(6)
        self.radio_offline = QRadioButton("OFFLINE (empfohlen, Standard)")
        self.radio_offline.setChecked(True)
        offline_desc = QLabel(
            "Die Anwendung lädt ihr Übersetzungsmodell einmalig herunter (ca. 4–5 GB) "
            "und übersetzt danach vollständig lokal auf Ihrem Gerät. Kein Internet nötig, "
            "kein API-Schlüssel nötig – kein Buchinhalt verlässt Ihr Gerät."
        )
        offline_desc.setObjectName("hintLabel")
        offline_desc.setWordWrap(True)
        offline_desc.setIndent(24)
        off_layout.addWidget(self.radio_offline)
        off_layout.addWidget(offline_desc)

        grp_online = QGroupBox("Optional: Online-Notnagel")
        on_layout = QVBoxLayout(grp_online)
        on_layout.setSpacing(6)
        self.radio_online = QRadioButton("NOTNAGEL: Mistral-API (Online-Betrieb)")

        warn_card = QFrame()
        warn_card.setObjectName("warningCard")
        warn_layout = QVBoxLayout(warn_card)
        warn_layout.setContentsMargins(10, 6, 10, 6)
        online_desc = QLabel(
            "ACHTUNG: In diesem Modus wird der Buchtext an Mistral (api.mistral.ai) übertragen. "
            "Er ist nur nach Ihrem bewussten Einschalten aktiv und niemals automatisch."
        )
        online_desc.setObjectName("hintLabel")
        online_desc.setWordWrap(True)
        warn_layout.addWidget(online_desc)

        self.key_edit = QLineEdit()
        self.key_edit.setPlaceholderText("Mistral-API-Schlüssel (optional, nur für den Online-Betrieb)")
        self.key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.model_edit = QLineEdit("mistral-small-latest")
        self.key_edit.setEnabled(False)
        self.model_edit.setEnabled(False)

        self.radio_offline.toggled.connect(self._update_enabled)
        self.radio_online.toggled.connect(self._update_enabled)

        on_layout.addWidget(self.radio_online)
        on_layout.addWidget(warn_card)
        on_layout.addSpacing(2)
        on_layout.addWidget(QLabel("API-Schlüssel:"))
        on_layout.addWidget(self.key_edit)
        on_layout.addWidget(QLabel("API-Modell:"))
        on_layout.addWidget(self.model_edit)

        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.addWidget(grp_offline)
        layout.addWidget(grp_online)
        layout.addStretch(1)

    def _update_enabled(self) -> None:
        online = self.radio_online.isChecked()
        self.key_edit.setEnabled(online)
        self.model_edit.setEnabled(online)

    def apply_to(self, settings: Settings) -> None:
        if self.radio_offline.isChecked():
            settings.tool = "offline"
            settings.online_enabled = False
        else:
            settings.tool = "api"
            settings.online_enabled = True
            settings.api_key = self.key_edit.text().strip()
            settings.api_model = self.model_edit.text().strip() or "mistral-small-latest"


class FirstStartWizard(QWizard):
    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle("Erststart-Assistent – Gideon's Übersetzer")
        self.setWizardStyle(QWizard.WizardStyle.ModernStyle)
        self.resize(680, 560)
        self.setButtonText(QWizard.WizardButton.BackButton, "← Zurück")
        self.setButtonText(QWizard.WizardButton.NextButton, "Weiter →")
        self.setButtonText(QWizard.WizardButton.FinishButton, "Fertig")
        self.setButtonText(QWizard.WizardButton.CancelButton, "Abbrechen")

        intro = QWizardPage()
        intro.setTitle("Willkommen bei Gideon's Übersetzer")
        intro.setSubTitle("Bücher (PDF, EPUB, DOCX) in EN, FR, ES, IT oder DE lokal übersetzen → Tolino-EPUB.")
        intro_layout = QVBoxLayout(intro)
        intro_layout.setSpacing(10)
        intro_hero = _make_hero_banner(intro)
        if intro_hero is not None:
            self.lbl_intro_hero = intro_hero
            intro_layout.addWidget(intro_hero)
        intro_grp = QGroupBox("Überblick")
        intro_grp_layout = QVBoxLayout(intro_grp)
        intro_text = QLabel(
            "Diese Anwendung übersetzt Bücher und Dokumente (PDF, EPUB, DOCX) in mehreren "
            "Sprachen (DE, EN, FR, ES, IT) und erzeugt fertige EPUB-Dateien für Ihren Tolino.\n\n"
            "• Standardmäßig OFFLINE: Das Übersetzungsmodell wird einmalig heruntergeladen und "
            "läuft vollständig lokal auf Ihrem Gerät. Kein Buchinhalt verlässt das Gerät.\n"
            "• Einfache Bedienung: Dokumente per Drag & Drop in die Warteschlange ziehen und "
            "„Übersetzen starten“ klicken.\n\n"
            "Im nächsten Schritt wählen Sie den Übersetzungsweg – Offline ist vorausgewählt."
        )
        intro_text.setWordWrap(True)
        intro_grp_layout.addWidget(intro_text)
        intro_layout.addWidget(intro_grp)
        intro_layout.addStretch(1)

        self.mode_page = ModePage()
        self.model_page = ModelPage(settings)

        self.addPage(intro)
        self.addPage(self.mode_page)
        self.addPage(self.model_page)

        finish = QWizardPage()
        finish.setTitle("Fertig eingerichtet")
        finish.setSubTitle("Alles bereit für Ihre erste Buchübersetzung.")
        finish.setFinalPage(True)
        finish_layout = QVBoxLayout(finish)
        finish_layout.setSpacing(10)
        finish_hero = _make_hero_banner(finish)
        if finish_hero is not None:
            self.lbl_finish_hero = finish_hero
            finish_layout.addWidget(finish_hero)
        finish_grp = QGroupBox("So geht es weiter")
        finish_grp_layout = QVBoxLayout(finish_grp)
        finish_text = QLabel(
            "Sie sind startklar:\n\n"
            "1. Ziehen Sie ein oder mehrere Bücher (PDF, EPUB, DOCX) in das Hauptfenster.\n"
            "2. Klicken Sie auf „Übersetzen starten“.\n"
            "3. Das fertige Tolino-EPUB landet in Ihrem Zielordner.\n\n"
            "Sprachpaar, Stil-Profil, Hörbuch-Ausgabe und das Design (saisonal, hell, dunkel) "
            "lassen sich jederzeit über „Einstellungen …“ oben rechts anpassen."
        )
        finish_text.setWordWrap(True)
        finish_grp_layout.addWidget(finish_text)
        finish_layout.addWidget(finish_grp)
        finish_layout.addStretch(1)
        self.addPage(finish)

    def accept(self) -> None:
        self.mode_page.apply_to(self.settings)
        if self.settings.tool == "offline" and not model_manager.is_model_present(self.settings.resolved_model_path()):
            answer = QMessageBox.question(
                self,
                "Modell noch nicht geladen",
                "Das Offline-Modell ist noch nicht heruntergeladen. Ohne Modell kann nicht offline "
                "übersetzt werden.\n\nJetzt laden oder später in den Einstellungen nachholen?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if answer == QMessageBox.StandardButton.Yes:
                self.setCurrentId(2)  # zurück zur Modell-Seite
                return
        self.settings.first_start_done = True
        save_settings(self.settings)
        super().accept()
