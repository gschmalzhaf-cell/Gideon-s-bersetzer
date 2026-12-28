"""Kommandozeile (M1: Offline; M2: zusätzlich Mistral-API-Notnagel).

Beispiele:
    python -m gideons_uebersetzer modell laden
    python -m gideons_uebersetzer modell info
    python -m gideons_uebersetzer modell loeschen
    python -m gideons_uebersetzer uebersetzen buch.pdf
    python -m gideons_uebersetzer uebersetzen buch.pdf --tool api --api-key ...
"""

from __future__ import annotations

import argparse
import os
import sys
import threading
from pathlib import Path

from . import model_manager, pdf_reader, settings as settings_mod
from .cache import TranslationCache
from .pipeline import CancelledError, PipelineListener, ProgressInfo, TranslationPipeline
from .translator_base import load_glossary


def _resolve_api_key(cli_key: str | None, settings) -> str:
    """API-Schlüssel in Priorität: CLI-Flag > settings.json > MISTRAL_API_KEY-Umgebungsvariable."""
    return (cli_key or settings.api_key or os.environ.get("MISTRAL_API_KEY", "")).strip()


def _fmt_duration(seconds: float) -> str:
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h} h {m} min"
    if m:
        return f"{m} min {s} s"
    return f"{s} s"


class CliListener(PipelineListener):
    def __init__(self):
        self._preview = ""

    def on_start(self, total_chunks: int, resumed: bool) -> None:
        print(f"Abschnitte gesamt: {total_chunks}" + (" (Fortsetzung aus Zwischenspeicher)" if resumed else ""))

    def on_chunk_start(self, chunk, done: int, total: int) -> None:
        self._preview = ""
        print(f"[{done + 1}/{total}] Abschnitt ab Seite {chunk.page} ({chunk.word_count} Wörter) …", flush=True)

    def on_token(self, text: str) -> None:
        self._preview += text
        if len(self._preview) > 200:
            self._preview = self._preview[-200:]

    def on_chunk_done(self, chunk, translation, done: int, total: int, problem) -> None:
        if problem:
            print(f"  → fehlgeschlagen ({problem}) – Notiz im EPUB.")
        else:
            probe = (translation or "").replace("\n", " ")[:100]
            print(f"  → ok: {probe}…")

    def on_progress(self, info: ProgressInfo) -> None:
        print(
            f"  Fortschritt {info.done}/{info.total} – Seite {info.page} – "
            f"verstrichen {_fmt_duration(info.elapsed_seconds)}, geschätzt noch {_fmt_duration(info.eta_seconds)}",
            flush=True,
        )

    def on_log(self, message: str) -> None:
        print(f"  Hinweis: {message}")

    def on_finished(self, result) -> None:
        print("Fertig.")


def _cmd_modell(args) -> int:
    settings = settings_mod.load_settings()
    model_path = settings.resolved_model_path()
    if args.modell_cmd == "info":
        if model_manager.is_model_present(model_path):
            print(f"Modell vorhanden: {model_path} ({model_manager.format_bytes(model_manager.model_disk_usage(model_path))})")
        else:
            print(f"Kein Modell installiert unter: {model_path}")
            try:
                info = model_manager.model_file_info(settings.hf_repo, settings.hf_filename)
                print(f"Verfügbar zum Download: {settings.hf_repo}/{settings.hf_filename} "
                      f"({model_manager.format_bytes(info['size'])})")
            except model_manager.ModelError as exc:
                print(f"Konnte Modell-Informationen nicht abrufen: {exc}")
        free = model_manager.free_space_bytes(model_path.parent if model_path.parent.exists() else Path.home())
        print(f"Freier Speicherplatz: {model_manager.format_bytes(free)}")
        return 0
    if args.modell_cmd == "loeschen":
        freed = model_manager.delete_model(model_path)
        print(f"Modell gelöscht. Freigegeben: {model_manager.format_bytes(freed)}")
        return 0
    if args.modell_cmd == "laden":
        cancel = threading.Event()
        try:
            dest = model_manager.download_model(
                settings.hf_repo,
                settings.hf_filename,
                model_path.parent,
                progress_cb=lambda done, total, speed: print(
                    f"\r  {model_manager.format_bytes(done)} / {model_manager.format_bytes(total)} "
                    f"({model_manager.format_bytes(speed)}/s)",
                    end="",
                    flush=True,
                ),
                cancel_event=cancel,
            )
        except KeyboardInterrupt:
            print("\nDownload abgebrochen. Die bereits geladenen Daten bleiben erhalten und werden beim nächsten Start fortgesetzt.")
            return 130
        except model_manager.ModelError as exc:
            print(f"Fehler: {exc}")
            return 1
        print(f"\nModell vollständig geladen: {dest}")
        return 0
    return 2


