"""Hörbuch-Ausgabe per lokaler TTS (Piper, ONNX) – WAV pro Kapitel + M3U-Playlist.

Piper ist eine OPTIONALE Abhängigkeit (nicht im Installer gebündelt, damit das Paket
schlank bleibt): `pip install piper-tts`. Stimmen werden wie das LLM-Modell einmalig
von Hugging Face (rhasspy/piper-voices) geladen und unter app_data_dir()/voices liegen.

API-Stand: Piper >= 1.9.0 nutzt den Paketnamen `piper_tts` (und `SynthesisConfig.sentence_silence`);
für ältere Piper-Versionen (< 1.9) bleibt `piper` als Fallback erhalten.
"""

from __future__ import annotations

import importlib
import importlib.util
import re
import wave
from pathlib import Path

from .settings import app_data_dir
from .translator_base import CancelledError

# Standard-Stimme je Zielsprache (rhasspy/piper-voices, v1.0.0)
DEFAULT_VOICES = {
    "de": "de_DE-thorsten-medium",
    "en": "en_US-lessac-medium",
    "fr": "fr_FR-siwis-medium",
    "es": "es_ES-sharvard-medium",
    "it": "it_IT-riccardo-medium",
}

VOICES_REPO = "rhasspy/piper-voices"
VOICES_REVISION = "v1.0.0"


class TtsUnavailableError(Exception):
    """Piper ist nicht installiert oder die Stimme fehlt."""


def _import_piper():
    """Importiert `piper_tts` (Piper >= 1.9.0) oder fällt auf Legacy-`piper` zurück."""
    for mod_name in ("piper_tts", "piper"):
        try:
            return importlib.import_module(mod_name)
        except ImportError:
            continue
    raise TtsUnavailableError(
        "Piper-TTS ist nicht installiert. Bitte einmalig ausführen: pip install piper-tts "
        "(optionale Abhängigkeit, damit der Installer schlank bleibt)."
    )


def piper_available() -> bool:
    for mod_name in ("piper_tts", "piper"):
        try:
            if importlib.util.find_spec(mod_name) is not None:
                return True
        except Exception:
            continue
    return False


def voice_id_for_lang(target_lang: str, configured: str = "") -> str:
    """Konfigurierte Stimme oder Default je Zielsprache."""
    if configured:
        return configured
    return DEFAULT_VOICES.get(target_lang, DEFAULT_VOICES["de"])


def _voice_files(voice_id: str) -> tuple[str, str]:
    """HF-Pfade für .onnx + .onnx.json einer Stimme, z. B. de/de_DE/thorsten/medium/de_DE-thorsten-medium.onnx."""
    parts = voice_id.split("-")
    lang2 = parts[0].split("_")[0]  # de_DE... -> de
    quality = parts[-1]  # medium/high/low
    name_path = voice_id.rsplit("-", 1)[0].replace("-", "/", 1)  # de_DE-thorsten -> de_DE/thorsten
    base = f"{lang2}/{name_path}/{quality}/{voice_id}"
    return f"{base}.onnx", f"{base}.onnx.json"


def voices_dir() -> Path:
    return app_data_dir() / "voices"


def ensure_voice(voice_id: str) -> Path:
    """Lädt die Stimme (.onnx + .onnx.json) von Hugging Face, falls noch nicht lokal vorhanden."""
    if not piper_available():
        raise TtsUnavailableError(
            "Piper-TTS ist nicht installiert. Bitte einmalig ausführen: pip install piper-tts "
            "(optionale Abhängigkeit, damit der Installer schlank bleibt)."
        )
    from huggingface_hub import hf_hub_download

    onnx_rel, json_rel = _voice_files(voice_id)
    dest = voices_dir() / voice_id
    dest.mkdir(parents=True, exist_ok=True)
    # Flacher Pfad (lokal abgelegte Stimmen / Tests) ODER HF-Unterordner-Pfad (local_dir)
    flat_model = dest / f"{voice_id}.onnx"
    nested_model = dest / onnx_rel
    if flat_model.is_file():
        model_path = flat_model
    elif nested_model.is_file():
        model_path = nested_model
    else:
        downloaded = hf_hub_download(VOICES_REPO, onnx_rel, revision=VOICES_REVISION, local_dir=str(dest))
        model_path = Path(downloaded) if downloaded else nested_model
    cfg_path = model_path.with_name(model_path.name + ".json")
    if not cfg_path.is_file():
        hf_hub_download(VOICES_REPO, json_rel, revision=VOICES_REVISION, local_dir=str(dest))
    return model_path


