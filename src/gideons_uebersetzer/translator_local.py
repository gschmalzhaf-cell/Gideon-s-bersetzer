"""Offline-Übersetzung mit eingebettetem llama.cpp (GGUF, CUDA falls verfügbar)."""

from __future__ import annotations

import ctypes
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Callable

from .translator_base import CancelledError, content_to_str


_LLAMA_LOADABLE_CACHE: dict[tuple, bool] = {}


def llama_loadable() -> bool:
    """Prüft per Subprozess, ob `import llama_cpp` im aktuellen Prozess sicher ist.

    Ein illegales CPU-Instruktions-Event (z. B. AVX-512-Wheel auf CPU ohne AVX-512,
    0xC000001D / SIGILL) beendet den Prozess hart und ist in-process NICHT fangbar –
    daher die Probe in einem eigenen Subprozess. Im PyInstaller-Bundle ist
    `sys.executable` die App-EXE selbst; dort nutzt die Probe `--probe-llama`
    statt `-c`, damit keine zweite GUI-Instanz gestartet wird.
    """
    is_frozen = bool(getattr(sys, "frozen", False))
    cache_key = (subprocess.run, sys.executable, is_frozen)
    if cache_key in _LLAMA_LOADABLE_CACHE:
        return _LLAMA_LOADABLE_CACHE[cache_key]
    cmd = [sys.executable, "--probe-llama"] if is_frozen else [sys.executable, "-c", "import llama_cpp"]
    kwargs: dict = {"capture_output": True, "timeout": 120}
    if sys.platform == "win32":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    try:
        proc = subprocess.run(cmd, **kwargs)
        ok = proc.returncode == 0
    except Exception:
        ok = False
    _LLAMA_LOADABLE_CACHE[cache_key] = ok
    return ok


def cuda_available() -> bool:
    """Prüft, ob eine NVIDIA-GPU mit CUDA-Treiber erreichbar ist."""
    if shutil.which("nvidia-smi"):
        return True
    for dll in ("nvcuda.dll", "cudart64_13.dll", "cudart64_12.dll", "cudart64_11.dll", "cudart64_10.dll"):
        try:
            ctypes.CDLL(dll)
            return True
        except OSError:
            continue
    if not llama_loadable():
        return False
    try:
        import llama_cpp

        return bool(llama_cpp.llama_supports_gpu_offload())
    except Exception:
        return False


class LocalTranslator:
    """Übersetzt lokal mit llama-cpp-python. Läuft komplett ohne Internet."""

    def __init__(self, model_path: str | Path, n_ctx: int = 8192, use_gpu: bool | None = None):
        model_path = Path(model_path)
        if not model_path.is_file():
            raise FileNotFoundError(
                f"Das Übersetzungsmodell wurde nicht gefunden: {model_path}. "
                "Bitte zuerst über „Modell laden“ herunterladen."
            )
        if not llama_loadable():
            raise RuntimeError(
                "Die llama.cpp-Bibliothek (llama-cpp-python) kann auf diesem Prozessor nicht geladen "
                "werden (illegale CPU-Instruktion – z. B. AVX-512-Wheel auf CPU ohne AVX-512). "
                "Bitte eine ältere, AVX2-kompatible Version installieren: "
                "pip install 'llama-cpp-python>=0.3.30,<0.3.36'."
            )
        from llama_cpp import Llama
        self.model_path = model_path
        self.use_gpu = cuda_available() if use_gpu is None else use_gpu
        self.n_gpu_layers = -1 if self.use_gpu else 0
        self.llm = Llama(
            model_path=str(model_path),
            n_ctx=n_ctx,
            n_gpu_layers=self.n_gpu_layers,
            verbose=False,
        )

    @property
    def gpu_warning(self) -> str | None:
        if self.use_gpu:
            return None
        return (
            "Keine CUDA-GPU erkannt – die Übersetzung läuft auf der CPU. "
            "Das dauert deutlich länger (je nach Rechner mehrere Stunden für ein Buch)."
        )

    def translate_stream(
        self,
        messages: list[dict],
        temperature: float,
        on_token: Callable[[str], None] | None = None,
        cancel_event=None,
    ) -> str:
        """Übersetzt eine Nachrichtenkette und ruft on_token je Textstück ab (Live-Vorschau)."""
        source_chars = 0
        for m in messages:
            # content kann string oder Liste von Content-Chunks sein (TranslateGemma)
            source_chars += len(content_to_str(m.get("content", "")))
        max_tokens = max(1024, min(4096, int(source_chars * 1.5) + 512))
        parts: list[str] = []
        stream = self.llm.create_chat_completion(
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            stream=True,
        )
        for chunk in stream:
            if cancel_event is not None and cancel_event.is_set():
                raise CancelledError("Übersetzung abgebrochen.")
            delta = chunk["choices"][0].get("delta", {})
            # defensiv: manche Chat-Handler liefern content als Liste von Chunks
            text = content_to_str(delta.get("content"))
            if text:
                parts.append(text)
                if on_token is not None:
                    on_token(text)
        return "".join(parts).strip()

    def translate(self, messages: list[dict], temperature: float, cancel_event=None) -> str:
        return self.translate_stream(messages, temperature, on_token=None, cancel_event=cancel_event)

    def close(self) -> None:
        llm = getattr(self, "llm", None)
        if llm is not None:
            try:
                if hasattr(llm, "close"):
                    llm.close()
            except Exception:
                pass
        try:
            del self.llm
        except Exception:
            pass