def _build_translator(args, settings):
    tool = args.tool or settings.tool
    if tool == "api":
        if not settings.online_enabled and not args.online:
            print("Der Online-Betrieb ist ausgeschaltet. Der Buchtext würde an Mistral übertragen. "
                  "Bitte in den Einstellungen bewusst einschalten oder hier mit --online bestätigen.")
            return None
        from .translator_api import ApiError, ApiTranslator

        key = _resolve_api_key(args.api_key, settings)
        try:
            return ApiTranslator(key, args.api_model or settings.api_model, settings.api_endpoint, settings.temperature), "api"
        except ApiError as exc:
            print(f"Fehler: {exc}")
            return None
    from .translator_local import LocalTranslator

    model_path = Path(args.model) if args.model else settings.resolved_model_path()
    try:
        translator = LocalTranslator(model_path)
    except FileNotFoundError as exc:
        print(f"Fehler: {exc}")
        print("Tipp: Modell zuerst laden mit: python -m gideons_uebersetzer modell laden")
        return None
    if translator.gpu_warning:
        print(f"Warnung: {translator.gpu_warning}")
    return translator, "offline"


def _cmd_uebersetzen(args) -> int:
    """Warteschlange: alle übergebenen Dokumente (PDF/EPUB/DOCX) nacheinander abarbeiten."""
    from . import document_reader

    settings = settings_mod.load_settings()
    if args.output_dir:
        settings.output_dir = args.output_dir
    if args.glossar:
        settings.glossary_path = args.glossar
    if args.chunk_size:
        settings.chunk_size = args.chunk_size
    if args.temperature is not None:
        settings.temperature = args.temperature
    if args.source_lang:
        settings.source_lang = args.source_lang
    if args.target_lang:
        settings.target_lang = args.target_lang
    if args.style:
        settings.style_profile = args.style
    if args.bilingual:
        settings.bilingual = True
    if args.summaries:
        settings.summaries = True
    if args.tts:
        settings.tts = True
    if args.tts_voice:
        settings.tts_voice = args.tts_voice
    if args.no_auto_glossary:
        settings.auto_glossary = False

    ocr = not args.no_ocr and settings.ocr_enabled
    if not ocr:
        print("Hinweis: OCR ist ausgeschaltet – reine Scan-PDFs werden abgelehnt.")

    tool = args.tool or settings.tool
    online = settings.online_enabled or args.online
    ocr_backend = args.ocr_backend or settings.ocr_backend
    if ocr_backend == "mistral" and not (tool == "api" and online):
        print("Hinweis: Mistral OCR ist nur im Online-Betrieb (Mistral-API, bewusst eingeschaltet) verfügbar – "
              "lokales OCR wird verwendet.")
        ocr_backend = "local"

    # Translator wird erst nach dem ersten erfolgreich gelesenen Dokument geladen und
    # dann für die ganze Warteschlange wiederverwendet (sonst würde das 4-7-GB-Modell
    # pro Dokument neu geladen). Dokument-Fehler haben Vorrang vor Modell-Fehlern.
    translator = None
    tool = args.tool or settings.tool

    def _extract_progress(page_nr: int, page_total: int, modus: str) -> None:
        if modus == "OCR":
            print(f"  Seite {page_nr}/{page_total}: OCR (gescannte Seite) …", flush=True)

    from . import queue_store

    stored_entries = None
    if args.pdf:
        documents = [Path(p) for p in args.pdf]  # ad-hoc: queue.json wird nicht verändert
    else:
        stored_entries = queue_store.load_queue()
        documents = queue_store.paths_of(stored_entries, only_pending=True)
        if not documents:
            print("Keine Dokumente übergeben und keine offenen Einträge in der gespeicherten Warteschlange (queue.json).")
            return 2
        print(f"Gespeicherte Warteschlange: {len(documents)} offene(s) Dokument(e) aus queue.json.")
    failures = 0
    cancelled = False
    try:
        for i, doc_path in enumerate(documents, start=1):
            print(f"\n=== Dokument {i}/{len(documents)}: {doc_path.name} ===", flush=True)
            try:
                book = document_reader.read_book(
                    doc_path,
                    ocr=ocr,
                    progress_cb=_extract_progress,
                    ocr_backend=ocr_backend,
                    api_key=_resolve_api_key(args.api_key, settings),
                )
            except pdf_reader.PdfError as exc:
                print(f"Fehler: {exc}")
                failures += 1
                if stored_entries is not None:
                    queue_store.mark_status(stored_entries, doc_path, queue_store.STATUS_FAILED)
                continue
            if doc_path.suffix.lower() == ".pdf":
                print(f"PDF geladen: {book.title} – {book.page_count} Seiten, {book.word_count} Wörter, "
                      f"{len(book.chapters)} Kapitel erkannt.")
            else:
                print(f"Dokument geladen: {book.title} – {book.word_count} Wörter, "
                      f"{len(book.chapters)} Kapitel erkannt.")

            if translator is None:
                built = _build_translator(args, settings)
                if built is None:
                    return 1
                translator, tool = built

            cache = TranslationCache.load(doc_path)
            if cache is not None and args.no_resume:
                cache = None
            elif cache is not None and not args.retry_failed:
                if sys.stdin is not None and hasattr(sys.stdin, "isatty") and sys.stdin.isatty():
                    try:
                        answer = input(f"Es existiert ein Zwischenspeicher für {doc_path.name}. Übersetzung fortsetzen? [J/n] ")
                    except EOFError:
                        answer = ""
                    if answer.strip().lower() not in ("", "j", "ja", "y", "yes"):
                        cache = None
                else:
                    print(f"Zwischenspeicher für {doc_path.name} gefunden – wird im nicht-interaktiven Modus automatisch fortgesetzt.")
            if cache is None:
                cache = TranslationCache(doc_path, TranslationCache.cache_file_for(doc_path), tool=tool, target_lang=settings.target_lang)

            pipeline = TranslationPipeline(
                book=book,
                translator=translator,
                settings=settings,
                cache=cache,
                listener=CliListener(),
                cancel_event=threading.Event(),
                glossary=load_glossary(settings.glossary_path),
                retry_failed=args.retry_failed,
                cover_enabled=not args.no_cover and bool(getattr(settings, "cover_enabled", True)),
            )
            try:
                result = pipeline.run()
            except (CancelledError, KeyboardInterrupt):
                print("\nÜbersetzung abgebrochen. Zwischenspeicher wurde gesichert – Fortsetzen später möglich.")
                cancelled = True
                break
            print(f"=== Zusammenfassung {doc_path.name} ===")
            print(f"Wörter: {result.words}")
            print(f"Abschnitte: {result.chunks_done} übersetzt, {result.chunks_failed} fehlgeschlagen (von {result.chunks_total})")
            print(f"Dauer: {_fmt_duration(result.duration_seconds)}")
            if tool == "api":
                print(f"An Mistral gesendete Zeichen: {result.chars_sent}")
            print(f"Ausgabedatei: {result.output_path}")
            if args.export_vocab:
                from . import vocab_export

                out_csv = vocab_export.write_vocab_csv(result.vocab_rows, args.export_vocab)
                print(f"Vokabeln exportiert: {out_csv} ({len(result.vocab_rows)} Einträge)")
            if result.audio_dir:
                print(f"Hörbuch: {result.audio_dir}")
            from . import epub_check

            chk = epub_check.check_epub(result.output_path)
            print(chk.summary_line())
            for e in chk.errors[:5]:
                print(f"  FEHLER: {e}")
            if stored_entries is not None:
                queue_store.mark_status(stored_entries, doc_path, queue_store.STATUS_DONE)
    except KeyboardInterrupt:
        print("\nÜbersetzung abgebrochen. Zwischenspeicher wurde gesichert – Fortsetzen später möglich.")
        cancelled = True
    finally:
        if stored_entries is not None:
            queue_store.save_queue(stored_entries)
        if translator is not None and hasattr(translator, "close"):
            translator.close()

    if cancelled:
        return 130
    print(f"\n=== Warteschlange fertig: {len(documents) - failures}/{len(documents)} erfolgreich ===")
    return 0 if failures == 0 else 1


