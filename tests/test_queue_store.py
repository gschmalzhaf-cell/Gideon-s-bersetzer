from gideons_uebersetzer import queue_store


def test_save_load_roundtrip(tmp_path):
    p = tmp_path / "queue.json"
    entries = [queue_store.QueueEntry("/a/b.pdf", "done"), queue_store.QueueEntry("/c/d.epub")]
    queue_store.save_queue(entries, p)
    loaded = queue_store.load_queue(p)
    assert [(e.path, e.status) for e in loaded] == [("/a/b.pdf", "done"), ("/c/d.epub", "pending")]


def test_load_missing_or_corrupt(tmp_path):
    assert queue_store.load_queue(tmp_path / "nope.json") == []
    bad = tmp_path / "bad.json"
    bad.write_text("{kaputt", encoding="utf-8")
    assert queue_store.load_queue(bad) == []
    bad.write_text('{"entries": "nee"}', encoding="utf-8")
    assert queue_store.load_queue(bad) == []
    bad.write_text('{"entries": [{"path": "/x.pdf", "status": "kaputt"}]}', encoding="utf-8")
    assert queue_store.load_queue(bad)[0].status == "pending"  # ungültiger Status -> pending


def test_add_paths_dedupes_and_resets_failed(tmp_path):
    entries = []
    entries = queue_store.add_paths(entries, ["/a/b.pdf", "/a/b.pdf", str(tmp_path / "x.pdf")])
    assert len(entries) == 2
    queue_store.mark_status(entries, "/a/b.pdf", queue_store.STATUS_FAILED)
    entries = queue_store.add_paths(entries, ["/a/b.pdf"])  # failed -> wieder pending
    assert next(e for e in entries if e.path == "/a/b.pdf").status == "pending"


def test_remove_paths_and_pending_filter():
    entries = [queue_store.QueueEntry("/a.pdf", "done"), queue_store.QueueEntry("/b.pdf", "pending")]
    assert [p.name for p in queue_store.paths_of(entries)] == ["a.pdf", "b.pdf"]
    assert [p.name for p in queue_store.paths_of(entries, only_pending=True)] == ["b.pdf"]
    rest = queue_store.remove_paths(entries, ["/a.pdf"])
    assert [e.path for e in rest] == ["/b.pdf"]
    assert queue_store.counts(entries) == {"pending": 1, "done": 1, "failed": 0}


def test_mark_status_appends_unknown_path():
    entries = queue_store.mark_status([], "/neu.pdf", "done")
    assert entries[0].path == "/neu.pdf" and entries[0].status == "done"