_voice_cache: dict[tuple[str, int], object] = {}


def _load_voice(voice_id: str):
    piper_mod = _import_piper()
    PiperVoice = piper_mod.PiperVoice

    cache_key = (voice_id, id(PiperVoice))
    if cache_key not in _voice_cache:
        model_path = ensure_voice(voice_id)
        _voice_cache[cache_key] = PiperVoice.load(str(model_path))
    return _voice_cache[cache_key]


def _make_synthesis_config(piper_mod, length_scale: float, sentence_silence: float = 0.2):
    """Erstellt SynthesisConfig (Piper >= 1.9 inkl. sentence_silence, sonst nur length_scale)."""
    syn_cls = getattr(piper_mod, "SynthesisConfig", None)
    if syn_cls is None:
        return None
    try:
        return syn_cls(length_scale=length_scale, sentence_silence=sentence_silence)
    except TypeError:
        try:
            return syn_cls(length_scale=length_scale)
        except Exception:
            return None
    except Exception:
        return None


def synthesize_text(text: str, out_wav: Path, voice_id: str, speed: float = 1.0) -> Path:
    """Synthetisiert einen Text zu einer WAV-Datei (speed>1 = schneller, <1 = langsamer)."""
    if not text.strip():
        raise ValueError("leerer Text – nichts zu synthetisieren")
    out_wav = Path(out_wav)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    piper_mod = _import_piper()
    voice = _load_voice(voice_id)
    length_scale = 1.0 / max(0.25, min(4.0, float(speed)))  # Piper: größer = langsamer
    syn_config = _make_synthesis_config(piper_mod, length_scale=length_scale)
    with wave.open(str(out_wav), "wb") as wav_file:
        if syn_config is not None:
            voice.synthesize_wav(text, wav_file, syn_config)
        else:
            voice.synthesize_wav(text, wav_file)
    return out_wav


def synthesize_book(
    book,
    chunks,
    translations: dict[int, str | None],
    out_dir: Path,
    voice_id: str,
    speed: float = 1.0,
    progress_cb=None,
    cancel_event=None,
    chapter_titles: dict[int, str] | None = None,
) -> Path:
    """Erzeugt pro Kapitel eine WAV-Datei + playlist.m3u im Zielordner.

    chunks: die Chunks der Pipeline (gleiche Indizes wie translations).
    translations: chunk.index -> übersetzter Text. Gibt den Ordner zurück.
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    playlist: list[str] = []
    titles_map = chapter_titles or {}
    for ci, chapter in enumerate(book.chapters):
        if cancel_event is not None and cancel_event.is_set():
            raise CancelledError("Hörbuch-Erzeugung abgebrochen.")
        parts = [translations[c.index] for c in chunks if c.chapter_index == ci and translations.get(c.index)]
        text = "\n\n".join(parts).strip()
        if not text:
            continue
        raw_title = titles_map.get(ci) or chapter.title or f"Kapitel {ci + 1}"
        title = re.sub(r"[^\w\- ]+", "", raw_title)[:40].strip() or f"Kapitel {ci + 1}"
        wav_name = f"{ci + 1:02d} - {title}.wav"
        synthesize_text(text, out_dir / wav_name, voice_id=voice_id, speed=speed)
        playlist.append(wav_name)
        if progress_cb is not None:
            progress_cb(ci + 1, len(book.chapters))
    (out_dir / "playlist.m3u").write_text("#EXTM3U\n" + "\n".join(playlist) + "\n", encoding="utf-8")
    return out_dir
