"""Einstellungen der Anwendung.

Die Einstellungen werden als JSON-Datei im Benutzerprofil abgelegt
(Windows: %LOCALAPPDATA%\\Tolino-Uebersetzer\\settings.json) und beim Start
automatisch geladen. Fehlende Felder werden mit Standardwerten aufgefüllt.
"""

from __future__ import annotations

import json
import os
import platform
import tempfile
from dataclasses import asdict, dataclass, fields
from pathlib import Path

DEFAULT_API_ENDPOINT = "https://api.mistral.ai/v1/chat/completions"
DEFAULT_API_MODEL = "mistral-small-latest"
DEFAULT_HF_REPO = "bartowski/Qwen2.5-7B-Instruct-GGUF"
DEFAULT_HF_FILENAME = "Qwen2.5-7B-Instruct-Q4_K_M.gguf"
# Aeltere Standard-Dateinamen: lokal vorhandene Modelle werden nicht erneut geladen.
LEGACY_HF_FILENAMES = (
    "Mistral-7B-Instruct-v0.3-Q4_K_M.gguf",  # v1.1.2 und neuer (HF-Neuschema)
    "Mistral-7B-Instruct-v0.3.Q4_K_M.gguf",  # bis v1.1.1 (altes HF-Schema, 404 seit Umbenennung)
)

# Wählbare Modelle (Einstellungen). ids bleiben stabil; repo/filename sind HF-Download.
MODEL_PRESETS = [
    {
        "id": "qwen2.5-7b",
        "label": "Qwen2.5-7B-Instruct Q4_K_M (empfohlen, ca. 4,7 GB)",
        "repo": "bartowski/Qwen2.5-7B-Instruct-GGUF",
        "filename": "Qwen2.5-7B-Instruct-Q4_K_M.gguf",
    },
    {
        "id": "translategemma-12b",
        "label": "TranslateGemma-12B-IT Q4_K_M (spezialisiert auf Übersetzung, ca. 6,8 GB)",
        "repo": "mradermacher/translategemma-12b-it-GGUF",
        "filename": "translategemma-12b-it.Q4_K_M.gguf",
    },
    {
        "id": "translategemma-4b",
        "label": "TranslateGemma-4B-IT Q4_K_M (kompakt, ca. 2,3 GB)",
        "repo": "mradermacher/translategemma-4b-it-GGUF",
        "filename": "translategemma-4b-it.Q4_K_M.gguf",
    },
]


def model_preset_index(repo: str, filename: str) -> int:
    """Index des Presets zu repo/filename; -1 bei benutzerdefiniertem Modell."""
    for i, p in enumerate(MODEL_PRESETS):
        if p["repo"] == repo and p["filename"] == filename:
            return i
    return -1
DEFAULT_CHUNK_WORDS = 1500
DEFAULT_TEMPERATURE = 0.3

# Unterstützte Ausgangssprachen (auto oder konkreter Code).
SOURCE_LANGUAGES = [
    ("auto", "Automatisch erkennen (Empfohlen)"),
    ("en", "Englisch"),
    ("fr", "Französisch"),
    ("es", "Spanisch"),
    ("it", "Italienisch"),
    ("de", "Deutsch"),
]
SOURCE_LANG_IDS = {sid for sid, _label in SOURCE_LANGUAGES}

# Wählbare Zielsprachen (Übersetzungsziel; Standard Deutsch).
TARGET_LANGUAGES = [
    ("de", "Deutsch"),
    ("en", "Englisch"),
    ("fr", "Französisch"),
    ("es", "Spanisch"),
    ("it", "Italienisch"),
]
TARGET_LANG_IDS = {tid for tid, _label in TARGET_LANGUAGES}
# Dateisuffix je Zielsprache, z. B. "Titel (englisch).epub".
TARGET_LANG_FILENAME = {
    "de": "deutsch",
    "en": "englisch",
    "fr": "französisch",
    "es": "spanisch",
    "it": "italienisch",
}
# Adjektiv je Zielsprache für Hinweistexte, z. B. „Deutsche Übersetzung“.
TARGET_LANG_ADJECTIVE = {
    "de": "Deutsche",
    "en": "Englische",
    "fr": "Französische",
    "es": "Spanische",
    "it": "Italienische",
}

# Stil- & Genre-Profile für die Übersetzung.
STYLE_PROFILES = [
    ("literary", "Roman / Belletristik (flüssig, literarisch)"),
    ("nonfiction", "Sachbuch (klar, präzise)"),
    ("technical", "Fachbuch / Technik (exakt, Fachbegriffe erhalten)"),
]
STYLE_PROFILE_IDS = {pid for pid, _label in STYLE_PROFILES}


def app_data_dir() -> Path:
    """Gibt das Konfigurationsverzeichnis im Benutzerprofil zurück."""
    local_appdata = os.environ.get("LOCALAPPDATA")
    if local_appdata:
        return Path(local_appdata) / "Tolino-Uebersetzer"
    if platform.system() == "Darwin":
        return Path.home() / "Library" / "Application Support" / "Tolino-Uebersetzer"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else Path.home() / ".config"
    return base / "Tolino-Uebersetzer"


def models_dir() -> Path:
    """Ablageordner für das Offline-Modell (%LOCALAPPDATA%\\Tolino-Uebersetzer\\models)."""
    return app_data_dir() / "models"


def cache_dir() -> Path:
    """Ablageordner für die JSON-Zwischenspeicher der Übersetzungen."""
    return app_data_dir() / "cache"


