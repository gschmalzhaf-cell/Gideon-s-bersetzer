import zipfile

from gideons_uebersetzer import cli, settings as settings_mod


def test_cli_modell_info(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(settings_mod, "default_settings_path", lambda: tmp_path / "settings.json")
    monkeypatch.setattr(settings_mod, "app_data_dir", lambda: tmp_path)
    rc = cli.main(["modell", "info"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "Kein Modell installiert" in out


def test_cli_uebersetzen_with_fake_translator(monkeypatch, tmp_path, sample_pdf, capsys):
    monkeypatch.setattr(settings_mod, "default_settings_path", lambda: tmp_path / "settings.json")
    monkeypatch.setattr(settings_mod, "app_data_dir", lambda: tmp_path)
    monkeypatch.setattr(settings_mod, "default_output_dir", lambda: tmp_path / "out")

    from test_pipeline import ScriptedTranslator

    monkeypatch.setattr(cli, "_build_translator", lambda args, settings: (ScriptedTranslator(), "offline"))
    rc = cli.main(["uebersetzen", str(sample_pdf), "--no-resume", "--no-cover"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "Zusammenfassung" in out
    assert "Ausgabedatei" in out
    epub_files = list((tmp_path / "out").glob("*.epub"))
    assert len(epub_files) == 1
    assert epub_files[0].name.endswith("(deutsch).epub")
    with zipfile.ZipFile(epub_files[0]) as zf:
        assert "META-INF/container.xml" in zf.namelist()
        assert not any("cover" in name for name in zf.namelist())


def test_cli_uebersetzen_respects_cover_setting(monkeypatch, tmp_path, sample_pdf):
    monkeypatch.setattr(settings_mod, "default_settings_path", lambda: tmp_path / "settings.json")
    monkeypatch.setattr(settings_mod, "app_data_dir", lambda: tmp_path)
    monkeypatch.setattr(settings_mod, "default_output_dir", lambda: tmp_path / "out")
    settings_mod.save_settings(settings_mod.Settings(cover_enabled=False), tmp_path / "settings.json")

    from test_pipeline import ScriptedTranslator

    monkeypatch.setattr(cli, "_build_translator", lambda args, settings: (ScriptedTranslator(), "offline"))
    rc = cli.main(["uebersetzen", str(sample_pdf), "--no-resume"])
    assert rc == 0
    epub_file = next((tmp_path / "out").glob("*.epub"))
    with zipfile.ZipFile(epub_file) as zf:
        assert not any("cover" in name for name in zf.namelist())


def test_cli_scanned_pdf_message(monkeypatch, tmp_path, scanned_pdf, capsys):
    monkeypatch.setattr(settings_mod, "default_settings_path", lambda: tmp_path / "settings.json")
    monkeypatch.setattr(settings_mod, "app_data_dir", lambda: tmp_path)
    rc = cli.main(["uebersetzen", str(scanned_pdf), "--no-resume", "--no-ocr"])
    assert rc == 1
    out = capsys.readouterr().out
    assert "keine Textebene" in out
    assert "OCR ist ausgeschaltet" in out


def test_cli_queue_processes_multiple_documents(monkeypatch, tmp_path, sample_pdf, capsys):
    monkeypatch.setattr(settings_mod, "default_settings_path", lambda: tmp_path / "settings.json")
    monkeypatch.setattr(settings_mod, "app_data_dir", lambda: tmp_path)
    monkeypatch.setattr(settings_mod, "default_output_dir", lambda: tmp_path / "out")

    from test_pipeline import ScriptedTranslator

    built = []
    def fake_build(args, settings):
        built.append(1)
        return (ScriptedTranslator(), "offline")
    monkeypatch.setattr(cli, "_build_translator", fake_build)

    second = tmp_path / "second.pdf"
    second.write_bytes(sample_pdf.read_bytes())
    rc = cli.main(["uebersetzen", str(sample_pdf), str(second), "--no-resume", "--no-cover"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "Dokument 1/2" in out and "Dokument 2/2" in out
    assert "Warteschlange fertig: 2/2 erfolgreich" in out
    assert len(built) == 1  # Translator wird nur einmal geladen
    assert len(list((tmp_path / "out").glob("*.epub"))) == 1  # gleiche Quelle -> gleiche Ausgabedatei


def test_cli_queue_continues_after_failure(monkeypatch, tmp_path, sample_pdf, capsys):
    monkeypatch.setattr(settings_mod, "default_settings_path", lambda: tmp_path / "settings.json")
    monkeypatch.setattr(settings_mod, "app_data_dir", lambda: tmp_path)
    monkeypatch.setattr(settings_mod, "default_output_dir", lambda: tmp_path / "out")

    from test_pipeline import ScriptedTranslator

    monkeypatch.setattr(cli, "_build_translator", lambda args, settings: (ScriptedTranslator(), "offline"))
    broken = tmp_path / "broken.txt"
    broken.write_text("nope", encoding="utf-8")
    rc = cli.main(["uebersetzen", str(broken), str(sample_pdf), "--no-resume", "--no-cover"])
    assert rc == 1
    out = capsys.readouterr().out
    assert "Fehler" in out
    assert "Warteschlange fertig: 1/2 erfolgreich" in out


def test_cli_uebersetzen_without_args_uses_stored_queue(monkeypatch, tmp_path, sample_pdf, capsys):
    from gideons_uebersetzer import queue_store

    monkeypatch.setattr(settings_mod, "default_settings_path", lambda: tmp_path / "settings.json")
    monkeypatch.setattr(settings_mod, "app_data_dir", lambda: tmp_path)
    monkeypatch.setattr(settings_mod, "default_output_dir", lambda: tmp_path / "out")
    monkeypatch.setattr(queue_store, "app_data_dir", lambda: tmp_path)

    from test_pipeline import ScriptedTranslator

    monkeypatch.setattr(cli, "_build_translator", lambda args, settings: (ScriptedTranslator(), "offline"))

    # leere gespeicherte Queue -> Exit 2 mit Hinweis
    rc = cli.main(["uebersetzen"])
    assert rc == 2
    assert "queue.json" in capsys.readouterr().out

    # Queue mit einem Dokument -> wird abgearbeitet und als done markiert
    queue_store.save_queue([queue_store.QueueEntry(str(sample_pdf), "pending")])
    rc = cli.main(["uebersetzen", "--no-resume", "--no-cover"])
    assert rc == 0
    entries = queue_store.load_queue()
    assert entries[0].status == "done"
    epub_files = list((tmp_path / "out").glob("*.epub"))
    assert len(epub_files) == 1

    # alles done -> keine offenen Einträge mehr -> Exit 2
    rc = cli.main(["uebersetzen"])
    assert rc == 2


def test_cli_recherche_with_fake_translator(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(settings_mod, "default_settings_path", lambda: tmp_path / "settings.json")
    monkeypatch.setattr(settings_mod, "app_data_dir", lambda: tmp_path)

    class ResearchTranslator:
        def translate_stream(self, messages, temperature, on_token=None, cancel_event=None):
            return ("Empfehlung: Workflow (Lehnwort)\nAlternativen: Arbeitsablauf\n"
                    "Begründung: eingebürgert.\nKategorie: Lehnwort", 0)

        def close(self):
            pass

    monkeypatch.setattr(cli, "_build_translator", lambda args, settings: (ResearchTranslator(), "offline"))
    rc = cli.main(["recherche", "Workflow", "--target-lang", "de"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "Empfehlung:  Workflow (Lehnwort)" in out
    assert "Lehnwort" in out


def test_cli_rebuild_uses_cache(monkeypatch, tmp_path, sample_pdf, capsys):
    monkeypatch.setattr(settings_mod, "default_settings_path", lambda: tmp_path / "settings.json")
    monkeypatch.setattr(settings_mod, "app_data_dir", lambda: tmp_path)
    monkeypatch.setattr(settings_mod, "default_output_dir", lambda: tmp_path / "out")

    from test_pipeline import ScriptedTranslator

    monkeypatch.setattr(cli, "_build_translator", lambda args, settings: (ScriptedTranslator(), "offline"))
    rc = cli.main(["uebersetzen", str(sample_pdf), "--no-resume", "--no-cover"])
    assert rc == 0
    # Zwischenspeicher bleibt standardmäßig erhalten -> rebuild klappt sofort
    rc = cli.main(["rebuild", str(sample_pdf)])
    assert rc == 0
    assert "EPUB neu erzeugt" in capsys.readouterr().out

    # Unübersetzte Datei ohne Cache -> Exit 2
    other = tmp_path / "other.pdf"
    other.write_bytes(sample_pdf.read_bytes())
    rc = cli.main(["rebuild", str(other)])
    assert rc == 2
    assert "Kein Zwischenspeicher" in capsys.readouterr().out

    # Nicht existierende Datei -> sauber Exit 1 ohne Traceback
    rc = cli.main(["rebuild", str(tmp_path / "fehlt.pdf")])
    assert rc == 1
    assert "Fehler" in capsys.readouterr().out


def test_cli_verbindung_testen(monkeypatch, tmp_path, capsys):
    from gideons_uebersetzer import translator_api

    monkeypatch.setattr(settings_mod, "default_settings_path", lambda: tmp_path / "settings.json")
    monkeypatch.setattr(settings_mod, "app_data_dir", lambda: tmp_path)

    seen_keys = []

    class R:
        ok = True
        message = "Verbindung OK – Modell antwortet."
        details = "3 Modelle verfügbar"

    def fake_check(key, model, endpoint):
        seen_keys.append(key)
        return R()

    monkeypatch.setattr(translator_api, "check_connection", fake_check)
    monkeypatch.setenv("MISTRAL_API_KEY", "env-secret-key")
    rc = cli.main(["verbindung", "testen"])
    out = capsys.readouterr().out
    assert rc == 0
    assert seen_keys == ["env-secret-key"]
    assert "OK:" in out and "Verbindung OK" in out and "3 Modelle" in out

    class RBad:
        ok = False
        message = "Der API-Schlüssel wurde abgelehnt (HTTP 401)."
        details = ""

    monkeypatch.setattr(translator_api, "check_connection", lambda *a, **k: RBad())
    rc = cli.main(["verbindung", "testen", "--api-key", "falsch"])
    out = capsys.readouterr().out
    assert rc == 1
    assert "FEHLER:" in out and "401" in out


def test_cli_keyboard_interrupt_exits_130(monkeypatch, tmp_path, sample_pdf, capsys):
    monkeypatch.setattr(settings_mod, "default_settings_path", lambda: tmp_path / "settings.json")
    monkeypatch.setattr(settings_mod, "app_data_dir", lambda: tmp_path)
    monkeypatch.setattr(settings_mod, "default_output_dir", lambda: tmp_path / "out")

    class InterruptTranslator:
        def translate_stream(self, *a, **k):
            raise KeyboardInterrupt()

    monkeypatch.setattr(cli, "_build_translator", lambda args, settings: (InterruptTranslator(), "offline"))
    rc = cli.main(["uebersetzen", str(sample_pdf), "--no-resume", "--no-cover"])
    assert rc == 130
    assert "abgebrochen" in capsys.readouterr().out
