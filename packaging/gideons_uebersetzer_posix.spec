# -*- mode: python ; coding: utf-8 -*-
r"""PyInstaller-Spec für macOS und Linux (Onedir: App-Ordner), siehe gideons_uebersetzer.spec (Windows).

Aufruf (aus dem Ordner packaging/):
    pyinstaller gideons_uebersetzer_posix.spec --clean --noconfirm --distpath dist

Ergebnis: dist/Gideons-Uebersetzer/ mit Gideons-Uebersetzer (Binary) + _internal/
Unterschiede zu Windows: keine VC-Runtime-DLLs, kein .ico-Icon (macOS braucht .icns,
Linux je nach Desktop .png – beides später optional). Piper-TTS bleibt optionale
Abhängigkeit und wird nicht gebündelt.
"""

import os

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

SPEC_DIR = SPECPATH
ASSETS_DIR = os.path.join(SPEC_DIR, "..", "src", "gideons_uebersetzer", "assets")

datas = []
if os.path.isdir(ASSETS_DIR):
    datas.append((ASSETS_DIR, os.path.join("gideons_uebersetzer", "assets")))
binaries = []
hiddenimports = [
    "gideons_uebersetzer",
    "gideons_uebersetzer.app",
    "gideons_uebersetzer.main_window",
    "gideons_uebersetzer.wizard",
    "gideons_uebersetzer.cli",
    "gideons_uebersetzer.pipeline",
    "gideons_uebersetzer.pdf_reader",
    "gideons_uebersetzer.ocr_reader",
    "gideons_uebersetzer.epub_builder",
    "gideons_uebersetzer.cover",
    "gideons_uebersetzer.translator_base",
    "gideons_uebersetzer.translator_local",
    "gideons_uebersetzer.translator_api",
    "gideons_uebersetzer.cache",
    "gideons_uebersetzer.model_manager",
    "gideons_uebersetzer.settings",
    "gideons_uebersetzer.document_reader",
    "gideons_uebersetzer.mistral_ocr",
    "gideons_uebersetzer.report",
    "gideons_uebersetzer.updater",
    "gideons_uebersetzer.theme",
    "gideons_uebersetzer.intelligence",
    "gideons_uebersetzer.queue_store",
    "gideons_uebersetzer.epub_check",
    "gideons_uebersetzer.vocab_export",
    "gideons_uebersetzer.postedit",
    "gideons_uebersetzer.tts",
    "huggingface_hub",
    "requests",
    "pymupdf",
    "ebooklib",
    "llama_cpp",
]

# Native Bibliotheken und Datendateien einsammeln (gguf-Bibliothek, pymupdf,
# OCR: ONNX-Runtime + OpenCV + RapidOCR-Modelle) – pro Collector einzeln absichern.
for pkg in ("llama_cpp", "pymupdf", "ebooklib", "docx", "huggingface_hub", "rapidocr_onnxruntime", "onnxruntime", "cv2"):
    try:
        datas += collect_data_files(pkg)
    except Exception:
        pass
    try:
        binaries += collect_dynamic_libs(pkg)
    except Exception:
        pass
    try:
        hiddenimports += collect_submodules(pkg)
    except Exception:
        pass

a = Analysis(
    [os.path.join(SPEC_DIR, "entry.py")],
    pathex=[os.path.join(SPEC_DIR, "..", "src")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "pandas", "scipy"],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    exclude_binaries=True,
    name="Gideons-Uebersetzer",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="Gideons-Uebersetzer",
)
