"""Persistente Warteschlange: queue.json im App-Datenverzeichnis.

Die GUI speichert ihre Dokumentliste hier, damit sie einen App-Neustart
überdauert; die CLI arbeitet ohne Argumente genau diese Warteschlange ab.
Status je Dokument: "pending" (offen), "done" (EPUB erfolgreich erzeugt),
"failed" (Fehler) – abgeleitet aus dem Lauf, nicht aus dem Chunk-Cache
(der wird nach erfolgreichem Export gelöscht).
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .settings import app_data_dir

STATUS_PENDING = "pending"
STATUS_DONE = "done"
STATUS_FAILED = "failed"
STATUSES = (STATUS_PENDING, STATUS_DONE, STATUS_FAILED)


@dataclass
class QueueEntry:
    path: str
    status: str = STATUS_PENDING

    def to_dict(self) -> dict:
        return {"path": self.path, "status": self.status}

    @classmethod
    def from_dict(cls, data: dict) -> "QueueEntry":
        status = data.get("status", STATUS_PENDING)
        if status not in STATUSES:
            status = STATUS_PENDING
        return cls(path=str(data.get("path", "")), status=status)


def queue_file() -> Path:
    """Pfad der persistierten Warteschlange (queue.json im App-Datenverzeichnis)."""
    return app_data_dir() / "queue.json"


def load_queue(path: Path | None = None) -> list[QueueEntry]:
    """Lädt die Warteschlange; bei fehlender/kaputter Datei leere Liste."""
    path = path or queue_file()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    entries_raw = data.get("entries", []) if isinstance(data, dict) else []
    if not isinstance(entries_raw, list):
        return []
    entries = [QueueEntry.from_dict(e) for e in entries_raw if isinstance(e, dict) and e.get("path")]
    return entries


def save_queue(entries: list[QueueEntry], path: Path | None = None) -> Path:
    """Speichert die Warteschlange atomar (eindeutige .tmp-Datei + Umbenennen)."""
    path = path or queue_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps({"entries": [e.to_dict() for e in entries]}, indent=2, ensure_ascii=False)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", delete=False
        ) as fh:
            tmp_path = Path(fh.name)
            fh.write(payload)
            fh.flush()
        os.replace(tmp_path, path)
        tmp_path = None
    finally:
        if tmp_path is not None:
            try:
                tmp_path.unlink()
            except OSError:
                pass
    return path


def _norm(p: str | Path) -> str:
    return str(Path(p).expanduser().resolve())


def add_paths(entries: list[QueueEntry], paths: list[str | Path]) -> list[QueueEntry]:
    """Hängt neue Pfade an (Duplikate nach resolved-Pfad werden übersprungen).

    Ein bereits vorhandener Pfad wird nicht erneut angehängt; bei Status "failed"
    wird er auf "pending" zurückgesetzt (erneuter Versuch nach Behebung).
    """
    known = {_norm(e.path) for e in entries}
    for p in paths:
        key = _norm(p)
        if key in known:
            for e in entries:
                if _norm(e.path) == key and e.status == STATUS_FAILED:
                    e.status = STATUS_PENDING
            continue
        # Original-String speichern (plattformsicher), Norm nur für den Vergleich
        entries.append(QueueEntry(path=str(p), status=STATUS_PENDING))
        known.add(key)
    return entries


def remove_paths(entries: list[QueueEntry], paths: list[str | Path]) -> list[QueueEntry]:
    """Entfernt Pfade aus der Warteschlange (nach resolved-Pfad)."""
    drop = {_norm(p) for p in paths}
    return [e for e in entries if _norm(e.path) not in drop]


def mark_status(entries: list[QueueEntry], path: str | Path, status: str) -> list[QueueEntry]:
    """Setzt den Status eines Eintrags (unbekannter Pfad wird angehängt)."""
    if status not in STATUSES:
        raise ValueError(f"unbekannter Status: {status}")
    key = _norm(path)
    for e in entries:
        if _norm(e.path) == key:
            e.status = status
            return entries
    entries.append(QueueEntry(path=str(path), status=status))
    return entries


def paths_of(entries: list[QueueEntry], only_pending: bool = False) -> list[Path]:
    """Pfade der Warteschlange in Reihenfolge; only_pending filtert auf offene Einträge."""
    out = []
    for e in entries:
        if only_pending and e.status != STATUS_PENDING:
            continue
        out.append(Path(e.path))
    return out


def counts(entries: list[QueueEntry]) -> dict[str, int]:
    """Anzahl je Status, z. B. {'pending': 2, 'done': 1, 'failed': 0}."""
    c = {s: 0 for s in STATUSES}
    for e in entries:
        c[e.status] = c.get(e.status, 0) + 1
    return c
