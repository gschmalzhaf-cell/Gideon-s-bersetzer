# Änderungsprotokoll – Gideon's Übersetzer

Die Release Notes jedes veröffentlichten Releases (Tag `v*`) werden aus dem
passenden Abschnitt dieser Datei erzeugt (siehe `.github/workflows/build-windows.yml`
und `packaging/extract_release_notes.py`).

<!--
TEMPLATE für einen neuen Abschnitt (einfach einkommentieren und ausfüllen):

## vX.Y.Z – JJJJ-MM-TT

### Neu
- …

### Geändert
- …

### Behoben
- …

### Entfernt
- …

Konventionen: neueste Version oben; Datum ISO (JJJJ-MM-TT); Sprache Deutsch;
ur Abschnitte aufführen, die es wirklich gibt; Features kurz und aus
Anwendersicht beschreiben (was ändert sich beim Installieren/Nutzen?).
-->

## v1.9.1 – 2026-12-28

### Neu
- **Persistente Cover-Einstellung (`settings.py`, `main_window.py`, `pipeline.py`, `cli.py`):** In den Einstellungen kann nun festgelegt werden, ob vorhandene Deckbilder übernommen und fehlende Cover offline generiert werden. Die Option gilt für GUI-Übersetzungen, CLI-Exporte und den EPUB-Neuaufbau; `--no-cover` steht auch bei `rebuild` zur Verfügung.

## v1.9.0 – 2026-12-28

### Neu
- **Automatische Deckbilder für EPUB-Exporte (`cover.py`, `pipeline.py`):** Vorhandene Cover aus EPUB, PDF und DOCX werden übernommen und bleiben unverändert. Fehlt ein Cover, erzeugt die App offline ein passendes PNG aus Titel und Autor. Die Funktion gilt für GUI, CLI und den Neuaufbau aus dem Zwischenspeicher; `--no-cover` schaltet weiterhin alle Deckbilder ab.

### Geändert
- **EPUB-Cover-Kompatibilität (`cover.py`):** EPUB-2- und EPUB-3-Cover werden erkannt, JPEG- und SVG-Bilder werden für den Tolino-Export als PNG normalisiert. Verschachtelte und URL-kodierte Cover-Pfade werden unterstützt.
- **Build und Release (`packaging/`, `.github/workflows/`):** Das neue Cover-Modul ist in Windows-, macOS- und Linux-Builds enthalten. GitHub Actions wurden auf die aktuellen Majors aktualisiert: `checkout` v7, `setup-python` v7, `upload-artifact` v7 und `download-artifact` v8.
- **Windows-Release-Build:** `llama.cpp` wird mit `GGML_NATIVE=OFF` und AVX2 aus dem Source gebaut, damit der Installer nicht von den Instruktionen des CI-Runners abhängt.

## v1.8.0 – 2026-12-24

### Neu
- **„Cozy Literary Atelier“-Design & neue Visual-Assets (`theme.py`, `main_window.py`, `wizard.py`, `packaging/`):** Neues Buch-Wappen-Emblem (`app_icon_256.png`/`app_icon_64.png`, Multi-Size-`.ico` sowie neu gestaltetes Windows-Installer-Banner), illustrierte Drag-&-Drop-Zone bei leerer Warteschlange (`empty_queue.png`), Hero-Banner im Erststart-Assistenten (`wizard_hero.png`), Brand-Header mit Versions- und Sprachpaar-/Stil-Chip, Serifen-Leseschrift für die Live-Textprobe, Monospace-Protokoll sowie 2×2-Kennzahlen-Karten im Abschluss-Dialog. Alle 6 Farbpaletten wurden um semantische Statusfarben, veredelte Scrollbars und kontrastreichere Karten erweitert.
- **Warteschlange per Drag & Drop sortieren & sicher schließen (`main_window.py`):** Dokumente in der Liste lassen sich direkt per Ziehen umsortieren; beim Schließen des Fensters während einer laufenden Übersetzung fragt die App nach Bestätigung, bricht sauber ab und sichert den Zwischenspeicher.
- **Hörbuch-Stimme & Lesetempo in den Einstellungen + Piper-TTS 1.9+ (`main_window.py`, `tts.py`):** Stimme (`tts_voice`) und Tempo (`tts_speed`) sind direkt im Reiter „Qualität & OCR“ konfigurierbar. `tts.py` unterstützt `piper_tts` (Piper >= 1.9.0 inkl. Satzpausen) mit Fallback auf älteres `piper`, respektiert Abbruch (`cancel_event`) und übernimmt übersetzte Kapitelüberschriften.
- **Nachbearbeitung nach erfolgreicher Übersetzung (`pipeline.py`, `cache.py`, `settings.py`):** Der Zwischenspeicher bleibt nach erfolgreichem Export standardmäßig erhalten (`keep_cache_after_success`, inkl. Zielsprache, übersetzter Kapitelüberschriften und Zusammenfassungen). „Nachbearbeiten …“ und CLI `rebuild` funktionieren dadurch auch für fertig übersetzte Bücher und erhalten Cover, Kapitelüberschriften und Zusammenfassungen.
- **Mistral-API-Resilienz & OCR 4.1 (`translator_api.py`, `mistral_ocr.py`, `cli.py`):** Exponential-Backoff mit Jitter und `Retry-After`-Auswertung (bis 3 Versuche, sofort abbrechbar) bei HTTP 429/5xx und transienten Verbindungsfehlern; Mistral OCR 4.1 entfernt Kopf- und Fußzeilen serverseitig (`extract_header`/`extract_footer`, `include_image_base64=False`). Die CLI nutzt zusätzlich `MISTRAL_API_KEY` als Umgebungsvariablen-Fallback.

