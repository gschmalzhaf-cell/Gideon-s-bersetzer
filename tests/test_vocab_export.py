import csv

from gideons_uebersetzer import pdf_reader, vocab_export


def test_collect_vocab_rows_finds_context_and_chapter(sample_pdf):
    book = pdf_reader.extract_book(sample_pdf)
    glossary = [("sample book", "Beispielbuch"), ("paragraph", "Absatz")]
    rows = vocab_export.collect_vocab_rows(book, glossary)
    assert rows, "Glossar-Begriffe sollten im Buchkontext gefunden werden"
    assert all(set(r) == {"term", "translation", "context", "chapter"} for r in rows)
    assert all(r["context"] for r in rows)


def test_write_vocab_csv_utf8sig_and_parseable(tmp_path, sample_pdf):
    book = pdf_reader.extract_book(sample_pdf)
    rows = vocab_export.collect_vocab_rows(book, [("Haus", "house")])
    out = vocab_export.write_vocab_csv(rows, tmp_path / "vokabeln.csv")
    raw = out.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")  # BOM für Anki/Excel
    with out.open(encoding="utf-8-sig", newline="") as fh:
        parsed = list(csv.DictReader(fh))
    assert parsed and parsed[0]["term"] == "Haus" and parsed[0]["translation"] == "house"


def test_collect_vocab_dedupes_case_insensitive(sample_pdf):
    book = pdf_reader.extract_book(sample_pdf)
    rows = vocab_export.collect_vocab_rows(book, [("Haus", "house"), ("haus", "house2")])
    assert len([r for r in rows if r["term"].lower() == "haus"]) == 1
