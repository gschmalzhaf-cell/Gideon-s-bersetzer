"""Online-Notnagel: Übersetzung über die Mistral-API (nur nach bewusstem Einschalten).

WICHTIG (Privatsphäre): In diesem Modus wird der Buchtext an Mistral übertragen.
Er wird niemals automatisch aktiviert.
"""

from __future__ import annotations

import json
import random
import time
from dataclasses import dataclass
from typing import Callable
from urllib.parse import urlsplit, urlunsplit

import requests

from .translator_base import CancelledError, content_to_str

CONNECT_TIMEOUT = 15
READ_TIMEOUT = 180
RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}
DEFAULT_MAX_RETRIES = 3
DEFAULT_BACKOFF_BASE = 1.0
MAX_BACKOFF_SECONDS = 30.0


def _parse_retry_after(headers) -> float | None:
    """Liest einen numerischen Retry-After-Header (Sekunden), gedeckelt auf MAX_BACKOFF_SECONDS."""
    if not headers or not hasattr(headers, "get"):
        return None
    raw = headers.get("Retry-After") or headers.get("retry-after")
    if not raw:
        return None
    try:
        val = float(str(raw).strip())
    except ValueError:
        return None
    if val < 0:
        return None
    return min(val, MAX_BACKOFF_SECONDS)


def _retry_delay(attempt: int, backoff_base: float, headers=None) -> float:
    """Berechnet Wartezeit mit Retry-After-Vorrang, sonst Exponential Backoff + Jitter."""
    retry_after = _parse_retry_after(headers)
    if retry_after is not None:
        return retry_after
    if backoff_base <= 0:
        return 0.0
    base = min(MAX_BACKOFF_SECONDS, backoff_base * (2 ** attempt))
    jitter = random.uniform(0.0, base * 0.25)
    return min(MAX_BACKOFF_SECONDS, base + jitter)


def _sleep_cancelable(delay: float, cancel_event) -> None:
    if cancel_event is not None and cancel_event.is_set():
        raise CancelledError("Übersetzung abgebrochen.")
    if delay <= 0:
        return
    if cancel_event is not None:
        if cancel_event.wait(delay):
            raise CancelledError("Übersetzung abgebrochen.")
    else:
        time.sleep(delay)


class ApiError(Exception):
    """API-Fehler mit deutscher, anzeigbarer Meldung."""