def _cmd_update(args) -> int:
    from . import __version__, updater

    try:
        rel = updater.latest_release()
    except updater.UpdateError as exc:
        print(f"Fehler: {exc}")
        return 1
    print(f"Installierte Version: {__version__} – neueste GitHub-Release: v{rel['version']} ({rel['asset_name']})")
    if not updater.is_newer(rel["version"], __version__):
        print("Kein Update verfügbar – die installierte Version ist aktuell.")
        return 0
    if args.check:
        print("Update verfügbar (nur Prüfung mit --check).")
        return 0
    dest_dir = updater.default_download_dir()
    print(f"Lade {rel['asset_name']} nach {dest_dir} …")
    try:
        path = updater.download_installer(
            rel["asset_url"],
            dest_dir,
            asset_name=rel["asset_name"],
            progress_cb=lambda d, t, s: print(f"\r  {d}/{t} Bytes", end="", flush=True),
            expected_sha256=rel.get("asset_digest", ""),
        )
    except updater.UpdateError as exc:
        print(f"\nFehler: {exc}")
        return 1
    except updater.UpdateCancelled:
        print("\nDownload abgebrochen (Fortsetzen beim nächsten Aufruf möglich).")
        return 130
    print(f"\nInstaller gespeichert: {path}")
    updater.run_installer(path)
    print("Installer gestartet – die App wird dabei auf v" + rel["version"] + " aktualisiert.")
    return 0


