"""Deckbilder für EPUB-Exporte: vorhandene Bilder übernehmen, fehlende lokal erzeugen."""

from __future__ import annotations

import hashlib
import html
import io
import posixpath
import zipfile
from pathlib import Path
from urllib.parse import unquote
from xml.etree import ElementTree as ET

import pymupdf

_COVER_WIDTH = 600
_COVER_HEIGHT = 900
_PALETTES = (
    ("#243b53", "#f0f4f8", "#d9a441"),
    ("#5b3a29", "#fff4e6", "#d98e4a"),
    ("#263f35", "#f1f7f2", "#c9a227"),
    ("#3d2c4f", "#f7f1fa", "#d6a4c8"),
    ("#153f4a", "#edf8fa", "#65b8c4"),
)


def _png_bytes(image: bytes) -> bytes | None:
    if not image:
        return None
    if image.startswith(b"\x89PNG\r\n\x1a\n"):
        return image
    try:
        pix = pymupdf.Pixmap(io.BytesIO(image))
        if pix.alpha:
            pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
        return pix.tobytes("png")
    except Exception:
        try:
            with pymupdf.open(stream=image, filetype="svg") as document:
                return document[0].get_pixmap(alpha=False).tobytes("png")
        except Exception:
            return None


def _epub_cover_from_package(path: Path) -> bytes | None:
    try:
        import ebooklib
        from ebooklib import epub

        book = epub.read_epub(str(path))
        covers = [item for item in book.get_items() if item.get_type() == ebooklib.ITEM_COVER]
        if covers:
            converted = _png_bytes(covers[0].get_content())
            if converted:
                return converted
        for _value, attrs in book.get_metadata(None, "meta"):
            if str(attrs.get("name", "")).lower() != "cover":
                continue
            cover_id = str(attrs.get("content", ""))
            item = book.get_item_with_id(cover_id)
            if item is not None:
                converted = _png_bytes(item.get_content())
                if converted:
                    return converted
    except Exception:
        pass

    try:
        with zipfile.ZipFile(path) as archive:
            container = ET.fromstring(archive.read("META-INF/container.xml"))
            rootfiles = [
                node
                for node in container.iter()
                if node.tag.rsplit("}", 1)[-1] == "rootfile"
                and node.attrib.get("media-type") == "application/oebps-package+xml"
            ]
            if not rootfiles:
                return None
            opf_path = rootfiles[0].attrib["full-path"]
            opf_dir = posixpath.dirname(opf_path)
            package = ET.fromstring(archive.read(opf_path))
            manifest = {
                node.attrib.get("id"): node
                for node in package.iter()
                if node.tag.rsplit("}", 1)[-1] == "item"
            }
            cover_id = None
            for node in package.iter():
                if node.tag.rsplit("}", 1)[-1] != "meta":
                    continue
                if node.attrib.get("name", "").lower() == "cover":
                    cover_id = node.attrib.get("content")
                    break
            if cover_id is None:
                cover_id = next(
                    (
                        item_id
                        for item_id, node in manifest.items()
                        if "cover-image" in node.attrib.get("properties", "").split()
                    ),
                    None,
                )
            if cover_id not in manifest:
                return None
            href = unquote(manifest[cover_id].attrib.get("href", ""))
            image_path = posixpath.normpath(posixpath.join(opf_dir, href)).lstrip("/")
            return _png_bytes(archive.read(image_path))
    except Exception:
        return None


def _docx_cover(path: Path) -> bytes | None:
    try:
        with zipfile.ZipFile(path) as archive:
            for name in ("docProps/thumbnail.jpeg", "docProps/thumbnail.jpg", "docProps/thumbnail.png"):
                if name in archive.namelist():
                    converted = _png_bytes(archive.read(name))
                    if converted:
                        return converted
    except Exception:
        pass
    return None


def existing_cover_png(path: str | Path) -> bytes | None:
    """Liest ein vorhandenes Cover aus PDF, EPUB oder DOCX."""
    source = Path(path)
    if not source.is_file():
        return None
    suffix = source.suffix.lower()
    if suffix == ".pdf":
        from . import pdf_reader

        return pdf_reader.extract_cover_png(source)
    if suffix == ".epub":
        return _epub_cover_from_package(source)
    if suffix == ".docx":
        return _docx_cover(source)
    return None


def _palette(title: str, author: str) -> tuple[str, str, str]:
    digest = hashlib.sha256(f"{title}\0{author}".encode("utf-8")).digest()
    return _PALETTES[digest[0] % len(_PALETTES)]


def _color(value: str) -> tuple[float, float, float]:
    return tuple(int(value[index:index + 2], 16) / 255 for index in (1, 3, 5))


def generate_cover_png(title: str, author: str = "") -> bytes:
    """Erzeugt offline ein PNG-Cover aus Titel und Autor."""
    title = (title or "Ohne Titel").strip()
    author = (author or "Unbekannt").strip()
    background, foreground, accent = _palette(title, author)
    document = pymupdf.open()
    try:
        page = document.new_page(width=_COVER_WIDTH, height=_COVER_HEIGHT)
        page.draw_rect(page.rect, color=None, fill=_color(background))
        page.draw_rect(pymupdf.Rect(42, 42, _COVER_WIDTH - 42, _COVER_HEIGHT - 42), color=_color(accent), width=2)
        page.draw_rect(pymupdf.Rect(70, 112, 78, 330), color=None, fill=_color(accent))
        page.insert_htmlbox(
            pymupdf.Rect(104, 112, _COVER_WIDTH - 82, 390),
            html.escape(title),
            css=(
                "body {margin:0;} "
                f"* {{font-family:serif;font-size:42px;font-weight:bold;color:{foreground};line-height:1.18;text-align:left;}}"
            ),
            scale_low=0.35,
        )
        page.draw_line(pymupdf.Point(104, 570), pymupdf.Point(_COVER_WIDTH - 82, 570), color=_color(accent), width=2)
        page.insert_htmlbox(
            pymupdf.Rect(104, 610, _COVER_WIDTH - 82, 710),
            html.escape(author),
            css=(
                "body {margin:0;} "
                f"* {{font-family:sans-serif;font-size:25px;color:{foreground};line-height:1.25;}}"
            ),
            scale_low=0.45,
        )
        page.insert_htmlbox(
            pymupdf.Rect(104, 790, _COVER_WIDTH - 82, 830),
            "GIDEONS ÜBERSETZER",
            css=(
                "body {margin:0;} "
                f"* {{font-family:sans-serif;font-size:15px;color:{accent};letter-spacing:2px;}}"
            ),
            scale_low=0.7,
        )
        return page.get_pixmap(matrix=pymupdf.Matrix(1, 1), alpha=False).tobytes("png")
    finally:
        document.close()


def resolve_cover_png(book, cover_png: bytes | None = None, generate: bool = True) -> bytes | None:
    """Priorität: explizites Cover, vorhandenes Quell-Cover, lokale Generierung."""
    if cover_png:
        converted = _png_bytes(cover_png)
        if converted:
            return converted
    source_path = getattr(book, "path", None)
    existing = existing_cover_png(source_path) if source_path else None
    if existing:
        return existing
    if generate:
        try:
            return generate_cover_png(book.title, book.author)
        except Exception:
            return None
    return None