class ApiTranslator:
    def __init__(
        self,
        api_key: str,
        model: str,
        endpoint: str,
        temperature: float = 0.3,
        max_retries: int = DEFAULT_MAX_RETRIES,
        backoff_base: float = DEFAULT_BACKOFF_BASE,
    ):
        if not api_key:
            raise ApiError(
                "Es ist kein API-Schlüssel eingetragen. Bitte in den Einstellungen "
                "einen Mistral-API-Schlüssel hinterlegen oder den Offline-Modus verwenden."
            )
        self.api_key = api_key
        self.model = model
        self.endpoint = endpoint
        self.temperature = temperature
        self.max_retries = max(0, int(max_retries))
        self.backoff_base = float(backoff_base)

    def translate_stream(
        self,
        messages: list[dict],
        temperature: float | None = None,
        on_token: Callable[[str], None] | None = None,
        cancel_event=None,
    ) -> tuple[str, int]:
        """Übersetzt per Streaming und liefert (fertiger Text, gesendete Zeichen).

        Die Zeichenzahl ermöglicht eine nachvollziehbare Kostenschätzung.
        Transiente Fehler (HTTP 429, 500, 502, 503, 504 und Verbindungsfehler) werden
        mit Exponential Backoff (+ Jitter / Retry-After) bis zu max_retries Mal wiederholt;
        Client-Fehler (400/401/422) schlagen sofort fehl.
        """
        # content kann laut API-Schema string ODER Liste von Content-Chunks sein
        chars_sent = sum(len(content_to_str(m.get("content", ""))) for m in messages)
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature if temperature is None else temperature,
            "stream": True,
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        }
        response = None
        for attempt in range(self.max_retries + 1):
            if cancel_event is not None and cancel_event.is_set():
                raise CancelledError("Übersetzung abgebrochen.")
            try:
                response = requests.post(
                    self.endpoint,
                    json=payload,
                    headers=headers,
                    stream=True,
                    timeout=(CONNECT_TIMEOUT, READ_TIMEOUT),
                )
            except requests.Timeout as exc:
                if attempt < self.max_retries:
                    _sleep_cancelable(_retry_delay(attempt, self.backoff_base), cancel_event)
                    continue
                raise ApiError("Zeitüberschreitung bei der Verbindung zu Mistral. Bitte erneut versuchen.") from exc
            except requests.RequestException as exc:
                if attempt < self.max_retries:
                    _sleep_cancelable(_retry_delay(attempt, self.backoff_base), cancel_event)
                    continue
                raise ApiError(f"Die Mistral-API ist nicht erreichbar: {exc}") from exc

            if response.status_code == 200:
                break

            status = response.status_code
            resp_headers = getattr(response, "headers", None)
            if status in RETRYABLE_STATUS_CODES and attempt < self.max_retries:
                response.close()
                _sleep_cancelable(_retry_delay(attempt, self.backoff_base, resp_headers), cancel_event)
                continue

            detail = ""
            try:
                detail = response.json().get("message", "") or response.text[:200]
            except ValueError:
                detail = response.text[:200]
            if status == 401:
                msg = "Der API-Schlüssel wurde von Mistral abgelehnt (HTTP 401). Bitte Schlüssel prüfen."
            elif status == 429:
                msg = "Zu viele Anfragen bei Mistral (HTTP 429). Bitte kurz warten und erneut versuchen."
            elif status >= 500:
                msg = f"Mistral-Serverproblem (HTTP {status}). Bitte später erneut versuchen."
            else:
                msg = f"API-Fehler (HTTP {status}): {detail}"
            response.close()
            raise ApiError(msg)

        # SSE ist immer UTF-8; requests fällt sonst ohne charset-Header auf ISO-8859-1 zurück (Umlaut-Mojibake).
        try:
            response.encoding = "utf-8"
        except Exception:
            pass

        parts: list[str] = []
        try:
            for raw_line in response.iter_lines(decode_unicode=True):
                if cancel_event is not None and cancel_event.is_set():
                    raise CancelledError("Übersetzung abgebrochen.")
                if not raw_line:
                    continue
                line = raw_line.strip()
                if not line.startswith("data:"):
                    continue
                data = line[len("data:"):].strip()
                if data == "[DONE]":
                    break
                try:
                    event = json.loads(data)
                except ValueError:
                    continue
                choices = event.get("choices") or []
                if not choices:
                    continue
                delta = choices[0].get("delta", {})
                # Mistral liefert delta.content als string ODER als Liste von
                # Content-Chunks (Text/Referenz/Thinking) – nur Text uebernehmen,
                # sonst wuerde "".join(parts) mit TypeError fehlschlagen.
                text = content_to_str(delta.get("content"))
                if text:
                    parts.append(text)
                    if on_token is not None:
                        on_token(text)
        except requests.Timeout as exc:
            raise ApiError("Zeitüberschreitung während der Übertragung von Mistral.") from exc
        except requests.RequestException as exc:
            raise ApiError(f"Die Verbindung zu Mistral wurde unterbrochen: {exc}") from exc
        finally:
            response.close()

        return "".join(parts).strip(), chars_sent

    def translate(self, messages: list[dict], cancel_event=None) -> tuple[str, int]:
        return self.translate_stream(messages, on_token=None, cancel_event=cancel_event)


@dataclass
class ConnectionCheck:
    """Ergebnis eines Verbindungs-Tests zur Mistral-API (deutsche, anzeigbare Meldung)."""

    ok: bool
    message: str
    details: str = ""


def models_endpoint_for(endpoint: str) -> str:
    """Leitet aus dem Chat-Completions-Endpoint die URL von GET /v1/models ab."""
    parts = urlsplit(endpoint)
    path = (parts.path or "/").rstrip("/") or "/"
    if path.endswith("/chat/completions"):
        path = path[: -len("/chat/completions")]
    if not path.endswith("/v1"):
        path = path.rstrip("/") + "/v1"
    return urlunsplit((parts.scheme, parts.netloc, path + "/models", "", ""))


