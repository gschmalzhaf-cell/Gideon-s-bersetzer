# Gideon's Übersetzer

Desktop-Anwendung (Windows-Installer + macOS/Linux-Builds & CLI), die Bücher und Dokumente (**PDF, EPUB, DOCX** – **Deutsch, Englisch, Französisch, Spanisch, Italienisch** mit automatischer Spracherkennung) lokal in die gewünschte Zielsprache (Standard: **Deutsch**) übersetzt und daraus ein sauberes **EPUB 3** (einsprachig oder **zweisprachig**) für den **Tolino-E-Book-Reader** erzeugt.

> **Privatsphäre zuerst:** Standardmäßig läuft alles **100 % offline** auf Ihrem eigenen Gerät – kein Internet nach dem einmaligen Modell-Download, kein API-Schlüssel, kein Buchinhalt verlässt Ihren Rechner.

---

## Highlights

- **„Cozy Literary Atelier“-Oberfläche in 3 Schritten (v1.8.0):**
  1. **Dokumente auswählen (Warteschlange):** Illustrierte Drag-&-Drop-Zone für leere Listen, Drag-&-Drop-Sortierung direkt in der Warteschlange, persistente Speicherung (`queue.json`) inkl. Status- und Cache-Übersicht sowie „Nachbearbeiten …“.
  2. **Ausgabe & Übersetzungsmodus:** Zielordner inkl. Direktknopf *„Ordner öffnen“*, optionales Glossar und farbcodiertes Status-Badge des aktiven Werkzeugs/Modells.
  3. **Übersetzung & Live-Einblick:** Fortschrittsbalken mit Restdauer-Schätzung, sofort wirksamer Abbrechen-Knopf, sicheres Schließen mit Rückfrage, Anki-Vokabelexport (*„Vokabeln exportieren …“*) sowie getrennte Reiter für **Live-Textprobe** (Leseschrift) und **Protokoll & Details** (Monospace).
- **Kuscheliges saisonales Design & passender Installer:** Automatische Farbpaletten je nach Jahreszeit (Herbst 🍂, Winter ❄️, Frühling 🌸, Sommer ☀️) sowie feste Modi *Hell* und *Dunkel (kuschelig)* – abgestimmt mit eigenem Buch-Wappen-Emblem, Erststart-Assistent und Windows-Installer.
- **Intelligente Übersetzungs-Pipeline (v1.3.0 – v1.8.0):**
  - **Bidirektionale Mehrsprachigkeit mit Auto-Erkennung:** Unterstützt **Deutsch, Englisch, Französisch, Spanisch und Italienisch** als Ausgangs- und Zielsprache inkl. angepasster Prompts, Qualitätsprüfung, EPUB-Metadaten (`dc:language`) und typografischer Anführungszeichen (`»…«` bei Ziel Deutsch).
  - **Stil- & Genre-Profile:** Wählbar zwischen *Roman / Belletristik* (flüssig, literarisch), *Sachbuch* (klar, präzise) und *Fachbuch / Technik* (exakt, Fachbegriffe erhalten).
  - **Automatisches Buch-Glossar:** Scannt das Buch vorab nach wiederkehrenden Eigennamen und Orten (z. B. `Sherlock Holmes`, `Baker Street`), damit Namen über das gesamte Buch konsistent bleiben; eigene Glossar-Einträge haben stets Vorrang.
  - **Zweisprachiges EPUB & Lern-Features:** Optionales zweisprachiges Ausgabeformat (`<Titel> (zweisprachig).epub`), Kapitel-Zusammenfassungen als Extra-Kapitel (`--summaries`) und Anki-kompatibler Vokabelexport als CSV (`--export-vocab`).
  - **Nachbearbeitung, KI-Recherche & Gezieltes Nachübersetzen:** Der Zwischenspeicher bleibt nach Abschluss standardmäßig erhalten (`keep_cache_after_success`), sodass übersetzte Abschnitte im Nachbearbeiten-Dialog editiert, schwierige Begriffe per KI im Hintergrund recherchiert, fehlgeschlagene Abschnitte gezielt nachübersetzt (`--retry-failed`) und EPUBs ohne Neu-Übersetzung neu gebaut (`rebuild`) werden können.
  - **Automatische PDF-Bereinigung & EPUB-Strukturprüfung:** Erkennt und entfernt wiederkehrende Kopf-/Fußzeilen, heilt Silbentrennungen (`transla-\ntion` → `translation`), übersetzt Kapitelüberschriften gebündelt für das Inhaltsverzeichnis (nav + NCX) und prüft jedes erzeugte EPUB strukturell (ohne Java, optional mit `epubcheck`).
  - **Automatische Deckbilder (v1.9.0, Einstellung seit v1.9.1):** Vorhandene Cover aus EPUB, PDF und DOCX werden übernommen. Fehlt ein Cover, erzeugt die App offline ein passendes PNG aus Titel und Autor – in GUI, CLI und beim Neuaufbau aus dem Zwischenspeicher. In den Einstellungen lässt sich das abschalten; `--no-cover` deaktiviert es auch direkt in der CLI, einschließlich `rebuild`.
  - **Gescannte PDFs (OCR) & optionales Hörbuch (Piper-TTS):** Seiten ohne Textebene werden lokal per **RapidOCR** erkannt (optional Mistral OCR 4.1 im Online-Betrieb); optional erzeugt lokale **Piper-TTS** (inkl. Piper 1.9+, Stimme & Tempo konfigurierbar) Kapitel-WAVs samt M3U-Playlist.
  - **Satzgrenzen-Chunking, TranslateGemma-2K-Schutz & Hardware-Empfehlung:** Überlange Absätze werden an Satzgrenzen geteilt, TranslateGemma-Chunks auf sichere 750 Wörter gedeckelt, `<think>`-Blöcke bereinigt und RAM/GPU lokal für eine passende Modell-Empfehlung ausgewertet.
