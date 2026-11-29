"""Vokabel-Export (Anki-kompatibles CSV) aus Buch + Glossar.

Eine Zeile pro Begriff: term, translation, context (Originalsatz mit dem Begriff),
chapter. UTF-8 mit BOM (utf-8-sig), damit Anki/Excel die Umlaute korrekt erkennen.
"""

from __future__ import annotations

import csv
import re
from pathlib import Path

from .pdf_reader import PdfBook

MAX_CONTEXT_CHARS = 200


def _context_for(term: str, book: PdfBook) -> tuple[str, int]:
    """Erster Absatz, der den Begriff enthält -> (Kontext, Kapitel-Index)."""
    t_low = term.lower()
    for ci, chapter in enumerate(book.chapters):
        for para in chapter.paragraphs:
            if re.search(rf"(?<!\w){re.escape(t_low)}(?!\w)", para.text.lower()):
                ctx = para.text.strip().replace("\n", " ")
                if len(ctx) > MAX_CONTEXT_CHARS:
                    ctx = ctx[: MAX_CONTEXT_CHARS - 1] + "…"
                return ctx, ci
    return "", -1


def collect_vocab_rows(
    book: PdfBook,
    glossary: list[tuple[str, str]],
    translations: dict[int, str | None] | None = None,
) -> list[dict]:
    """Sammelt Vokabel-Zeilen aus dem Glossar (Nutzer + Auto-Glossar).

    translations ist optional und bleibt ungenutzt, falls später markierte
    Stellen aus dem EPUB einfließen sollen – aktuell genügt das Glossar.
    """
    rows: list[dict] = []
    seen: set[str] = set()
    for term, translation in glossary:
        key = term.lower()
        if not term or key in seen:
            continue
        seen.add(key)
        ctx, chapter_idx = _context_for(term, book)
        rows.append(
            {
                "term": term,
                "translation": translation,
                "context": ctx,
                "chapter": (chapter_idx + 1) if chapter_idx >= 0 else "",
            }
        )
    rows.sort(key=lambda r: (str(r["chapter"]), r["term"].lower()))
    return rows


def write_vocab_csv(rows: list[dict], path: str | Path) -> Path:
    """Schreibt die Vokabeln als CSV (utf-8-sig, Header: term,translation,context,chapter)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=["term", "translation", "context", "chapter"])
        writer.writeheader()
        writer.writerows(rows)
    return path