def _cmd_report(args) -> int:
    from . import report

    settings = settings_mod.load_settings()
    out = Path(args.report_out) if args.report_out else None
    path = report.write_report(settings, out)
    print(f"Report gespeichert: {path}\n")
    print(report.build_report(settings))
    return 0


def _cmd_recherche(args) -> int:
    """KI-Recherche zu einem Begriff (lokal oder Mistral-API, je nach Einstellung/Flags)."""
    from . import intelligence

    settings = settings_mod.load_settings()
    if args.source_lang:
        settings.source_lang = args.source_lang
    if args.target_lang:
        settings.target_lang = args.target_lang
    if args.model:
        settings.model_path = args.model

    ns = argparse.Namespace(tool=args.tool, online=args.online, api_key=args.api_key,
                            api_model=args.api_model, model=args.model)
    built = _build_translator(ns, settings)
    if built is None:
        return 1
    translator, _tool = built
    try:
        src_lang = intelligence.resolve_source_language(
            settings.source_lang, (args.context or "") + " " + args.begriff, target_lang=settings.target_lang
        )
        messages = intelligence.build_research_messages(
            args.begriff, source_lang=src_lang, target_lang=settings.target_lang, context=args.context
        )
        result = translator.translate_stream(messages, temperature=0.2, cancel_event=threading.Event())
        raw = result[0] if isinstance(result, tuple) else result
        from .translator_base import sanitize_translation

        parsed = intelligence.parse_research_answer(sanitize_translation(raw))
        print(f"Begriff: {args.begriff} ({src_lang} → {settings.target_lang})")
        print(f"Kategorie:   {parsed['category'] or '–'}")
        print(f"Empfehlung:  {parsed['recommendation'] or '–'}")
        if parsed["alternatives"]:
            print(f"Alternativen: {parsed['alternatives']}")
        if parsed["reason"]:
            print(f"Begründung:  {parsed['reason']}")
        return 0
    finally:
        if hasattr(translator, "close"):
            translator.close()


def _cmd_rebuild(args) -> int:
    """EPUB aus dem vorhandenen Zwischenspeicher neu bauen (ohne neu zu übersetzen)."""
    from . import document_reader, epub_check
    from .pipeline import rebuild_epub_from_cache

    settings = settings_mod.load_settings()
    doc_path = Path(args.dokument)
    if not doc_path.is_file():
        print(f"Fehler: Datei nicht gefunden: {doc_path}")
        return 1
    cache = TranslationCache.load(doc_path)
    if cache is None:
        print(f"Kein Zwischenspeicher für {doc_path.name} gefunden – nichts zum Neu-Bauen.")
        return 2
    try:
        book = document_reader.read_book(
            doc_path,
            ocr=settings.ocr_enabled,
            ocr_backend=settings.effective_ocr_backend(settings.tool, settings.online_enabled),
            api_key=_resolve_api_key(None, settings),
        )
    except pdf_reader.PdfError as exc:
        print(f"Fehler: {exc}")
        return 1
    out = rebuild_epub_from_cache(
        book, settings, cache, cover_enabled=False if args.no_cover else None
    )
    chk = epub_check.check_epub(out)
    print(f"EPUB neu erzeugt: {out}")
    print(chk.summary_line())
    return 0 if chk.ok else 1


