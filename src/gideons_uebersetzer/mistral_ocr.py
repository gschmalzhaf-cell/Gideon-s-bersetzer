"""OCR für gescannte PDF-Seiten über die Mistral-OCR-API (opt-in, nur Online-Betrieb).

WICHTIG (Privatsphäre): In diesem Modus werden die Bilder der gescannten Seiten an
Mistral (api.mistral.ai) übertragen. Text-Seiten des PDF werden nicht gesendet.
Nur aktiv, wenn der Online-Betrieb bewusst eingeschaltet ist UND das OCR-Backend
"mistral" gewählt wurde (Einstellungen/CLI); Standard bleibt lokales RapidOCR.
"""

from __future__ import annotations

import base64

import pymupdf
import requests

from .translator_api import (
    DEFAULT_BACKOFF_BASE,
    DEFAULT_MAX_RETRIES,
    RETRYABLE_STATUS_CODES,
    _retry_delay,
    _sleep_cancelable,
)
from .translator_base import CancelledError

OCR_MODEL = "mistral-ocr-latest"
OCR_ENDPOINT = "https://api.mistral.ai/v1/ocr"
OCR_DPI = 300
CONNECT_TIMEOUT = 15
READ_TIMEOUT = 300


class MistralOcrError(Exception):
    """OCR-API-Fehler mit deutscher, anzeigbarer Meldung."""


def markdown_to_blocks(markdown: str) -> list[tuple[str, bool]]:
    """Wandelt Mistral-OCR-Markdown in (Text, ist_ueberschrift)-Blöcke um.

    Zeilen mit führendem '#' werden als Kapitelüberschriften markiert, Leerzeilen
    trennen Absätze; harte Zeilenumbrüche innerhalb eines Absatzes werden zu
    Leerzeichen (Mistral liefert oft umgebrochene Zeilen).
    """
    blocks: list[tuple[str, bool]] = []
    paragraph: list[str] = []

    def flush() -> None:
        text = " ".join(paragraph).strip()
        if text:
            blocks.append((text, False))
        paragraph.clear()

    for raw in markdown.splitlines():
        line = raw.strip()
        if not line:
            flush()
            continue
        if line.startswith("#"):
            flush()
            title = line.lstrip("#").strip()
            if title:
                blocks.append((title, True))
            continue
        if line.startswith("!["):  # eingebettete Bilder/Tags überspringen
            continue
        paragraph.append(line)
    flush()
    return blocks


def ocr_page_markdown(
    page: "pymupdf.Page",
    api_key: str,
    endpoint: str = OCR_ENDPOINT,
    cancel_event=None,
    max_retries: int = DEFAULT_MAX_RETRIES,
    backoff_base: float = DEFAULT_BACKOFF_BASE,
) -> str:
    """Sendet das Seitenbild an die Mistral-OCR-API und liefert den Markdown-Text der Seite."""
    if not api_key:
        raise MistralOcrError("Für Mistral OCR wird ein API-Schlüssel benötigt (Einstellungen).")
    if cancel_event is not None and cancel_event.is_set():
        raise CancelledError("OCR abgebrochen.")
    zoom = OCR_DPI / 72.0
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom))
    b64 = base64.b64encode(pix.tobytes("png")).decode("ascii")
    payload = {
        "model": OCR_MODEL,
        "document": {"type": "image_url", "image_url": f"data:image/png;base64,{b64}"},
        "extract_header": True,
        "extract_footer": True,
        "include_image_base64": False,
    }
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    response = None
    retries = max(0, int(max_retries))
    for attempt in range(retries + 1):
        if cancel_event is not None and cancel_event.is_set():
            raise CancelledError("OCR abgebrochen.")
        try:
            response = requests.post(endpoint, json=payload, headers=headers, timeout=(CONNECT_TIMEOUT, READ_TIMEOUT))
        except requests.RequestException as exc:
            if attempt < retries:
                _sleep_cancelable(_retry_delay(attempt, backoff_base), cancel_event)
                continue
            raise MistralOcrError(f"Die Mistral-OCR-API ist nicht erreichbar: {exc}") from exc

        if response.status_code == 200:
            break

        status = response.status_code
        resp_headers = getattr(response, "headers", None)
        if status in RETRYABLE_STATUS_CODES and attempt < retries:
            if hasattr(response, "close"):
                response.close()
            _sleep_cancelable(_retry_delay(attempt, backoff_base, resp_headers), cancel_event)
            continue

        if status == 401:
            msg = "Der API-Schlüssel wurde von Mistral abgelehnt (HTTP 401). Bitte Schlüssel prüfen."
        elif status == 429:
            msg = "Zu viele Anfragen bei Mistral OCR (HTTP 429). Bitte kurz warten und erneut versuchen."
        else:
            msg = f"Mistral-OCR-Fehler (HTTP {status}): {response.text[:200]}"
        if hasattr(response, "close"):
            response.close()
        raise MistralOcrError(msg)

    try:
        data = response.json()
        pages = data.get("pages") or []
        markdown = pages[0].get("markdown", "") if pages else ""
    except ValueError as exc:
        raise MistralOcrError("Unerwartete Antwort der Mistral-OCR-API (kein JSON).") from exc
    finally:
        if response is not None and hasattr(response, "close"):
            response.close()
    if not markdown.strip():
        raise MistralOcrError("Mistral OCR hat auf dieser Seite keinen Text erkannt.")
    return markdown