- **Unterbrechen & Fortsetzen:** Jeder übersetzte Abschnitt wird atomar zwischengespeichert; nach einem Abbruch kann genau dort fortgesetzt werden.

---

## Schnellstart (Windows)

1. Neuesten Installer `Tolino-Uebersetzer-Setup-<Version>.exe` unter [GitHub Releases](https://github.com/gschmalzhaf-cell/Gideon-s-bersetzer/releases) herunterladen und ausführen.
2. Beim ersten Start führt der **Erststart-Assistent** in zwei Klicks durch den einmaligen Download des lokalen Sprachmodells (gespeichert unter `%LOCALAPPDATA%\Tolino-Uebersetzer\models`).
3. Dokumente in das Hauptfenster ziehen und **„Übersetzen starten“** klicken.

---

## Übersetzungsmodi & Modelle

| Modus | Modell / Backend | Besonderheit | Privatsphäre |
| :--- | :--- | :--- | :--- |
| **Offline (Standard)** | **Qwen2.5-7B-Instruct** (GGUF Q4_K_M, ca. 4,7 GB) | Ausgewogen für die meisten Rechner (8–16 GB RAM) | 100 % lokal |
| **Offline (Qualität)** | **TranslateGemma-12B-IT** (GGUF Q4_K_M, ca. 6,8 GB) | Spezialisiert auf Übersetzung; empfohlen ab 16 GB RAM + GPU | 100 % lokal |
| **Offline (Kompakt)** | **TranslateGemma-4B-IT** (GGUF Q4_K_M, ca. 2,3 GB) | Ideal für Rechner mit < 8 GB RAM | 100 % lokal |
| **Online-Notnagel** *(optional)* | **Mistral-API** (`mistral-small-latest`, Backoff/Retries) + optional **Mistral OCR 4.1** | Nur nach bewusstem Einschalten + eigenem API-Schlüssel (`MISTRAL_API_KEY` oder Einstellungen) | Buchtext (bzw. Scan-Seiten) wird an `api.mistral.ai` gesendet |

Der Online-Betrieb wird **niemals** automatisch aktiviert. Auch die Update-Prüfung (**„Update …“**) kontaktiert GitHub ausschließlich auf ausdrücklichen Klick.

---

## Kommandozeile (CLI)

Alle Kernfunktionen stehen auch auf der Kommandozeile bereit:

```bash
# Offline-Modell verwalten
python -m gideons_uebersetzer modell laden
python -m gideons_uebersetzer modell info
python -m gideons_uebersetzer modell loeschen

# Ein oder mehrere Dokumente übersetzen (oder ohne Argumente gespeicherte queue.json abarbeiten)
python -m gideons_uebersetzer uebersetzen buch.pdf
python -m gideons_uebersetzer uebersetzen a.pdf b.epub c.docx --out ./fertig
python -m gideons_uebersetzer uebersetzen

# Mit Ausgangs-/Zielsprache, Stil-Profil, zweisprachigem EPUB, Lern-Features, TTS oder Retry
python -m gideons_uebersetzer uebersetzen roman.epub --source-lang fr --target-lang de --style literary --bilingual
python -m gideons_uebersetzer uebersetzen buch.pdf --summaries --export-vocab vokabeln.csv --tts
python -m gideons_uebersetzer uebersetzen buch.pdf --retry-failed

# Begriffs-Recherche & EPUB ohne Neu-Übersetzung aus Cache neu bauen
python -m gideons_uebersetzer recherche "gaslighting" --context "She felt he was gaslighting her."
python -m gideons_uebersetzer rebuild buch.pdf

# Online-Notnagel (nur mit bewusstem --online; API-Schlüssel via --api-key, settings.json oder MISTRAL_API_KEY)
python -m gideons_uebersetzer uebersetzen buch.pdf --tool api --online --api-key ...
python -m gideons_uebersetzer uebersetzen buch.pdf --target-lang en     # Zielsprache wählen (Standard: Deutsch)

# Mistral-API-Verbindung testen (Schlüssel, Erreichbarkeit, Modell – ohne Buchtext;
# in der GUI: Einstellungen → Übersetzungs-Modus → „Verbindung testen …“)
python -m gideons_uebersetzer verbindung testen
python -m gideons_uebersetzer verbindung testen --api-key ... --api-model mistral-large-latest

# Diagnose-Report (ohne API-Schlüssel / Buchinhalte) & manuelles Update
python -m gideons_uebersetzer report
python -m gideons_uebersetzer update --check
python -m gideons_uebersetzer update

# GUI starten
python -m gideons_uebersetzer.app
```

---

## Entwicklung & Paketierung

```bash
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt   # Windows
.venv/Scripts/python -m pytest                  # Tests
```

### Windows-Installer bauen

Lokal in einem Schritt über `packaging\build-windows.bat` oder manuell:
1. CPU-Build von `llama-cpp-python` (`>=0.3.30,<0.3.36`, AVX2; Windows-Release ohne native Runner-Optimierung) aus `requirements.txt` verwenden (CUDA-Builds laden auf Rechnern ohne NVIDIA-Treiber nicht).
2. `pyinstaller packaging/gideons_uebersetzer.spec --distpath packaging/dist` → Onedir-Ordner `packaging\dist\Gideons-Uebersetzer\`
3. `python packaging/check_bundle.py packaging/dist/Gideons-Uebersetzer` prüft `llama.dll`, `python312.dll`, VC-Runtime-DLLs und GUI-Assets.
4. Inno Setup 6 mit `packaging/installer.iss` kompilieren → `packaging\dist\Tolino-Uebersetzer-Setup-<Version>.exe`.

**Automatischer Release (CI):** [`.github/workflows/build-windows.yml`](.github/workflows/build-windows.yml) baut bei jedem Push auf `main` auf `windows-latest` den Installer. Sobald [`CHANGELOG.md`](CHANGELOG.md) oben einen neuen Abschnitt `## vX.Y.Z – JJJJ-MM-TT` enthält, der noch nicht als Release existiert, taggt und veröffentlicht der `auto-release`-Job die Version automatisch samt Release Notes.

Die Abnahme-Checkliste für einen frischen Windows-11-Rechner liegt in [`docs/TEST-WINDOWS.md`](docs/TEST-WINDOWS.md).

### macOS & Linux
CI baut zusätzlich Pakete für **macOS** (arm64) und **Linux** (x86_64): [`.github/workflows/build-macos-linux.yml`](.github/workflows/build-macos-linux.yml) – PyInstaller-Onedir-App-Ordner als Job-Artefakt (`Gideons-Uebersetzer-macos` / `Gideons-Uebersetzer-linux`, Spec: `packaging/gideons_uebersetzer_posix.spec`). Offizielle Releases mit Installer bleiben vorerst Windows; macOS-Signing/Notarization und Linux-AppImage sind als Ausbau geplant. Lokal: `pip install -r requirements.txt pyinstaller` und `pyinstaller packaging/gideons_uebersetzer_posix.spec --distpath packaging/dist`.

---

## Projektstruktur

```text
src/gideons_uebersetzer/
  assets/             # Gebündelte GUI-Grafiken (App-Emblem, Empty-Dropzone, Wizard-Banner)
  app.py              # Einstiegspunkt GUI (--version & --probe-llama Fast-Path)
  main_window.py      # Hauptfenster (3-Schritte-Bedienung), Einstellungen (3 Reiter), Zusammenfassung
  wizard.py           # Erststart-Assistent (Offline zuerst)
  postedit.py         # Post-Editing-Dialog & nicht-blockierende KI-Begriffsrecherche
  theme.py            # „Cozy Literary Atelier“ saisonales Design (QSS, Asset-Loader & App-Icon)
  intelligence.py     # Spracherkennung (DE/EN/FR/ES/IT), Auto-Glossar, Hardware-Empfehlung, Glossar-Filter
  pipeline.py         # Ablaufsteuerung (Kontext, Retries, Stil-Profile, Kapitelüberschriften, Zusammenfassungen, Cache)
  document_reader.py  # Einheitlicher Import für PDF, EPUB und DOCX (inkl. deutscher Word-Überschriften)
  pdf_reader.py       # PyMuPDF (>=2.2): Text, Kapitel-Heuristik, Kopf-/Fußzeilen- & Silbentrennungs-Bereinigung
  ocr_reader.py       # Lokales OCR (RapidOCR/ONNX) für gescannte PDFs
  mistral_ocr.py      # Optionales Mistral OCR 4.1 im Online-Betrieb (inkl. Header/Footer-Trennung)
  translator_base.py  # Satzgrenzen-Chunking, Stil-Prompts, Bereinigung (<think>), mehrsprachige Qualitätsprüfung
  translator_local.py # Lokales llama.cpp (GGUF, CUDA/CPU, Subprozess-AVX2-Probe)
  translator_api.py   # Mistral-API (UTF-8-SSE-Streaming, Backoff/Retries, Verbindungstest, Zeichenzählung)
  epub_builder.py     # EPUB 3 für den Tolino (einsprachig & zweisprachig, nav + NCX, Spine inkl. Titelseite, Deckbild)
  cover.py            # Cover aus der Quelle übernehmen oder offline aus Titel & Autor generieren
  epub_check.py       # EPUB-Strukturprüfung ohne Java + optional epubcheck
  vocab_export.py     # Anki-Vokabelexport (UTF-8-BOM CSV)
  tts.py              # Optionale lokale Hörbuch-Ausgabe via Piper-TTS (>=1.9 & Legacy, WAV + M3U)
  cache.py            # Atomarer JSON-Zwischenspeicher (inkl. Zielsprache, Kapitelüberschriften, Zusammenfassungen)
  queue_store.py      # Persistente Dokument-Warteschlange (queue.json)
  model_manager.py    # Modell-Download mit Fortschritt/Fortsetzen/Löschen
  settings.py         # Persistierte Einstellungen (settings.json, POSIX 0600)
  report.py           # Datenschutzfreundlicher Diagnose-Report (Markdown + JSON)
  updater.py          # Manuelle GitHub-Release-Prüfung, SHA-256-Verifizierung & Installer-Download
  cli.py              # Kommandozeilen-Interface
packaging/            # PyInstaller-Specs (Win/POSIX), Inno-Setup-Skript, Asset-Generator, Bundle-Check
tests/                # pytest-Testsuite (Backend, Packaging & GUI-Smoke-Tests)
```

---

## Ideen & Vorschläge für weitere Features und Optimierungen

Hier sind die nächsten sinnvollen Ausbaustufen (siehe auch [`docs/ROADMAP.md`](docs/ROADMAP.md)):

### 1. Bedienung & E-Reader-Workflow
- **Direkt-Export auf den Tolino:** Automatische Erkennung eines per USB angeschlossenen Tolino-Readers (Laufwerk mit `Books/`-Ordner) und Ein-Klick-Knopf *„Auf Tolino kopieren“* im Abschluss-Dialog.
- **Echte Pause / Weiter zwischen zwei Abschnitten:** Übersetzung kurz pausieren (z. B. um Rechenleistung freizugeben) und ohne Neustart nahtlos fortsetzen.
- **Vorab-Zeitschätzung pro Dokument:** Nach dem Hinzufügen zeigt die Warteschlange nicht nur die Dateigröße, sondern auf Basis der Hardware (CPU/GPU) und Wortzahl eine grobe geschätzte Dauer pro Buch an.
- **Integrierte EPUB-Kurzansicht:** Nach Abschluss das erste Kapitel und das Inhaltsverzeichnis direkt in einem Vorschau-Dialog prüfen, bevor die Datei auf den Reader wandert.
- **Auto-Glossar vorab im Editor bearbeiten:** Gefundene Eigennamen vor dem Start in einer kleinen Tabelle anzeigen, anpassen oder als `.txt`-Glossar speichern.

### 2. Leistung & Technik
- **Vulkan- / DirectML-GPU-Beschleunigung zusätzlich zu CUDA:** Damit auch AMD- und Intel-Grafikkarten unter Windows von deutlicher Beschleunigung profitieren (aktuell greift GPU-Offload nur bei NVIDIA/CUDA).
- **RapidOCR 3.x Migration:** Wechsel vom wartungsarmen `rapidocr-onnxruntime` auf das moderne `rapidocr` 3.x (PP-OCRv4/v5) nach sorgfältiger PyInstaller-Offline-Validierung.
- **Parallele Anfragen im Online-Notnagel:** Bei Nutzung der Mistral-API optional 2–3 Abschnitte parallel übersetzen (unter Beibehaltung der Reihenfolge und Rate-Limit-Backoff), um Bücher in wenigen Minuten fertigzustellen.
- **Fußnoten- & Tabellen-Erhaltung:** Fußnoten in PDFs/EPUBs sauber als klickbare EPUB-Endnoten statt mitten im Fließtext ablegen.