def default_settings_path() -> Path:
    return app_data_dir() / "settings.json"


def default_output_dir() -> Path:
    home = Path.home()
    docs = home / "Documents"
    return docs if docs.is_dir() else home


def default_model_path() -> Path:
    path = models_dir() / DEFAULT_HF_FILENAME
    if not path.is_file():
        for legacy_name in LEGACY_HF_FILENAMES:
            legacy = models_dir() / legacy_name
            if legacy.is_file():
                return legacy
    return path


@dataclass
class Settings:
    """Alle persistierten Einstellungen."""

    tool: str = "offline"  # "offline" oder "api"
    online_enabled: bool = False  # Online-Betrieb nur nach bewusstem Einschalten
    api_key: str = ""
    api_model: str = DEFAULT_API_MODEL
    api_endpoint: str = DEFAULT_API_ENDPOINT
    temperature: float = DEFAULT_TEMPERATURE
    chunk_size: int = DEFAULT_CHUNK_WORDS  # Wörter pro Übersetzungsabschnitt
    glossary_path: str = ""
    model_path: str = ""  # leer = Standardpfad unter models_dir()
    hf_repo: str = DEFAULT_HF_REPO
    hf_filename: str = DEFAULT_HF_FILENAME
    output_dir: str = ""  # leer = Standard-Zielordner
    ocr_enabled: bool = True  # gescannte PDF-Seiten per OCR erkennen
    ocr_backend: str = "local"  # "local" (RapidOCR) oder "mistral" (nur im Online-Betrieb)
    theme: str = "seasonal"  # "seasonal" (kuschelig, wechselt mit der Jahreszeit), "light" oder "dark"
    source_lang: str = "auto"  # "auto", "en", "fr", "es", "it", "de"
    target_lang: str = "de"  # "de", "en", "fr", "es", "it"
    style_profile: str = "literary"  # "literary", "nonfiction", "technical"
    bilingual: bool = False  # Zweisprachiges EPUB (Original + Deutsch)
    cover_enabled: bool = True
    summaries: bool = False  # Kapitel-Zusammenfassungen als Extra-Kapitel ans EPUB anhängen
    tts: bool = False  # Hörbuch erzeugen (WAV pro Kapitel via Piper, optional installiert)
    tts_voice: str = ""  # leer = Default-Stimme je Zielsprache (z. B. de_DE-thorsten-medium)
    tts_speed: float = 1.0  # 1.0 = normal, >1 schneller
    auto_glossary: bool = True  # Wiederkehrende Eigennamen vorab als Glossar erkennen
    auto_continue_queue: bool = False  # gespeicherte Warteschlange beim Start automatisch abarbeiten
    keep_cache_after_success: bool = True  # Zwischenspeicher nach Erfolg behalten (ermöglicht Post-Editing/Rebuild)
    first_start_done: bool = False

    def resolved_model_path(self) -> Path:
        return Path(self.model_path) if self.model_path else default_model_path()

    def resolved_output_dir(self) -> Path:
        return Path(self.output_dir) if self.output_dir else default_output_dir()

    def effective_ocr_backend(self, tool: str, online: bool) -> str:
        """Mistral OCR nur im Online-Betrieb mit API-Tool; sonst lokales OCR."""
        if self.ocr_backend == "mistral" and tool == "api" and online:
            return "mistral"
        return "local"

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Settings":
        known = {f.name for f in fields(cls)}
        kwargs = {k: v for k, v in data.items() if k in known}
        return cls(**kwargs)


def load_settings(path: Path | None = None) -> Settings:
    """Lädt die Einstellungen; bei fehlender oder ungültiger Datei Standardwerte."""
    path = path or default_settings_path()
    settings = Settings()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            settings = Settings.from_dict(data)
    except (OSError, ValueError):
        pass
    if settings.hf_filename in LEGACY_HF_FILENAMES and not any(
        (models_dir() / name).is_file() for name in LEGACY_HF_FILENAMES
    ):
        settings.hf_filename = DEFAULT_HF_FILENAME
    if settings.ocr_backend not in ("local", "mistral"):
        settings.ocr_backend = "local"
    if settings.theme not in ("seasonal", "light", "dark"):
        settings.theme = "seasonal"
    if settings.source_lang not in SOURCE_LANG_IDS:
        settings.source_lang = "auto"
    if settings.target_lang not in TARGET_LANG_IDS:
        settings.target_lang = "de"
    if settings.source_lang != "auto" and settings.source_lang == settings.target_lang:
        # Gleiche Ausgangs- und Zielsprache ist Unsinn -> automatische Erkennung
        settings.source_lang = "auto"
    if settings.style_profile not in STYLE_PROFILE_IDS:
        settings.style_profile = "literary"
    return settings


def save_settings(settings: Settings, path: Path | None = None) -> Path:
    """Speichert die Einstellungen atomar (eindeutige temporäre Datei + Umbenennen, POSIX 0600)."""
    path = path or default_settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(settings.to_dict(), indent=2, ensure_ascii=False)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", delete=False
        ) as fh:
            tmp_path = Path(fh.name)
            fh.write(payload)
            fh.flush()
        if os.name != "nt":
            try:
                os.chmod(tmp_path, 0o600)
            except OSError:
                pass
        os.replace(tmp_path, path)
        tmp_path = None
    finally:
        if tmp_path is not None:
            try:
                tmp_path.unlink()
            except OSError:
                pass
    return path