### Geändert
- **Abhängigkeiten auf Stand 2026-12-24 aktualisiert (`requirements.txt`):** `PySide6 >= 6.12.1`, `PyMuPDF >= 2.2,<3` (behebt CVE-2026-82035 und Lazy-Layout-Overhead #5196), `requests >= 2.34.2`, `rapidocr-onnxruntime >= 1.4.4`; `llama-cpp-python >= 0.3.30,<0.3.36` bleibt bewusst gepinnt (AVX-512-SIGILL-Schutz).
- **Mehrsprachige Texte in GUI, Assistent & Installer (`main_window.py`, `wizard.py`, `packaging/`):** Veraltete Hinweise auf „Englisch → Deutsch“ bzw. „PDF“ wurden überall auf alle unterstützten Sprachen (DE/EN/FR/ES/IT) und Formate (PDF, EPUB, DOCX) aktualisiert.
- **Nicht-blockierende Hintergrundaktionen (`main_window.py`, `postedit.py`):** Update-Prüfung und KI-Begriffsrecherche (inkl. TranslateGemma-Kompatibilität ohne `system`-Rolle) laufen in eigenen `QThread`-Workern, sodass die Oberfläche flüssig bleibt.
- **Sicherheit, Integrität & Plattform-Unterstützung (`settings.py`, `cache.py`, `queue_store.py`, `updater.py`, `model_manager.py`):** `settings.json` erhält auf POSIX-Systemen Dateirechte `0600` (Schutz des API-Schlüssels); atomares Speichern über eindeutige Temp-Dateien; SHA-256-Prüfung beim Update-Download (falls von GitHub bereitgestellt) und `open` unter macOS; dynamischer `User-Agent` mit App-Version.
- **Modell- & Format-Feinschliff (`pipeline.py`, `translator_base.py`, `translator_local.py`, `document_reader.py`):** TranslateGemma-2K-Kontextschutz (effektive Abschnittsgröße max. 750 Wörter), `<think>…</think>`-Bereinigung für Reasoning-Modelle, begrenzter Kontext-Speicher, deterministische Ressourcen-Freigabe (`llm.close()`), Erkennung deutscher Word-Überschriftenstile (`Überschrift`, `Titel`) beim DOCX-Import.

### Behoben
- **Absturz nach jeder abgeschlossenen GUI-Übersetzung (`main_window.py`):** Der Button „Vokabeln exportieren …“ (`btn_vocab`) wurde bisher nicht erzeugt und löste in `_on_finished()` einen `AttributeError` aus – jetzt sauber in Schritt 3 angelegt und verdrahtet.
- **Absturz im Nachbearbeiten-Dialog (`postedit.py`):** `cache.done_count` wurde fälschlich als Methode statt Property aufgerufen (`TypeError`); zudem wird die OCR-Einstellung beim Öffnen von Scan-PDFs respektiert.
- **Hänger/Doppelstart der gebündelten EXE auf CPU-Rechnern (`app.py`, `translator_local.py`):** `llama_loadable()` startete im PyInstaller-Bundle die eigene EXE mit `-c` (öffnete ein zweites Fenster bis zum 120-s-Timeout); gelöst über `--probe-llama` vor den Qt-Imports und `CREATE_NO_WINDOW` unter Windows.
- **32-Bit-Überlauf bei großen Modell-Downloads (`main_window.py`, `wizard.py`):** Fortschrittsbalken skalieren nun 64-Bit-sicher (0–1000 Promille) für GGUF-Dateien über 2,14 GB.
- **Preset-Wechsel in den Einstellungen (`main_window.py`):** Ein vorbelegter Modellpfad überschreibt gewählte Modell-Presets nicht mehr; ein dynamischer Platzhalter zeigt das aktive Preset live an.
- **Download-Korruption & Piper-Stimmenpfad (`model_manager.py`, `updater.py`, `tts.py`):** Kein Doppel-Anhängen mehr bei HTTP 200 (korrekter `wb`/`ab`-Modus), Ablehnung unvollständiger Update-Downloads, Korrektur von übergroßen `.part`-Dateien und Speicherprüfung auf verbleibende Bytes; `tts.ensure_voice()` verwendet nun den tatsächlichen Hugging-Face-Downloadpfad statt nicht existierender flacher Dateipfade.
- **SSE-Umlaute, EPUB-Import/Spine & Pipeline-Abbruch (`translator_api.py`, `document_reader.py`, `epub_builder.py`, `epub_check.py`, `pipeline.py`, `cli.py`):** Explizites UTF-8 für Mistral-SSE-Streams (verhindert Umlaut-Mojibake), `<head>`/`<title>` werden beim EPUB-Import nicht mehr als Absatz extrahiert, `titlepage.xhtml` ist im EPUB-Spine enthalten, `epub_check` nutzt POSIX-Pfade für ZIP-Einträge auf Windows, Sprachwarnung prüft gegen die Zielsprache statt fest Deutsch, Abbruch in Zusammenfassungen und per `Strg+C` in der CLI (Exitcode 130) funktioniert sauber.

## v1.7.0 – 2026-11-29

### Neu
- **Mistral-Verbindung testen**: neuer CLI-Befehl `python -m gideons_uebersetzer verbindung testen` und neuer Button **„Verbindung testen …“** in den Einstellungen (Reiter „Übersetzungs-Modus“, läuft im Hintergrund). Prüft ohne Buchtext: Erreichbarkeit des Endpoints, Gültigkeit des API-Schlüssels (`GET /v1/models`, HTTP 401 wird klar gemeldet) und ob das konfigurierte Modell antwortet (Mini-Testaufruf mit 8 Token). Bei unbekanntem Modell werden die verfügbaren Modelle als Hilfe ausgegeben. Exit-Code 0/1 für Skripte.

## v1.6.1 – 2026-11-29

### Behoben
- **API-Modus (Mistral) crashte bei Content-Chunks**: Die Mistral-API liefert `delta.content` im Stream nicht immer als String, sondern als **Liste von Content-Chunks** (z. B. Text + Referenz/Zitate oder Thinking bei Reasoning-Modellen). Daraus entstand `TypeError: sequence item 0: expected str instance, list found` („Abschnitt 1 ist fehlgeschlagen …“). Content wird jetzt überall normalisiert (`content_to_str`): nur Text-Chunks landen in der Übersetzung, Thinking/Referenzen/Bilder werden übersprungen. Betrifft `ApiTranslator`, `LocalTranslator` (defensiv) und die Pipeline.
- Zeichenzählung (`chars_sent`) behandelt Content-Chunk-Listen korrekt (zählt nur den Text).

## v1.6.0 – 2026-11-29

### Neu
- **Warteschlange wird persistiert (schließt #6):** Die Dokumentliste liegt in `queue.json`
  (App-Datenverzeichnis) und überdauert Neustarts; Status je Dokument (offen/fertig/fehlgeschlagen)
  wird mitgeschrieben und in der GUI angezeigt. Optional „beim Start automatisch abarbeiten“
  (Einstellung, Default aus). CLI: `uebersetzen` ohne Argumente arbeitet die gespeicherte Queue ab.
- **EPUB-Strukturprüfung (schließt #7):** eigene Prüfung ohne Java (container.xml, OPF,
  Manifest/Spine, nav/NCX, dc:language, XML-Wohlgeformtheit) + optional epubcheck bei vorhandener
  Java. Nach jedem Export in CLI/GUI ausgegeben und im Diagnose-Report als „Letztes EPUB“.
- **Post-Editing & KI-Recherche (schließt #8):** Dialog „Nachbearbeiten …“ – übersetzte Abschnitte
  aus dem Zwischenspeicher editieren und das EPUB ohne Neu-Übersetzung neu bauen. „Recherche starten“
  erfragt zu einem markierten Begriff, wie er in der Zielsprache gehandhabt wird (Eigenname /
  Lehnwort / Slang / Fachbegriff …); die Empfehlung lässt sich ins Glossar übernehmen.
  CLI: `recherche <begriff>` und `rebuild <dokument>`.
- **Lern-Features (schließt #9):** Anki-Vokabelexport als CSV (utf-8-sig; term, translation, Kontext,
  Kapitel) per `--export-vocab` bzw. GUI-Button „Vokabeln exportieren …“; Kapitel-Zusammenfassungen
  als Extra-Kapitel im EPUB (`--summaries` / Einstellung).
- **Hörbuch-Ausgabe (schließt #10):** optionale lokale TTS (Piper; `pip install piper-tts`,
  nicht im Installer gebündelt): WAV pro Kapitel + M3U-Playlist neben dem EPUB; Stimme wird
  einmalig von Hugging Face geladen, je Zielsprache vorbelegt, Tempo einstellbar
  (`--tts`, `--tts-voice`, Einstellung „Hörbuch“).
- **macOS- & Linux-Builds (schließt #11):** CI-Workflow `build-macos-linux.yml`
  (Matrix macos-latest arm64 + ubuntu-latest) baut PyInstaller-App-Ordner als Artefakte
  (Spec `gideons_uebersetzer_posix.spec`); offizielle Releases bleiben Windows-Installer vorbehalten.

### Behoben
- `build_epub` bekam in `pipeline.run()` die Zielsprache nicht übergeben – trotz Zielsprachen-Wahl
  (v1.5.0) wäre das EPUB immer mit `lang="de"` erzeugt worden.
- **llama-cpp-python auf `>=0.3.30,<0.3.36` gepinnt:** Ab 0.3.36 dispatchen die Wheels
  AVX-512-Varianten, die auf CPUs ohne echtes AVX-512 hart crashen (0xC000001D / SIGILL –
  z. B. GitHub-Azure-Runner mit hypervisor-seitig maskiertem AVX-512 seit Nov 2026, Dadurch
  schlug der CI-Schritt „llama.cpp pruefen“ fehl). Zusätzlich prüft `translator_local` per
  Subprozess-Probe (`llama_loadable()`), ob `import llama_cpp` sicher ist, und meldet statt
  Prozess-Crash eine klare Fehlermeldung mit Installationshinweis.
- `lbl_queue_summary` wurde in `MainWindow` nie erzeugt (nur verwendet) – AttributeError in den
  GUI-Tests auf Windows/macOS; Label wird jetzt in der Warteschlangen-Gruppe angelegt.
- `queue_store` speichert Pfade als Original-String (Windows-Pfadvergleich plattformsicher).

## v1.5.0 – 2026-11-28

### Neu
- **Zielsprache wählbar (schließt #5):** Neben der Ausgangssprache (auto/en/fr/es/it/de) ist
  jetzt auch die **Zielsprache** einstellbar – de/en/fr/es/it (Standard Deutsch) – im
  GUI-Dropdown der Einstellungen und per CLI `--target-lang en`. Prompts und Stil-Profile
  werden sprachpaar-abhängig gebaut („ins Englische …“), TranslateGemma erhält passende
  `source_lang_code`/`target_lang_code`, die Qualitätsprüfung prüft gegen das jeweilige
  Sprachpaar und Kapitelüberschriften werden in die Zielsprache übersetzt. Die EPUB-Ausgabe
  richtet sich nach der Zielsprache: `dc:language` + `lang`-Attribute + Dateisuffix
  (z. B. `Titel (englisch).epub`); deutsche Anführungszeichen (»…«) nur noch bei Ziel Deutsch.
  Gleiche Ausgangs- und Zielsprache wird automatisch auf „auto“ zurückgesetzt.

## v1.4.2 – 2026-11-28

### Geändert
- **Abhängigkeiten auf den Stand 2026-11-28 angehoben und gegen die jeweils neueste
  Version geprüft:** PySide6 >= 6.12 (aktuell 6.12.0), PyMuPDF >= 1.26,<3 (2.x getestet:
  `get_text("dict")`, `get_pixmap`/`Matrix`, `tobytes("png")` unverändert), ebooklib >= 0.21,
  python-docx >= 1.2.0, requests >= 2.34, huggingface_hub >= 2.5 (`hf_hub_url` und
  `get_hf_file_metadata` weiterhin mit gleicher Signatur vorhanden), llama-cpp-python
  >= 0.3.36 (Streaming-Shape `choices[0].delta.content` bestätigt), rapidocr-onnxruntime
  >= 1.4, pytest >= 9.
- Qt-Enum im neuen Stil: `Qt.WaitCursor` → `Qt.CursorShape.WaitCursor` (ab PySide6 6.3
  empfohlener Enum-Stil).
- Aufräumen (pyflakes): unbenutzte Imports entfernt (`field` in cache/settings,
  `Chapter` in epub_builder, `pdf_reader` in pipeline, `json`/`TranslationCache` in
  test_cli, `requests` in zwei Tests, doppelte `QApplication`-Importzeile in
  test_gui_smoke), unbenutzte lokale Variablen entfernt (`spine`, `xs`, `orig_run`),
  unnötige `nonlocal`-Namen gestrichen, OCR-Verfügbarkeit per `importlib.util.find_spec`
  statt Probe-Import.

### Behoben
- `CliListener.on_progress` in der CLI nutzte in der Annotation den nicht importierten
  Namen `ProgressInfo` (fiel wegen `from __future__ import annotations` nie auf);
  jetzt korrekt aus `pipeline` importiert.
- **20 `__pycache__`-Dateien aus dem Git-Repository entfernt**, die trotz `.gitignore`
  eingecheckt waren und ständig Änderungen im Arbeitsverzeichnis meldeten.

## v1.4.1 – 2026-11-22

### Behoben
- **Falsche Alarme „Der Text wirkt nicht übersetzt“ bei kurzen und normalen deutschen
  Abschnitten (`translator_base.py`):** Die Stoppwort-Listen enthielten bisher auch
  deutsch-identische Wörter wie `an`, `in`, `was`, `i` (bzw. `des` bei Französisch). Gerade
  bei kurzen Abschnitten (z. B. *„Bitte spende an … / Kommentare an …“* oder *„In diesem
  Kapitel …“*) überschritt bereits ein zweimaliges `an` die 6-%-Schwelle und ließ gültige
  deutsche Übersetzungen 3× durchfallen. Deutsch-identische Wörter wurden entfernt; die
  Prüfung verlangt nun mindestens 3 eindeutige Fremdsprachen-Stoppwörter (> 8 %) und schlägt
  nicht mehr an, wenn mehr deutsche als fremdsprachige Stoppwörter vorliegen.

### Neu
- **Automatischer Rettungsversuch bei schwierigen Abschnitten (`pipeline.py`):** Beim
  letzten Wiederholungsversuch wird der vorherige Stützkontext zurückgesetzt; schlägt ein
  großer Abschnitt (≥ 250 Wörter) dennoch fehl, teilt die Pipeline ihn automatisch an einer
  Absatz-/Satzgrenze in zwei Hälften und übersetzt beide Teile einzeln.

## v1.4.0 – 2026-11-22

### Neu
- **Automatisches Buch-Glossar (`intelligence.py`, `pipeline.py`):** Scannt das Buch vorab
  lokal nach wiederkehrenden Eigennamen und Orten (z. B. Figurennamen), damit diese über das
  gesamte Buch hinweg einheitlich beibehalten werden. Eigene Glossar-Einträge haben stets
  Vorrang; in den Einstellungen (*Qualität & OCR*) bzw. per CLI `--no-auto-glossary`
  steuerbar.
- **Stil- & Genre-Profile (`translator_base.py`, `settings.py`):** Wählbar in den
  Einstellungen (*Qualität & OCR*) oder per CLI `--style`:
  - *Roman / Belletristik* (flüssig, literarisch, natürliche Dialoge),
  - *Sachbuch* (klar, präzise, sachlicher Stil),
  - *Fachbuch / Technik* (exakt, etablierte Fachbegriffe bleiben erhalten).
- **Zweisprachiges EPUB (schließt #2, `epub_builder.py`):** Neue Option *„Zweisprachiges
  EPUB erzeugen“* (Einstellungen → *Qualität & OCR* bzw. CLI `--bilingual`). Stellt
  Originalabsatz (dezent kursiv und eingerückt) und deutsche Übersetzung paarweise
  untereinander dar (`<Titel> (zweisprachig).epub`).
- **Gezieltes Nachübersetzen fehlgeschlagener Abschnitte (`pipeline.py`, `main_window.py`,
  `cli.py`):** Bleiben Abschnitte fehlgeschlagen, wird der Zwischenspeicher ab sofort
  behalten statt gelöscht. Im Abschluss-Dialog erscheint der Knopf **„Fehlgeschlagene
  nachübersetzen“** (bzw. CLI `--retry-failed`), der gezielt nur diese Abschnitte erneut
  übersetzt.
- **Erweiterte Ausgangssprachen mit Auto-Erkennung (`intelligence.py`, `translator_base.py`):**
  Neben Englisch werden jetzt auch **Französisch, Spanisch und Italienisch** als
  Ausgangssprachen unterstützt (Standard: *Automatisch erkennen*, einstellbar in
  *Allgemein & Modus* bzw. CLI `--source-lang`). Prompts, TranslateGemma-Sprachcode und
  Qualitätsprüfung passen sich automatisch an.

### Geändert
- **README.md & ROADMAP.md aktualisiert:** Neue v1.4.0-Funktionen, CLI-Beispiele und
  abgeschlossenes Issue #2 dokumentiert.

## v1.3.0 – 2026-11-22

### Neu
- **Intelligente PDF-Bereinigung (`pdf_reader.py`):** Wiederkehrende Kopf- und Fußzeilen
  (Kolumnentitel) werden automatisch über die Seiten hinweg erkannt und entfernt;
  Silbentrennungen am Zeilenende (`transla-\ntion`) werden vor der Übersetzung geheilt.
- **Automatische Übersetzung von Kapitelüberschriften (`pipeline.py`, `epub_builder.py`):**
  Erkannte englische Kapitelüberschriften werden gebündelt ins Deutsche übersetzt und
  erscheinen sowohl im Kapitelkopf als auch im Tolino-Inhaltsverzeichnis (nav + NCX).
- **Hardware-Empfehlung & Spracherkennung (`intelligence.py`):** Die App erkennt lokal RAM
  und NVIDIA-GPU, empfiehlt in den Einstellungen (inkl. Direktknopf „Empfehlung wählen“)
  und im Erststart-Assistenten das passende lokale Sprachmodell und gibt im Protokoll einen
  Hinweis aus, falls ein Dokument bereits überwiegend auf Deutsch vorliegt.
- **Warteschlangen-Übersicht im Hauptfenster:** Zeigt beim Hinzufügen von Dokumenten direkt
  Anzahl, Gesamtgröße und vorhandene fortsetzbare Zwischenspeicher an.
- **Intelligentes Satzgrenzen-Chunking, Glossar-Filterung & Halluzinationsschutz:**
  Überlange Einzelabsätze werden sauber an Satzgrenzen geteilt, große Glossare pro Abschnitt
  auf relevante Begriffe gefiltert und auffällig überlange Antworten automatisch wiederholt.

### Geändert
- **README.md optimiert:** Klarere Struktur mit Highlights, Modell-Vergleichstabelle,
  aktueller Projektübersicht und einem neuen Abschnitt mit konkreten Vorschlägen für weitere
  Features und Optimierungen.

### Behoben
- **TranslateGemma `max_tokens`-Berechnung (`translator_local.py`):** Strukturierte
  Listen-Nachrichten von TranslateGemma wurden bisher bei der Zeichenzählung nicht korrekt
  ausgewertet; die Ausgabelänge wird jetzt zuverlässig aus dem tatsächlichen Text berechnet.

## v1.2.5 – 2026-11-18

### Behoben
- **Abschnitts-Überschriften („1. …“, „2. …“, „3. …“ sowie Karten-Titel in den Einstellungen)
  saßen auf der Rahmenlinie und wirkten verrutscht:** `QGroupBox::title` saß bisher mit
  `subcontrol-origin: margin` auf der oberen Rahmenkante, wodurch Qt hinter dem Titel einen
  andersfarbigen Ausschnitt im Hintergrund-Farbverlauf gerendert hat. Die Überschriften liegen
  jetzt mit `subcontrol-origin: padding` sauber als bündige Karten-Kopfzeile innerhalb der
  abgerundeten Boxen.

## v1.2.4 – 2026-11-18

### Neu
- **Intuitive 3-Schritte-Bedienung im Hauptfenster:** Das Hauptfenster ist jetzt klar in drei
  nummerierte Bereiche gegliedert:
  1. *Dokumente auswählen (Warteschlange)* – mit sichtbarem Drag-&-Drop-Hinweis und klaren
     Listen-Aktionen („+ Dokumente hinzufügen …“, „Auswahl entfernen“, „Liste leeren“),
  2. *Ausgabe & Übersetzungsmodus* – Zielordner inkl. Direktknopf „Ordner öffnen“, optionales
     Glossar sowie Status-Badge des aktiven Werkzeugs (zeigt im Offline-Modus direkt an, ob und
     welches lokale Modell bereitsteht),
  3. *Übersetzung & Live-Einblick* – Hauptaktion „Übersetzen starten“ direkt neben dem
     Fortschrittsbalken; darunter zwei übersichtliche Reiter für „Live-Textprobe (aktueller
     Abschnitt)“ und „Protokoll & Details“ statt zweier übereinander gequetschter Textfelder.
- **Einstellungen in 3 übersichtlichen Reitern:** „Allgemein & Modus“ (Design, Zielordner,
  Glossar, Offline/Online-Werkzeug mit automatischer Aktivierung der API-Felder),
  „Offline-Modell“ (Modell-Auswahl, Speicherstatus, Laden/Löschen, Erststart-Assistent) und
  „Qualität & OCR“ (Temperatur, Abschnittsgröße, lokale oder Mistral-OCR).
- **Installer im kuscheligen App-Design & eigenes App-Icon:** Neues Buch-Wappen-Icon
  (`packaging/app_icon.ico`) für EXE, Fenster, Desktop-/Startmenü-Verknüpfungen und
  Setup-Datei sowie passende Inno-Setup-Banner (`wizard_banner.bmp`, `wizard_small.bmp`)
  und warme Creme-/Kastanien-Farbgebung im Installations-Assistenten (`InitializeWizard`).

### Geändert
- **Design abgerundet (`theme.py`):** Klare visuelle Hierarchie zwischen primären
  Hauptaktionen (kräftiger Akzent-Button für „Übersetzen starten“, „Gewähltes Modell laden“,
  „Speichern“) und sekundären Buttons (ruhiger, warm gerahmter Kartenton); dazu passend
  gestaltete Reiter (`QTabWidget`), Checkbox-/Radio-Indikatoren, Status-Badges und ein
  abgerundeter Erststart-Assistent.

## v1.2.3 – 2026-11-18

### Neu
- **Kuscheliges saisonales Design:** neues Theme-Modul (`theme.py`) mit Qt-Stylesheet.
  Standard-Modus „Automatisch (saisonal)“ wechselt die Palette mit der Jahreszeit – aktuell
  **Herbst** (warmes Creme/Amber, Akzent Kastanie, 🍂 im Fenstertitel und als Gruß-Label),
  dazu Winter (❄️, eisiges Blau mit Kerzenrot), Frühling (🌸) und Sommer (☀️). Dazu
  abgerundete Buttons und Eingabefelder, warmer Farbverlauf im Fensterhintergrund,
  Akzentfarbe für Fortschrittsbalken und Textauswahl. Fest wählbar in den Einstellungen
  (Design-Dropdown): „Hell“ und „Dunkel (kuschelig)“; wird live übernommen und erscheint im
  Diagnose-Report.

### Behoben
- **CI: GUI-Smoke-Tests crashten nach „alle Tests bestanden“ mit Zugriffsverletzung
  (0xC0000005) beim Prozess-Teardown** – der Build schlug dadurch mit Exitcode 1 fehl.
  Qt wird in den Tests jetzt kontrolliert abgebaut (Fenster schließen, `deleteLater`,
  QApplication per `shiboken6.delete` freigeben), und das App-Stylesheet wird nicht mehr in
  jedem `MainWindow.__init__` erneut gesetzt (einmalig in `app.py` bzw. nach Einstellungs-OK).

## v1.2.2 – 2026-11-17

### Geändert
- **Packaging: Onedir statt Onefile.** Die App wird jetzt als Ordner installiert
  (`Gideons-Uebersetzer.exe` + `_internal\`), nicht mehr als einzelne EXE, die sich bei jedem
  Start nach `%TEMP%\_MEI...` entpackt. Hintergrund: der wiederkehrende Startfehler
  „Failed to load Python DLL ... python312.dll – LoadLibrary: Das angegebene Modul wurde nicht
  gefunden“ tritt bei Onefile-Builds auf, wenn ein Antivirus (z. B. Windows Defender) eine frisch
  entpackte DLL im temporären `_MEI`-Verzeichnis quarantäniert. Ohne Temp-Extrakt entfällt diese
  Fehlerquelle; die VC-Runtime-DLLs liegen außerdem weiterhin garantiert im Bundle.
- **CI-Bundle-Check jetzt für Onedir:** `packaging/check_bundle.py` akzeptiert außer der EXE auch
  den App-Ordner (`packaging/dist/Gideons-Uebersetzer`) und prüft `llama.dll`/`ggml`,
  `python312.dll`, `vcruntime140.dll` sowie sämtliche Importe von `python312.dll`
  (im Bundle oder Windows-System-DLL). Läuft in CI und in `build-windows.bat`.

## v1.2.1 – 2026-11-17

### Behoben
- **Übersetzen im Mistral-API-Modus schlug mit HTTP 422 fehl:** Bei gewähltem
  TranslateGemma-Preset wurde das strukturierte Prompt-Format (user-content als Liste mit
  `source_lang_code`/`target_lang_code`) auch an die Mistral-API geschickt, die nur
  String-Content akzeptiert – jeder Abschnitt endete mit „Input should be a valid
  string“. Das TranslateGemma-Format wird jetzt nur noch im Offline-Betrieb (lokal via
  llama.cpp, Chat-Template des GGUF) verwendet; im API-Betrieb immer das Standard-Format.
- **Start der EXE auf Rechnern ohne installiertes VC++-Redist abgesichert:** `python312.dll`
  hängt an `vcruntime140.dll` (Startfehler „Failed to load Python DLL … LoadLibrary: Das
  angegebene Modul wurde nicht gefunden“). Die VC-Runtime-DLLs werden jetzt explizit in
  die EXE gebündelt, und ein neuer CI-Schritt (`packaging/check_bundle.py`, läuft auch im
  lokalen `build-windows.bat`) prüft, dass `python312.dll` + `vcruntime140.dll` im Bundle
  liegen und dass jede von `python312.dll` importierte DLL im Bundle oder eine
  Windows-System-DLL ist – sonst schlägt der Build fehl (der Smoke-Test allein merkt das
  nicht, weil der CI-Runner das Redist installiert hat).

## v1.2.0 – 2026-11-16

### Neu
- **Warteschlange (mehrere Dokumente nacheinander):** GUI: Liste mit „Hinzufügen …“ /
  „Entfernen“ / „Leeren“, Drag & Drop nimmt mehrere Dateien; Start arbeitet die Liste
  sequenziell ab (einmalig geladenes Modell wird für alle Dokumente wiederverwendet,
  Fehler bei einem Dokument brechen die Schlange nicht ab, am Ende Sammel-Übersicht).
  CLI: `uebersetzen buch1.pdf buch2.epub buch3.docx …` (positional nargs="+"), pro Dokument
  eigene Zusammenfassung, Exitcode 1 wenn eines fehlschlägt.
- **EPUB und DOCX als Eingabeformate** (schließt #1): neuer `document_reader.py` liest
  EPUB (ebooklib, Spine-Reihenfolge, h1–h4 als Kapitel) und DOCX (python-docx, Heading-Stile
  als Kapitel) in dieselbe Kapitel/Absatz-Struktur wie PDFs. Dateidialog und Drag & Drop
  akzeptieren `*.pdf *.epub *.docx`.

## v1.1.7 – 2026-11-16

### Neu
- **Modell-Auswahl (Presets) in den Einstellungen:** Qwen2.5-7B-Instruct (empfohlen, 4,7 GB),
  **TranslateGemma-12B-IT** (spezialisiert auf Übersetzung, 6,8 GB) und TranslateGemma-4B-IT
  (kompakt, 2,3 GB). „Modell laden“ lädt das gewählte Preset. TranslateGemma bekommt ein
  eigenes Prompt-Format (kein System-Prompt, strukturiertes user-content en→de laut seinem
  Chat-Template). Wird ein älteres Legacy-Modell erkannt, erscheint ein Hinweis in den
  Einstellungen; der Report zeigt Preset + Legacy-Flag.

### Behoben
- **Modell-Download in den Einstellungen:** echter Fortschrittsbalken mit MB/s und
  funktionierendem Abbrechen (QProgressDialog + Worker-Thread); wenn das gewählte Modell schon
  lokal liegt, kommt sofort ein Hinweis statt eines leeren Dialogs.
- **Live-Textprobe:** robusteres Anhängen der Token (Cursor ans Ende, insertPlainText) plus
  GUI-Regressionstest.

## v1.1.6 – 2026-11-16

### Neu
- **Update-Funktion (manuell, nie automatisch):** Knopf „Update …“ in der GUI bzw. CLI `update`
  prüft die neueste GitHub-Release (`api.github.com`), lädt bei Bedarf den versionierten Installer
  (`Tolino-Uebersetzer-Setup-<Version>.exe`) mit Fortschritt/Abbruch/Fortsetzen von github.com und
  startet ihn (gleiche AppId → Upgrade der bestehenden Installation; die App beendet sich dafür).
  `update --check` prüft nur. Es gibt keinen Auto-Check beim Start – der Offline-Standard bleibt
  unangetastet; die Update-Prüfung kontaktiert GitHub nur auf ausdrücklichen Klick und meldet das.

## v1.1.5 – 2026-11-16

### Neu
- **Diagnose-Report:** neuer CLI-Befehl `report` und ein Knopf „Report erstellen …“ in der GUI.
  Erzeugt eine einzelne Markdown-Datei (Klartext-Abschnitte + JSON-Anhang) mit App-Version,
  Plattform, Einstellungen (API-Schlüssel redigiert), Modell-Status, OCR-Backend, allen
  Zwischenspeichern inklusive fehlgeschlagener Abschnitte samt Qualitäts-Problem und kurzem
  Quelltext-Ausschnitt (max. 300 Zeichen) sowie dem Log-Tail. Zum Fehlerfinden bzw. zur
  Qualitätsverbesserung einfach die Datei weitergeben – sie enthält weder API-Schlüssel
  noch Buchinhalte.

## v1.1.4 – 2026-11-16

### Neu
- **Besseres lokales Standardmodell:** Qwen2.5-7B-Instruct (Q4_K_M, ca. 4,7 GB, 32k Kontext)
  statt Mistral-7B-Instruct-v0.3 – deutlich robustere deutsche Übersetzungen, weniger
  Prompt-Echos. Bereits heruntergeladene Mistral-Modelle werden weiterhin verwendet
  (kein erneuter Download); das Modell ist wie gehabt in den Einstellungen änderbar.
- **Mistral OCR als optionales OCR-Backend** (Einstellungen/CLI `--ocr-backend mistral`):
  gescannte Seiten werden dann über die Mistral-OCR-API (`mistral-ocr-latest`) erkannt.
  Nur im bewusst eingeschalteten Online-Betrieb aktiv – dann werden die Seitenbilder
  der Scans an Mistral übertragen (Text-Seiten nicht). Standard bleibt lokales RapidOCR.

### Geändert
- **Modell-Antworten werden bereinigt, bevor sie geprüft werden:** Code-Fences,
  führende „Translation:“-/„Übersetzung:“-Zeilen, Anführungszeichen um den gesamten
  Text und Chat-Template-Reste werden abgeschnitten. Retries laufen mit Temperatur 0
  und einem verschärften Hinweis („jeden Satz vollständig übersetzen“).

## v1.1.3 – 2026-11-16

### Behoben
- **llama.dll lädt im fertigen Installer nicht** („Failed to load shared library …
  not found when the application was frozen“): Das bis dato gebündelte CUDA-Build von
  llama-cpp-python (cu124) hängt zur Laufzeit am NVIDIA-Treiber (nvcuda.dll) und ist auf
  Rechnern ohne GPU nicht ladbar. Der Release-Build bündelt jetzt das CPU-Wheel von PyPI.
  Zusätzlich sammelt PyInstaller die nativen DLLs (`llama_cpp/lib/*.dll`) jetzt pro
  Collector einzeln, damit ein Importfehler auf dem Build-Rechner die DLLs nicht mehr aus
  dem Bundle wirft. Neuer CI-Check: llama_cpp muss auf dem Runner ladbar sein und
  llama.dll + ggml-DLLs müssen im EXE-Bundle liegen.

## v1.1.2 – 2026-11-16

### Geändert
- **Installer-Datei trägt die Versionsnummer:** `Tolino-Uebersetzer-Setup-<Version>.exe`
  (z. B. `Tolino-Uebersetzer-Setup-1.1.2.exe`). Die Version kommt aus dem Tag `v*`
  bzw. bei main-Builds aus dem obersten `## vX.Y.Z`-Abschnitt in CHANGELOG.md;
  der lokale Build (`packaging/build-windows.bat`) liest dieselbe Version aus dem CHANGELOG.

### Behoben
- **Modell-Download schlug mit 404 fehl:** Hugging Face hat die GGUF-Dateien umbenannt
  (neues Namensschema mit Bindestrich statt Punkt vor der Quantisierung). Standard-Datei
  ist jetzt `Mistral-7B-Instruct-v0.3-Q4_K_M.gguf`. Eine bereits unter dem alten Namen
  (`Mistral-7B-Instruct-v0.3.Q4_K_M.gguf`) vorhandene Datei wird weiterhin verwendet –
  kein erneuter 4,4-GB-Download.

## v1.1.1 – 2026-11-15

### Behoben
- **Startfehler des Installers:** „Failed to execute script 'app' … attempted relative
  import with no known parent package“. Ursache: PyInstaller-Entry-Skript mit relativen
  Importen. Jetzt dünner Einstiegspunkt `packaging/entry.py` mit absolutem Import;
  zusätzlich CI-Smoke-Test („EXE --version“ muss mit Exitcode 0 enden), damit ein solcher
  Importfehler nie wieder unbemerkt in ein Release gelangt.

## v1.1.0 – 2026-11-15

### Neu
- **OCR für gescannte PDFs:** Seiten ohne Textebene werden automatisch per OCR
  erkannt (RapidOCR/ONNX, 200 dpi, vollständig lokal – die Modelle sind in der
  EXE gebündelt). Gemischte PDFs (Text + Scan) funktionieren ebenfalls.
  Kapitel-Erkennung im OCR-Text per Heuristik; Fortschritt pro Seite im Protokoll.
- Einstellung „OCR für gescannte PDFs“ in den Einstellungen (Standard: an);
  CLI-Flag `--no-ocr`. Bei ausgeschaltetem OCR klare Abbruchmeldung.

### Geändert
- Installer wächst auf ca. 470 MiB (ONNX-Runtime + OCR-Modelle + OpenCV gebündelt).

### Behoben
- GUI-Test auf dem Windows-Runner (QWizard: `pageIds()` statt `pageCount()`).

## v1.0.0 – 2026-11-14

### Neu
- Erste fertige Version: englische PDFs ins Deutsche übersetzen und als EPUB 3
  für den Tolino ausgeben – per Ein-Klick-Installer `Tolino-Uebersetzer-Setup.exe`
  (kein separates Python, kein Ollama).
- **Offline (Standard):** eingebettetes llama.cpp (GGUF Q4_K_M, Mistral-7B-Instruct-v0.3,
  ca. 4,4 GB), Modell-Download beim ersten Start mit Fortschritt, Geschwindigkeit,
  Abbrechen und Fortsetzen; Ablage unter `%LOCALAPPDATA%\Tolino-Uebersetzer\models`.
  CUDA-Beschleunigung falls vorhanden, sonst CPU mit klarer Warnung.
- **Notnagel (optional, nur nach bewusstem Einschalten):** Mistral-API
  (`mistral-small-latest`, Streaming) mit API-Schlüssel; Zusammenfassung mit
  gesendeten Zeichen (Kostenschätzung).
- PDF-Import per Dialog und Drag & Drop; Kapitelerkennung per Schriftgrößen-Heuristik.
- Übersetzung Abschnitt für Abschnitt (~1500 Wörter) mit Stützkontext und Glossar
  („Begriff = Übersetzung“-Datei); Qualitätsprüfung je Abschnitt (Länge, Prompt-Reste,
  unübersetzter Text) mit bis zu 2 Wiederholungen, danach Notiz im EPUB.
- Fortschrittsbalken mit Seite, Abschnitten, geschätzter Restdauer, Live-Textprobe;
  Abbrechen wirkt sofort; unterbrochene Übersetzungen per JSON-Zwischenspeicher
  mit einem Klick fortsetzbar.
- EPUB 3 ohne DRM: nav + NCX, `dc:language=de`, deutsche Anführungszeichen (»…«),
  Titelseite mit Hinweis, optionales Deckbild aus Seite 1.
- Erststart-Assistent (Offline an erster Stelle, 2 Klicks bis betriebsbereit),
  Einstellungen persistiert in `settings.json`.
- Automatischer Windows-Build je Push/Tag via GitHub Actions.
