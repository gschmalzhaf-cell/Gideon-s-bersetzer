import re

from gideons_uebersetzer import settings


def test_default_hf_model_is_qwen25_7b():
    assert settings.DEFAULT_HF_REPO == "bartowski/Qwen2.5-7B-Instruct-GGUF"
    assert settings.DEFAULT_HF_FILENAME == "Qwen2.5-7B-Instruct-Q4_K_M.gguf"
    assert re.fullmatch(r"Qwen2\.5-7B-Instruct-Q\d_K_\w+\.gguf", settings.DEFAULT_HF_FILENAME)


def test_default_model_path_prefers_new_file(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    models = tmp_path / "Tolino-Uebersetzer" / "models"
    models.mkdir(parents=True)
    (models / settings.DEFAULT_HF_FILENAME).write_bytes(b"x")
    for name in settings.LEGACY_HF_FILENAMES:
        (models / name).write_bytes(b"x")
    assert settings.default_model_path().name == settings.DEFAULT_HF_FILENAME


def test_default_model_path_falls_back_to_legacy_file(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    models = tmp_path / "Tolino-Uebersetzer" / "models"
    models.mkdir(parents=True)
    (models / settings.LEGACY_HF_FILENAMES[0]).write_bytes(b"x")
    assert settings.default_model_path().name == settings.LEGACY_HF_FILENAMES[0]


def test_load_settings_resets_legacy_filename_when_file_missing(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    path = tmp_path / "settings.json"
    path.write_text('{"hf_filename": "%s"}' % settings.LEGACY_HF_FILENAMES[1], encoding="utf-8")
    assert settings.load_settings(path).hf_filename == settings.DEFAULT_HF_FILENAME


def test_load_settings_keeps_legacy_filename_when_file_present(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    models = tmp_path / "Tolino-Uebersetzer" / "models"
    models.mkdir(parents=True)
    (models / settings.LEGACY_HF_FILENAMES[0]).write_bytes(b"x")
    path = tmp_path / "settings.json"
    path.write_text('{"hf_filename": "%s"}' % settings.LEGACY_HF_FILENAMES[0], encoding="utf-8")
    assert settings.load_settings(path).hf_filename == settings.LEGACY_HF_FILENAMES[0]


def test_load_settings_normalizes_ocr_backend(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    path = tmp_path / "settings.json"
    path.write_text('{"ocr_backend": "kaputt"}', encoding="utf-8")
    assert settings.load_settings(path).ocr_backend == "local"


def test_effective_ocr_backend():
    s = settings.Settings(ocr_backend="mistral")
    assert s.effective_ocr_backend("api", True) == "mistral"
    assert s.effective_ocr_backend("api", False) == "local"
    assert s.effective_ocr_backend("offline", True) == "local"
    s2 = settings.Settings(ocr_backend="local")
    assert s2.effective_ocr_backend("api", True) == "local"


def test_model_presets_default_is_first():
    p = settings.MODEL_PRESETS[0]
    assert p["repo"] == settings.DEFAULT_HF_REPO
    assert p["filename"] == settings.DEFAULT_HF_FILENAME
    assert settings.model_preset_index(p["repo"], p["filename"]) == 0
    assert settings.model_preset_index("irgendwas/anders", "x.gguf") == -1
    ids = [p["id"] for p in settings.MODEL_PRESETS]
    assert "translategemma-12b" in ids and "translategemma-4b" in ids


def test_target_lang_default_and_validation(tmp_path):
    assert settings.Settings().target_lang == "de"
    path = tmp_path / "settings.json"
    path.write_text('{"target_lang": "en"}', encoding="utf-8")
    assert settings.load_settings(path).target_lang == "en"
    path.write_text('{"target_lang": "xx"}', encoding="utf-8")
    assert settings.load_settings(path).target_lang == "de"


def test_load_settings_resets_source_when_equal_to_target(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text('{"source_lang": "de", "target_lang": "de"}', encoding="utf-8")
    loaded = settings.load_settings(path)
    assert loaded.target_lang == "de"
    assert loaded.source_lang == "auto"  # gleiche Ausgangs-/Zielsprache -> auto
    path.write_text('{"source_lang": "de", "target_lang": "en"}', encoding="utf-8")
    loaded = settings.load_settings(path)
    assert loaded.source_lang == "de" and loaded.target_lang == "en"


def test_target_lang_tables_complete():
    assert settings.TARGET_LANG_IDS == {"de", "en", "fr", "es", "it"}
    assert set(settings.TARGET_LANG_FILENAME) == settings.TARGET_LANG_IDS
    assert set(settings.TARGET_LANG_ADJECTIVE) == settings.TARGET_LANG_IDS
    assert "de" in {sid for sid, _ in settings.SOURCE_LANGUAGES}


def test_auto_continue_queue_default_off_and_loaded(tmp_path):
    assert settings.Settings().auto_continue_queue is False
    path = tmp_path / "s.json"
    path.write_text('{"auto_continue_queue": true}', encoding="utf-8")
    assert settings.load_settings(path).auto_continue_queue is True


def test_keep_cache_default_and_posix_permissions(tmp_path):
    import os
    import stat

    s = settings.Settings(api_key="secret-key")
    assert s.keep_cache_after_success is True
    out = settings.save_settings(s, tmp_path / "settings.json")
    assert settings.load_settings(out).keep_cache_after_success is True
    if os.name != "nt":
        mode = stat.S_IMODE(out.stat().st_mode)
        assert mode == 0o600


def test_cover_enabled_default_and_roundtrip(tmp_path):
    assert settings.Settings().cover_enabled is True
    path = settings.save_settings(settings.Settings(cover_enabled=False), tmp_path / "settings.json")
    assert settings.load_settings(path).cover_enabled is False
