import zipfile

from gideons_uebersetzer import epub_builder, epub_check, pdf_reader
from gideons_uebersetzer.translator_base import split_into_chunks


def _make_epub(tmp_path, sample_pdf):
    book = pdf_reader.extract_book(sample_pdf)
    chunks = split_into_chunks(book.chapters, 60)
    translations = {c.index: f"Übersetzter Text {c.index}." for c in chunks}
    out = tmp_path / "b.epub"
    epub_builder.build_epub(book, chunks, translations, out)
    return out


def test_check_valid_epub_ok(tmp_path, sample_pdf):
    res = epub_check.check_epub(_make_epub(tmp_path, sample_pdf), run_epubcheck=False)
    assert res.ok, res.errors
    assert any("dc:language" in d for d in res.details)


def test_check_broken_epub_missing_container(tmp_path):
    bad = tmp_path / "bad.epub"
    with zipfile.ZipFile(bad, "w") as zf:
        zf.writestr("foo.txt", "nix")
    res = epub_check.check_epub(bad, run_epubcheck=False)
    assert not res.ok
    assert any("container.xml" in e for e in res.errors)


def test_check_missing_file(tmp_path):
    res = epub_check.check_epub(tmp_path / "gibtsnicht.epub", run_epubcheck=False)
    assert not res.ok


def test_latest_epub_in(tmp_path, sample_pdf):
    e1 = _make_epub(tmp_path, sample_pdf)
    assert epub_check.latest_epub_in(tmp_path) == e1
    assert epub_check.latest_epub_in(tmp_path / "leer") is None


def test_report_contains_epub_section(tmp_path, monkeypatch, sample_pdf):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    from gideons_uebersetzer import report, settings as settings_mod

    out_dir = tmp_path / "out"
    _make_epub(out_dir, sample_pdf) if out_dir.exists() else None
    out_dir.mkdir(exist_ok=True)
    _make_epub(out_dir, sample_pdf)
    s = settings_mod.Settings(output_dir=str(out_dir))
    md = report.build_report(s)
    assert "## Letztes EPUB (Strukturprüfung)" in md
    assert "OK" in md