def _cmd_verbindung(args) -> int:
    """Prüft die Mistral-API-Verbindung (GET /v1/models + Mini-Testaufruf mit dem Modell)."""
    from .translator_api import check_connection

    settings = settings_mod.load_settings()
    key = _resolve_api_key(args.api_key, settings)
    model = args.api_model or settings.api_model
    endpoint = args.endpoint or settings.api_endpoint
    print(f"Teste Verbindung: {endpoint} (Modell: {model}) …")
    result = check_connection(key, model, endpoint)
    print(("OK: " if result.ok else "FEHLER: ") + result.message)
    if result.details:
        print(result.details)
    return 0 if result.ok else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="gideons-uebersetzer",
        description="Übersetzt Dokumente (PDF/EPUB/DOCX) in die Zielsprache (Standard: Deutsch) und erzeugt eine EPUB-Datei für den Tolino.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_model = sub.add_parser("modell", help="Offline-Modell verwalten (laden, info, loeschen)")
    p_model.add_argument("modell_cmd", choices=["laden", "info", "loeschen"])
    p_model.set_defaults(func=_cmd_modell)

    p_tr = sub.add_parser("uebersetzen", help="PDF übersetzen und EPUB erzeugen")
    p_tr.add_argument("pdf", nargs="*", metavar="dokument", help="ein oder mehrere Dokumente (PDF/EPUB/DOCX) – ohne Angabe wird die gespeicherte Warteschlange (queue.json) abgearbeitet")
    p_tr.add_argument("--tool", choices=["offline", "api"], default=None, help="Werkzeug (Standard: aus Einstellungen)")
    p_tr.add_argument("--online", action="store_true", help="Bestätigt den bewussten Online-Betrieb (Mistral-API)")
    p_tr.add_argument("--api-key", default=None, help="Mistral-API-Schlüssel (sonst aus settings.json)")
    p_tr.add_argument("--api-model", default=None, help="API-Modellname (Standard: mistral-small-latest)")
    p_tr.add_argument("--model", default=None, help="Pfad zum lokalen GGUF-Modell")
    p_tr.add_argument("--out", dest="output_dir", default=None, help="Zielordner für die EPUB-Datei")
    p_tr.add_argument("--glossar", default=None, help="Pfad zur Glossar-Textdatei (Begriff = Übersetzung)")
    p_tr.add_argument("--chunk-size", type=int, default=None, help="Wörter pro Abschnitt (Standard: 1500)")
    p_tr.add_argument("--temperature", type=float, default=None, help="Temperatur (Standard: 0,3)")
    p_tr.add_argument("--no-resume", action="store_true", help="Keinen vorhandenen Zwischenspeicher verwenden")
    p_tr.add_argument("--no-cover", action="store_true", help="Keine Deckbilder übernehmen oder generieren")
    p_tr.add_argument("--no-ocr", action="store_true", help="OCR ausschalten – reine Scan-PDFs werden abgelehnt")
    p_tr.add_argument("--ocr-backend", choices=["local", "mistral"], default=None,
                      help="OCR-Backend für Scans (Standard: aus Einstellungen). 'mistral' nur im Online-Betrieb – "
                           "Seitenbilder werden dann an Mistral gesendet")
    p_tr.add_argument("--source-lang", choices=["auto", "en", "fr", "es", "it", "de"], default=None,
                      help="Ausgangssprache (Standard: aus Einstellungen, meist 'auto')")
    p_tr.add_argument("--target-lang", choices=["de", "en", "fr", "es", "it"], default=None,
                      help="Zielsprache (Standard: aus Einstellungen, meist 'de'); EPUB-Metadaten und Dateisuffix richten sich danach")
    p_tr.add_argument("--style", choices=["literary", "nonfiction", "technical"], default=None,
                      help="Stil-Profil: literary (Roman), nonfiction (Sachbuch), technical (Fachbuch)")
    p_tr.add_argument("--bilingual", action="store_true",
                      help="Zweisprachiges EPUB erzeugen (Original & Deutsch untereinander)")
    p_tr.add_argument("--summaries", action="store_true",
                      help="Kapitel-Zusammenfassungen als Extra-Kapitel ans EPUB anhängen")
    p_tr.add_argument("--tts", action="store_true",
                      help="Hörbuch erzeugen (WAV pro Kapitel via lokaler Piper-TTS; Stimme wird einmalig geladen)")
    p_tr.add_argument("--tts-voice", default=None, help="Piper-Stimme, z. B. de_DE-thorsten-medium (Standard: je Zielsprache)")
    p_tr.add_argument("--export-vocab", default=None, metavar="CSV",
                      help="Glossar-Vokabeln des Buches als Anki-CSV exportieren")
    p_tr.add_argument("--no-auto-glossary", action="store_true",
                      help="Automatisches Buch-Glossar für Eigennamen deaktivieren")
    p_tr.add_argument("--retry-failed", action="store_true",
                      help="Gezielt nur zuvor fehlgeschlagene Abschnitte aus dem Zwischenspeicher nachübersetzen")
    p_tr.set_defaults(func=_cmd_uebersetzen)

    p_rep = sub.add_parser("report", help="Diagnose-Report (Markdown + JSON-Anhang) erstellen")
    p_rep.add_argument("--out", dest="report_out", default=None,
                       help="Zieldatei (Standard: Zielordner mit Zeitstempel); der Report wird auch ausgegeben")
    p_rep.set_defaults(func=_cmd_report)

    p_up = sub.add_parser("update", help="Nach neuerer Version auf GitHub suchen und Installer laden/installieren "
                                         "(kontaktiert api.github.com bzw. github.com – nur auf ausdrücklichen Aufruf)")
    p_up.add_argument("--check", action="store_true", help="Nur prüfen und melden, nichts herunterladen")
    p_up.set_defaults(func=_cmd_update)

    p_rec = sub.add_parser("recherche", help="KI-Recherche: wie wird ein Begriff in der Zielsprache gehandhabt "
                                            "(Eigenname, Lehnwort, Slang, Fachbegriff …)?")
    p_rec.add_argument("begriff", help="der zu recherchierende Begriff")
    p_rec.add_argument("--context", default="", help="Originalsatz/Kontext aus dem Buch (optional)")
    p_rec.add_argument("--source-lang", choices=["auto", "en", "fr", "es", "it", "de"], default=None)
    p_rec.add_argument("--target-lang", choices=["de", "en", "fr", "es", "it"], default=None)
    p_rec.add_argument("--tool", choices=["offline", "api"], default=None)
    p_rec.add_argument("--online", action="store_true")
    p_rec.add_argument("--api-key", default=None)
    p_rec.add_argument("--api-model", default=None)
    p_rec.add_argument("--model", default=None)
    p_rec.set_defaults(func=_cmd_recherche)

    p_rb = sub.add_parser("rebuild", help="EPUB aus vorhandenem Zwischenspeicher neu erzeugen "
                                          "(z. B. nach manuellem Post-Editing der cache.json)")
    p_rb.add_argument("dokument", help="Pfad zum Quelldokument (PDF/EPUB/DOCX)")
    p_rb.add_argument("--no-cover", action="store_true", help="Keine Deckbilder übernehmen oder generieren")
    p_rb.set_defaults(func=_cmd_rebuild)

    p_conn = sub.add_parser("verbindung", help="Mistral-API-Verbindung testen (Schlüssel, Erreichbarkeit, Modell) – "
                                               "es wird kein Buchtext übertragen, nur eine Mini-Testanfrage")
    p_conn.add_argument("api_cmd", choices=["testen"], help="testen = Erreichbarkeit + API-Schlüssel + Modell prüfen")
    p_conn.add_argument("--api-key", default=None, help="Mistral-API-Schlüssel (Standard: aus settings.json)")
    p_conn.add_argument("--api-model", default=None, help="API-Modellname (Standard: aus Einstellungen)")
    p_conn.add_argument("--endpoint", default=None, help="API-Endpoint (Standard: aus Einstellungen)")
    p_conn.set_defaults(func=_cmd_verbindung)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
