"""EPUB-3-Ausgabe für den Tolino-Reader (ohne DRM).

- Metadaten: dc:title (übersetzter Titel), dc:creator, dc:language = Zielsprache (Standard "de")
- navigation document (nav) UND NCX für ältere Reader
- ein Kapitel pro HTML-Datei, echte <p>-Absätze, UTF-8, lang-Attribut je Zielsprache
- typografische Anführungszeichen nur bei Ziel Deutsch (»…«)
- Titelseite mit Hinweis „<Zielsprache> Übersetzung, automatisch erstellt“
- optional Deckbild aus der Quelle oder lokal generierte Cover-Grafik
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from pathlib import Path

from ebooklib import epub

from .intelligence import LANGUAGE_NAMES_DE
from .pdf_reader import PdfBook
from .settings import TARGET_LANG_ADJECTIVE, TARGET_LANG_FILENAME, TARGET_LANG_IDS
from .translator_base import Chunk


def failed_note(source_lang: str = "en") -> str:
    """Hinweistext für nicht übersetzbare Abschnitte (Originalsprache nennen)."""
    lang_name = LANGUAGE_NAMES_DE.get(source_lang, source_lang)
    return f"Hinweis: Dieser Abschnitt konnte nicht übersetzt werden und ist im Original ({lang_name}) geblieben."

CSS = (
    "body { font-family: Georgia, 'Times New Roman', serif; line-height: 1.5; margin: 1em; }\n"
    "h1 { font-size: 1.4em; margin-bottom: 0.4em; }\n"
    "p { margin: 0 0 0.8em 0; text-align: justify; hyphens: auto; }\n"
    ".titlepage { text-align: center; margin-top: 30%; }\n"
    ".titlepage h1 { font-size: 1.8em; }\n"
    ".titlepage .note { font-style: italic; margin-top: 2em; }\n"
    ".failed-note { font-style: italic; color: #555; }\n"
    ".bilingual-pair { margin: 0 0 1.1em 0; }\n"
    ".source-para { font-size: 0.9em; font-style: italic; color: #555; "
    "border-left: 2px solid #bbb; padding-left: 0.7em; margin: 0 0 0.35em 0; }\n"
    ".target-para { margin: 0 0 0.4em 0; }\n"
)

def to_german_quotes(text: str) -> str:
    """Wandelt gepaarte gerade doppelte Anführungszeichen in »…« um."""
    out: list[str] = []
    opening = True
    for ch in text:
        if ch == '"':
            out.append("»" if opening else "«")
            opening = not opening
        else:
            out.append(ch)
    return "".join(out)


def sanitize_filename(name: str) -> str:
    """Bereinigt einen Dateinamen für die EPUB-Ausgabe."""
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip().strip(".")
    return cleaned or "buch"


def output_filename(original_title: str, bilingual: bool = False, target_lang: str = "de") -> str:
    if bilingual:
        suffix = "(zweisprachig)"
    else:
        suffix = f"({TARGET_LANG_FILENAME.get(target_lang, 'deutsch')})"
    return f"{sanitize_filename(original_title)} {suffix}.epub"


def _paragraphs_to_html(text: str, target_lang: str = "de") -> str:
    quotes = target_lang == "de"  # typografische Anführungszeichen nur im Deutschen
    parts: list[str] = []
    for para in re.split(r"\n\s*\n", text.strip()):
        para = para.strip()
        if not para:
            continue
        if quotes:
            para = to_german_quotes(para)
        para = html.escape(para, quote=False)
        para = para.replace("\n", "<br/>")
        parts.append(f"<p>{para}</p>")
    return "\n".join(parts)


def _bilingual_to_html(source_text: str, translated_text: str, target_lang: str = "de") -> str:
    """Stellt Original- und Übersetzungsabsätze paarweise untereinander dar."""
    quotes = target_lang == "de"
    src_paras = [p.strip() for p in re.split(r"\n\s*\n", source_text.strip()) if p.strip()]
    tgt_paras = [p.strip() for p in re.split(r"\n\s*\n", translated_text.strip()) if p.strip()]
    if len(src_paras) == len(tgt_paras) and src_paras:
        blocks: list[str] = []
        for s_p, t_p in zip(src_paras, tgt_paras):
            s_html = html.escape(s_p, quote=False).replace("\n", "<br/>")
            if quotes:
                t_p = to_german_quotes(t_p)
            t_html = html.escape(t_p, quote=False).replace("\n", "<br/>")
            blocks.append(
                '<div class="bilingual-pair">\n'
                f'  <p class="source-para">{s_html}</p>\n'
                f'  <p class="target-para">{t_html}</p>\n'
                "</div>"
            )
        return "\n".join(blocks)
    # Fallback bei abweichender Absatzzahl: Originalblock gefolgt von Zielsprach-Block
    s_html = "\n".join(
        f'<p class="source-para">{html.escape(p, quote=False).replace(chr(10), "<br/>")}</p>' for p in src_paras
    )
    tgt_html_parts = []
    for p in tgt_paras:
        if quotes:
            p = to_german_quotes(p)
        tgt_html_parts.append(f'<p class="target-para">{html.escape(p, quote=False).replace(chr(10), "<br/>")}</p>')
    t_html = "\n".join(tgt_html_parts)
    return f'<div class="bilingual-pair">\n{s_html}\n{t_html}\n</div>'


def _xhtml(title: str, body_html: str, lang: str = "de") -> str:
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<!DOCTYPE html>\n'
        f'<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" lang="{lang}">\n'
        "<head>\n"
        '  <meta charset="utf-8"/>\n'
        f"  <title>{html.escape(title)}</title>\n"
        '  <link rel="stylesheet" type="text/css" href="style.css"/>\n'
        "</head>\n"
        f"<body>\n{body_html}\n</body>\n</html>\n"
    )


@dataclass
class EpubResult:
    path: Path
    failed_chunks: int


def build_epub(
    book: PdfBook,
    chunks: list[Chunk],
    translations: dict[int, str | None],  # chunk.index -> übersetzter Text (None = fehlgeschlagen)
    out_path: str | Path,
    title_de: str | None = None,
    cover_png: bytes | None = None,
    chapter_titles_de: dict[int, str] | None = None,
    bilingual: bool = False,
    target_lang: str = "de",
    source_lang: str = "en",
    summaries: dict[int, str] | None = None,
) -> EpubResult:
    """Erzeugt die EPUB-Datei. translations[index] = None erzeugt eine Notiz im Kapitel.

    target_lang: BCP-47-Code der Zielsprache (dc:language, lang-Attribute, deutsche
    Anführungszeichen nur bei "de"); source_lang: nur für den Hinweistext bei Fehlern.
    """
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    chapter_titles_de = chapter_titles_de or {}
    lang = target_lang if target_lang in TARGET_LANG_IDS else "de"
    lang_name = LANGUAGE_NAMES_DE.get(lang, lang)
    lang_adj = TARGET_LANG_ADJECTIVE.get(lang, "Deutsche")
    note_failed = failed_note(source_lang)

    if title_de is None:
        first_idx = next((i for i, ch in enumerate(book.chapters) if ch.title), None)
        if first_idx is not None and first_idx in chapter_titles_de:
            title_de = chapter_titles_de[first_idx]
        else:
            title_de = book.first_chapter_title or book.title

    failed = sum(1 for c in chunks if translations.get(c.index) is None)

    epub_book = epub.EpubBook()
    epub_book.set_identifier(f"urn:gideons-uebersetzer:{book.path.name}")
    epub_book.set_title(title_de)
    epub_book.set_language(lang)
    epub_book.add_author(book.author or "Unbekannt")

    css_item = epub.EpubItem(
        uid="style", file_name="style.css", media_type="text/css", content=CSS
    )
    epub_book.add_item(css_item)

    if cover_png:
        epub_book.set_cover("cover.png", cover_png)

    # Titelseite
    note_text = (
        f"Zweisprachige Ausgabe (Original &amp; {html.escape(lang_name)}), automatisch erstellt"
        if bilingual
        else f"{lang_adj} Übersetzung, automatisch erstellt"
    )
    title_html = _xhtml(
        title_de,
        '<div class="titlepage">\n'
        f"<h1>{html.escape(title_de)}</h1>\n"
        f"<p>{html.escape(book.author or 'Unbekannt')}</p>\n"
        f'<p class="note">{note_text}</p>\n'
        "</div>",
        lang=lang,
    )
    title_item = epub.EpubHtml(uid="titlepage", file_name="titlepage.xhtml", lang=lang)
    title_item.content = title_html
    title_item.add_item(css_item)
    epub_book.add_item(title_item)

    # Kapitel gruppieren
    chapter_texts: dict[int, list[str]] = {i: [] for i in range(len(book.chapters))}
    for chunk in sorted(chunks, key=lambda c: c.index):
        translation = translations.get(chunk.index)
        if translation is None:
            chapter_texts[chunk.chapter_index].append(f'<p class="failed-note">{html.escape(note_failed)}</p>')
        elif bilingual:
            chapter_texts[chunk.chapter_index].append(_bilingual_to_html(chunk.text, translation, target_lang=lang))
        else:
            chapter_texts[chunk.chapter_index].append(_paragraphs_to_html(translation, target_lang=lang))

    toc_entries = [epub.Link("titlepage.xhtml", "Titel", "titlepage")]
    for i, chapter in enumerate(book.chapters):
        translated_heading = chapter_titles_de.get(i)
        raw_title = translated_heading or chapter.title
        title = raw_title or f"Kapitel {i + 1}"
        body = "\n".join(chapter_texts.get(i, [])) or "<p></p>"
        if raw_title:
            body = f"<h1>{html.escape(raw_title)}</h1>\n" + body
        item = epub.EpubHtml(uid=f"chap{i}", file_name=f"chap_{i}.xhtml", lang=lang, title=title)
        item.content = _xhtml(title, body, lang=lang)
        item.add_item(css_item)
        epub_book.add_item(item)
        epub_book.spine.append(item)
        toc_entries.append(epub.Link(f"chap_{i}.xhtml", title, f"chap{i}"))

    # optionales Extra-Kapitel mit Kapitel-Zusammenfassungen
    if summaries:
        body_parts = []
        for i, chapter in enumerate(book.chapters):
            if i not in summaries:
                continue
            title = chapter_titles_de.get(i) or chapter.title or f"Kapitel {i + 1}"
            body_parts.append(f"<h2>{html.escape(title)}</h2>\n<p>{html.escape(summaries[i])}</p>")
        sum_item = epub.EpubHtml(uid="summaries", file_name="chap_summaries.xhtml", lang=lang, title="Zusammenfassungen")
        sum_item.content = _xhtml("Zusammenfassungen", "<h1>Zusammenfassungen</h1>\n" + "\n".join(body_parts), lang=lang)
        sum_item.add_item(css_item)
        epub_book.add_item(sum_item)
        epub_book.spine.append(sum_item)
        toc_entries.append(epub.Link("chap_summaries.xhtml", "Zusammenfassungen", "summaries"))

    epub_book.add_item(epub.EpubNav())
    epub_book.add_item(epub.EpubNcx())
    epub_book.toc = toc_entries
    epub_book.spine.insert(0, title_item)
    if cover_png:
        epub_book.spine.insert(0, "cover")
    epub_book.spine.insert(0, "nav")

    epub.write_epub(str(out_path), epub_book, {})
    return EpubResult(path=out_path, failed_chunks=failed)
