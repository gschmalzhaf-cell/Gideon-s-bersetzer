Gideon's Übersetzer – Kurzanleitung (deutsch)
=============================================

Was macht die App?
------------------
Gideon's Übersetzer liest Bücher und Dokumente (PDF, EPUB, DOCX) in Deutsch,
Englisch, Französisch, Spanisch und Italienisch (mit automatischer Spracherkennung),
übersetzt sie vollständig lokal in Ihre gewünschte Zielsprache (Standard: Deutsch)
und erzeugt daraus eine fertige EPUB-3-Datei (einsprachig oder zweisprachig)
für Ihren Tolino-E-Book-Reader.

Erster Start & Bedienung in 3 Schritten
---------------------------------------
1. Doppelklick auf „Gideon's Übersetzer“.
2. Beim ersten Start führt Sie der Assistent durch die Einrichtung. Der OFFLINE-Weg
   ist vorausgewählt (empfohlen): Klicken Sie auf „Weiter“ und auf „Modell jetzt laden“.
   Das Sprachmodell (Standard: Qwen2.5-7B-Instruct, ca. 4,7 GB) wird einmalig von
   Hugging Face geladen – danach läuft alles lokal ohne Internet und ohne API-Schlüssel.
3. Im Hauptfenster folgt alles einer klaren 3-Schritte-Struktur:
   • Schritt 1 (Dokumente auswählen): Ein oder mehrere Bücher (PDF, EPUB, DOCX) per
     Drag & Drop in die Warteschlange ziehen oder über „+ Dokumente hinzufügen …“ wählen.
     Die Warteschlange bleibt über Neustarts erhalten und lässt sich per Ziehen sortieren.
   • Schritt 2 (Ausgabe & Modus): Zielordner prüfen (direkt per „Ordner öffnen“
     einsehbar), optional ein eigenes Glossar angeben.
   • Schritt 3 (Übersetzung & Live-Einblick): „Übersetzen starten“ klicken. Unten
     sehen Sie in zwei Reitern die „Live-Textprobe“ des aktuellen Abschnitts sowie
     „Protokoll & Details“; nach Abschluss stehen „Nachbearbeiten …“ (inkl. KI-Recherche)
     und „Vokabeln exportieren …“ (Anki-CSV) bereit.

Kuscheliges Design
------------------
Die Oberfläche und der Installer passen sich im Modus „Automatisch – kuschelig-saisonal“
der Jahreszeit an (Herbst, Winter, Frühling, Sommer). In den Einstellungen können Sie
auch fest „Hell“ oder „Dunkel (kuschelig)“ wählen.

Online-Notnagel (optional)
--------------------------
Im Assistenten oder unter „Einstellungen … → Allgemein & Modus“ können Sie bewusst
auf die Mistral-API umstellen, Ihren API-Schlüssel eintragen und die Verbindung vorab
per „Verbindung testen …“ prüfen (ohne Buchtext).
ACHTUNG: Im aktiven Online-Betrieb wird der Buchtext an Mistral (api.mistral.ai) übertragen.
Ohne eingeschalteten Online-Betrieb verlässt kein Buchinhalt Ihr Gerät.

Einstellungen (3 Reiter)
------------------------
• Allgemein & Modus: Design (saisonal / hell / dunkel), Ausgangs- und Zielsprache
  (DE/EN/FR/ES/IT), Zielordner, Glossar-Datei, Warteschlangen-Verhalten, Werkzeug
  (Offline / Mistral-API), Online-Schutz und Verbindungstest.
• Offline-Modell: Auswahl zwischen Qwen2.5-7B-Instruct (empfohlen, 4,7 GB),
  TranslateGemma-12B-IT (6,8 GB) und TranslateGemma-4B-IT (2,3 GB) inkl. Hardware-Tipp,
  Speicherstatus, Modell laden/löschen sowie Erststart-Assistent.
• Qualität & OCR: Stil-Profil (Roman / Sachbuch / Fachbuch), Auto-Glossar, zweisprachiges
  EPUB mit automatisch übernommenem oder offline generiertem Deckbild,
  Kapitel-Zusammenfassungen, optionales Hörbuch (lokale Piper-TTS inkl. Stimme &
  Tempo), Temperatur, Abschnittsgröße sowie OCR für gescannte PDF-Seiten (Standard:
  lokal per RapidOCR; optional Mistral OCR im Online-Betrieb).

Unterbrechen, Fortsetzen & Nachbearbeiten
-----------------------------------------
Sie können jederzeit abbrechen oder das Fenster nach Rückfrage sicher schließen. Beim
erneuten Start derselben Datei bietet die App an, aus dem Zwischenspeicher fortzusetzen.
Über „Nachbearbeiten …“ lassen sich übersetzte Abschnitte prüfen, Begriffe recherchieren
und das EPUB ohne Neu-Übersetzung erneut erzeugen.

Deinstallieren
--------------
Über „Apps & Features“ in Windows. Dabei bleiben das heruntergeladene Modell und
die Einstellungen unter %LOCALAPPDATA%\Tolino-Uebersetzer erhalten.

