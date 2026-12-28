import zipfile

import pymupdf
from ebooklib import epub

from gideons_uebersetzer import cover
from gideons_uebersetzer.pdf_reader import Chapter, Paragraph, PdfBook


def _image_bytes(output="png"):
    document = pymupdf.open()
    try:
        page = document.new_page(width=24, height=36)
        page.draw_rect(page.rect, color=None, fill=(0.2, 0.4, 0.6))
        return page.get_pixmap().tobytes(output)
    finally:
        document.close()


def _book(path, title="Testbuch", author="Jane Doe"):
    return PdfBook(
        path=path,
        title=title,
        author=author,
        page_count=1,
        chapters=[Chapter(title="Kapitel", paragraphs=[Paragraph("Text", 1)])],
    )


def _write_epub(path, image, image_name="cover.png"):
    book = epub.EpubBook()
    book.set_identifier("cover-test")
    book.set_title("Testbuch")
    book.set_language("en")
    book.add_author("Jane Doe")
    chapter = epub.EpubHtml(title="Chapter", file_name="chapter.xhtml", lang="en")
    chapter.content = "<h1>Chapter</h1><p>Text</p>"
    book.add_item(chapter)
    book.set_cover(image_name, image)
    book.add_item(epub.EpubNcx())
    nav = epub.EpubNav()
    book.add_item(nav)
    book.toc = [chapter]
    book.spine = ["nav", chapter]
    epub.write_epub(str(path), book)


def test_generated_cover_is_deterministic_png(tmp_path):
    first = cover.generate_cover_png("Bücher & Rätsel: „Übung“", "Jane Doe")
    second = cover.generate_cover_png("Bücher & Rätsel: „Übung“", "Jane Doe")
    assert first == second
    assert first.startswith(b"\x89PNG\r\n\x1a\n")
    pixmap = pymupdf.Pixmap(first)
    assert (pixmap.width, pixmap.height) == (600, 900)


def test_missing_cover_is_generated_only_on_request(tmp_path):
    book = _book(tmp_path / "missing.epub")
    assert cover.resolve_cover_png(book, generate=False) is None
    generated = cover.resolve_cover_png(book)
    assert generated.startswith(b"\x89PNG\r\n\x1a\n")


def test_existing_epub_cover_has_priority(tmp_path):
    path = tmp_path / "covered.epub"
    original = _image_bytes()
    _write_epub(path, original)
    book = _book(path)
    resolved = cover.resolve_cover_png(book)
    assert resolved.startswith(b"\x89PNG\r\n\x1a\n")
    assert pymupdf.Pixmap(resolved).width == 24
    explicit = _image_bytes("jpg")
    assert cover.resolve_cover_png(book, explicit).startswith(b"\x89PNG\r\n\x1a\n")


def test_epub2_nested_and_url_encoded_cover(tmp_path):
    path = tmp_path / "legacy.epub"
    original = _image_bytes()
    container = """<?xml version="1.0"?>
<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0">
  <rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>
</container>"""
    package = """<?xml version="1.0"?>
<package xmlns="http://www.idpf.org/2007/opf" version="2.0">
  <metadata><meta name="cover" content="cover-image"/></metadata>
  <manifest><item id="cover-image" href="Images/cover%20image.png" media-type="image/png"/></manifest>
  <spine/>
</package>"""
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("META-INF/container.xml", container)
        archive.writestr("OEBPS/content.opf", package)
        archive.writestr("OEBPS/Images/cover image.png", original)
    assert cover.existing_cover_png(path) == original


def test_jpeg_cover_is_normalized_to_png(tmp_path):
    path = tmp_path / "jpeg.epub"
    _write_epub(path, _image_bytes("jpg"), image_name="cover.jpg")
    converted = cover.existing_cover_png(path)
    assert converted.startswith(b"\x89PNG\r\n\x1a\n")


def test_svg_cover_is_normalized_to_png(tmp_path):
    path = tmp_path / "svg.epub"
    svg = b'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="36"><rect width="24" height="36" fill="red"/></svg>'
    _write_epub(path, svg, image_name="cover.svg")
    converted = cover.existing_cover_png(path)
    assert converted is not None
    assert converted.startswith(b"\x89PNG\r\n\x1a\n")


def test_docx_thumbnail_is_used_when_present(tmp_path):
    import docx

    path = tmp_path / "thumbnail.docx"
    document = docx.Document()
    document.add_paragraph("Text")
    document.save(str(path))
    with zipfile.ZipFile(path) as source:
        entries = {name: source.read(name) for name in source.namelist()}
    entries["docProps/thumbnail.jpeg"] = _image_bytes("jpg")
    with zipfile.ZipFile(path, "w") as target:
        for name, data in entries.items():
            target.writestr(name, data)
    converted = cover.existing_cover_png(path)
    assert converted.startswith(b"\x89PNG\r\n\x1a\n")
