"""Update-Funktion: prüft GitHub-Releases auf eine neuere Version, lädt den Installer, startet ihn.

Manuell auslösbar (GUI-Knopf „Update …“ / CLI `update`) – es gibt KEINEN automatischen
Check beim Start, damit der Offline-Standard (kein Datenverkehr ohne bewusste Aktion)
ungetastet bleibt. Die Prüfung kontaktiert api.github.com, der Download lädt von
github.com; beides wird im UI-Text klar benannt.
"""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import requests

from . import __version__

GITHUB_REPO = "gschmalzhaf-cell/Gideon-s-bersetzer"
RELEASES_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
INSTALLER_ASSET_RE = re.compile(r"^Tolino-Uebersetzer-Setup-(\d+\.\d+\.\d+)\.exe$", re.IGNORECASE)
CONNECT_TIMEOUT = 10
READ_TIMEOUT = 120
CHUNK_BYTES = 1024 * 1024


class UpdateError(Exception):
    """Update-Fehler mit deutscher, anzeigbarer Meldung."""


class UpdateCancelled(Exception):
    """Der Anwender hat den Update-Download abgebrochen."""


def parse_version(v: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", v or "")
    return tuple(int(n) for n in nums) if nums else (0,)


def is_newer(remote: str, local: str) -> bool:
    return parse_version(remote) > parse_version(local)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(CHUNK_BYTES), b""):
            h.update(chunk)
    return h.hexdigest()


def latest_release() -> dict:
    """Liefert {'version', 'asset_name', 'asset_url', 'asset_digest'} der neuesten GitHub-Release."""
    try:
        resp = requests.get(RELEASES_API, headers={"Accept": "application/vnd.github+json"}, timeout=(CONNECT_TIMEOUT, 15))
    except requests.RequestException as exc:
        raise UpdateError(f"GitHub ist nicht erreichbar: {exc}") from exc
    if resp.status_code != 200:
        raise UpdateError(f"GitHub-API antwortet mit HTTP {resp.status_code}.")
    try:
        data = resp.json()
    except ValueError as exc:
        raise UpdateError("Unerwartete Antwort der GitHub-API (kein JSON).") from exc
    version = (data.get("tag_name") or "").lstrip("v")
    if not parse_version(version) or parse_version(version) == (0,):
        raise UpdateError("Die neueste Release trägt keinen Versions-Tag (vX.Y.Z).")
    best: tuple[tuple[int, ...], str, str, str] | None = None
    for asset in data.get("assets", []):
        m = INSTALLER_ASSET_RE.match(asset.get("name", ""))
        url = asset.get("browser_download_url") or ""
        digest = asset.get("digest") or ""
        if m and url:
            candidate = (parse_version(m.group(1)), asset["name"], url, digest)
            if best is None or candidate[0] > best[0]:
                best = candidate
    if best is None:
        raise UpdateError(f"Release v{version} enthält keinen Installer (Tolino-Uebersetzer-Setup-<Version>.exe).")
    result = {"version": version, "asset_name": best[1], "asset_url": best[2]}
    if best[3]:
        result["asset_digest"] = best[3]
    return result


def check_for_update() -> dict | None:
    """Liefert die Release-Dict, wenn eine neuere Version als die laufende existiert, sonst None."""
    rel = latest_release()
    if is_newer(rel["version"], __version__):
        return rel
    return None


def default_download_dir() -> Path:
    return Path(tempfile.gettempdir()) / "Tolino-Uebersetzer-Update"


def download_installer(
    url: str,
    dest_dir: Path,
    asset_name: str | None = None,
    progress_cb=None,
    cancel_event: threading.Event | None = None,
    expected_sha256: str = "",
) -> Path:
    """Lädt den Installer mit Fortschritt/Abbruch, Vollständigkeits- & optionaler SHA-256-Prüfung."""
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    name = asset_name or url.rsplit("/", 1)[-1] or "Tolino-Uebersetzer-Setup-update.exe"
    dest = dest_dir / name
    part = dest_dir / (name + ".part")
    if dest.is_file():
        return dest

    downloaded = part.stat().st_size if part.is_file() else 0
    user_agent = f"Gideons-Uebersetzer/{__version__}"
    headers = {"User-Agent": user_agent}
    if downloaded:
        headers["Range"] = f"bytes={downloaded}-"
    try:
        resp = requests.get(url, headers=headers, stream=True, timeout=(CONNECT_TIMEOUT, READ_TIMEOUT))
    except requests.RequestException as exc:
        raise UpdateError(f"Der Update-Download konnte nicht gestartet werden: {exc}") from exc
    if resp.status_code == 416 or (resp.status_code == 200 and downloaded > 0):
        resp.close()
        try:
            part.unlink()
        except OSError:
            pass
        downloaded = 0
        try:
            resp = requests.get(url, headers={"User-Agent": user_agent}, stream=True, timeout=(CONNECT_TIMEOUT, READ_TIMEOUT))
        except requests.RequestException as exc:
            raise UpdateError(f"Der Update-Download konnte nicht neu gestartet werden: {exc}") from exc
    if resp.status_code not in (200, 206):
        resp.close()
        raise UpdateError(f"GitHub hat den Download abgelehnt (HTTP {resp.status_code}).")
    mode = "ab" if (resp.status_code == 206 and downloaded > 0) else "wb"
    if mode == "wb":
        downloaded = 0
    content_length = int(resp.headers.get("Content-Length") or 0)
    total = (downloaded + content_length) if content_length > 0 else 0
    start = time.monotonic()
    last = start
    last_bytes = downloaded
    speed = 0.0
    try:
        with open(part, mode) as fh:
            for block in resp.iter_content(chunk_size=CHUNK_BYTES):
                if cancel_event is not None and cancel_event.is_set():
                    raise UpdateCancelled("Download abgebrochen.")
                if not block:
                    continue
                fh.write(block)
                downloaded += len(block)
                now = time.monotonic()
                if now - last >= 0.5:
                    instant = (downloaded - last_bytes) / (now - last)
                    speed = 0.7 * speed + 0.3 * instant if speed else instant
                    last, last_bytes = now, downloaded
                    if progress_cb is not None:
                        progress_cb(downloaded, total, speed)
    except requests.RequestException as exc:
        raise UpdateError(f"Der Update-Download wurde unterbrochen: {exc}") from exc
    finally:
        resp.close()

    if total > 0 and downloaded < total:
        raise UpdateError(
            "Der Update-Download war unvollständig. Bitte erneut starten – "
            "der Fortschritt wird automatisch fortgesetzt."
        )

    expected = (expected_sha256 or "").strip().lower()
    if expected.startswith("sha256:"):
        expected = expected[len("sha256:"):].strip()
    if expected:
        actual = _sha256_file(part).lower()
        if actual != expected:
            try:
                part.unlink()
            except OSError:
                pass
            raise UpdateError(
                "Die heruntergeladene Installer-Datei hat eine ungültige SHA-256-Prüfsumme "
                "und wurde verworfen. Bitte Download erneut versuchen."
            )

    os.replace(part, dest)
    if progress_cb is not None:
        progress_cb(downloaded, total, speed)
    return dest


def run_installer(installer_path: Path) -> None:
    """Startet den Inno-Setup-Installer (gleiche AppId → Upgrade der bestehenden Installation)."""
    path = str(installer_path)
    if sys.platform.startswith("win"):
        subprocess.Popen([path])
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])