def check_connection(
    api_key: str,
    model: str,
    endpoint: str,
    connect_timeout: int = CONNECT_TIMEOUT,
    read_timeout: int = 60,
) -> ConnectionCheck:
    """Prüft die Mistral-API-Verbindung, ohne Buchtext zu übertragen.

    1. GET /v1/models – prüft Erreichbarkeit + API-Schlüssel (HTTP 401 = ungültiger Schlüssel).
    2. Mini-Chat-Testaufruf mit dem konfigurierten Modell (max_tokens=8) – prüft, ob das
       Modell mit diesem Schlüssel nutzbar ist.

    Liefert ein ConnectionCheck mit deutscher, anzeigbarer Meldung.
    """
    if not api_key:
        return ConnectionCheck(
            False,
            "Es ist kein API-Schl\u00fcssel eingetragen.",
            "Schl\u00fcssel in den Einstellungen (bzw. CLI --api-key) hinterlegen \u2013 siehe console.mistral.ai/api-keys.",
        )
    headers = {"Authorization": f"Bearer {api_key}"}
    models_url = models_endpoint_for(endpoint)

    # Schritt 1: Modell-Liste (leichtgewichtig, kein Chat)
    try:
        resp = requests.get(models_url, headers=headers, timeout=(connect_timeout, read_timeout))
    except requests.Timeout:
        return ConnectionCheck(False, f"Zeit\u00fcberschreitung bei der Verbindung zu {models_url}.", f"Endpoint: {endpoint}")
    except requests.RequestException as exc:
        return ConnectionCheck(False, f"Die Mistral-API ist nicht erreichbar: {exc}", f"Endpoint: {endpoint}")
    if resp.status_code == 401:
        return ConnectionCheck(
            False,
            "Der API-Schl\u00fcssel wurde abgelehnt (HTTP 401).",
            "Schl\u00fcssel in console.mistral.ai/api-keys pr\u00fcfen (gel\u00f6scht, abgelaufen, falscher Workspace?).",
        )
    if resp.status_code == 429:
        return ConnectionCheck(False, "Zu viele Anfragen bei Mistral (HTTP 429) \u2013 bitte kurz warten und erneut versuchen.", "")
    if resp.status_code != 200:
        return ConnectionCheck(False, f"Modell-Liste antwortet mit HTTP {resp.status_code}.", resp.text[:200])
    try:
        model_ids = sorted(
            str(m.get("id", "")) for m in (resp.json().get("data") or []) if isinstance(m, dict) and m.get("id")
        )
    except ValueError:
        model_ids = []

    # Schritt 2: Mini-Chat mit dem konfigurierten Modell
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": "Antworte ausschlie\u00dflich mit: OK"}],
        "max_tokens": 8,
        "temperature": 0.0,
        "stream": False,
    }
    try:
        resp2 = requests.post(
            endpoint,
            json=payload,
            headers={**headers, "Content-Type": "application/json"},
            timeout=(connect_timeout, read_timeout),
        )
    except requests.Timeout:
        return ConnectionCheck(False, f"Zeit\u00fcberschreitung beim Testaufruf an {endpoint}.", "")
    except requests.RequestException as exc:
        return ConnectionCheck(False, f"Der Testaufruf ist fehlgeschlagen: {exc}", f"Endpoint: {endpoint}")
    if resp2.status_code == 401:
        return ConnectionCheck(
            False, "Der API-Schl\u00fcssel wurde beim Testaufruf abgelehnt (HTTP 401).",
            "Schl\u00fcssel in console.mistral.ai/api-keys pr\u00fcfen.",
        )
    if resp2.status_code != 200:
        try:
            detail = resp2.json().get("message", "") or resp2.text[:200]
        except ValueError:
            detail = resp2.text[:200]
        if model_ids and model not in model_ids:
            avail = ", ".join(model_ids[:10]) + (" \u2026" if len(model_ids) > 10 else "")
            return ConnectionCheck(
                False,
                f"Modell \u201e{model}\u201c ist mit diesem Schl\u00fcssel nicht verf\u00fcgbar (HTTP {resp2.status_code}).",
                f"Verf\u00fcgbare Modelle: {avail}",
            )
        return ConnectionCheck(False, f"Testaufruf fehlgeschlagen (HTTP {resp2.status_code}).", detail)
    try:
        data = resp2.json()
        msg = (data.get("choices") or [{}])[0].get("message", {})
        answer = content_to_str(msg.get("content")).strip() or "OK"
        usage = data.get("usage") or {}
        prompt_tokens = usage.get("prompt_tokens")
    except (ValueError, IndexError, AttributeError):
        answer, prompt_tokens = "OK", None
    details = f"{len(model_ids)} Modelle verf\u00fcgbar"
    if prompt_tokens is not None:
        details += f" \u00b7 Testaufruf: {prompt_tokens} Prompt-Tokens"
    return ConnectionCheck(True, f"Verbindung OK \u2013 Modell \u201e{model}\u201c antwortet (\u201e{answer}\u201c).", details)
