from gideons_uebersetzer.pdf_reader import Chapter, Paragraph
from gideons_uebersetzer.translator_base import (
    build_messages,
    load_glossary,
    quality_check,
    split_into_chunks,
)


def _chapter(paragraphs, title="Kapitel"):
    return Chapter(title=title, paragraphs=[Paragraph(t, i + 1) for i, t in enumerate(paragraphs)])


def test_chunks_respect_word_limit_and_chapters():
    paras = [" ".join(["wort"] * 100) for _ in range(10)]  # 100 Wörter je Absatz
    chapters = [_chapter(paras[:5]), _chapter(paras[5:], title="Zwei")]
    chunks = split_into_chunks(chapters, 250)
    assert all(c.word_count <= 350 for c in chunks)  # ein Absatz darf allein das Limit überschreiten
    assert {c.chapter_index for c in chunks} == {0, 1}
    assert [c.index for c in chunks] == list(range(len(chunks)))
    assert chunks[0].page == 1


def test_build_messages_contains_glossary_and_context():
    messages = build_messages(
        "Hello world.",
        context_paragraphs=["Bisheriger Absatz."],
        glossary=[("Sherlock Holmes", "Sherlock Holmes"), ("London", "London")],
    )
    assert messages[0]["role"] == "system"
    user = messages[1]["content"]
    assert "Sherlock Holmes = Sherlock Holmes" in user
    assert "Bisheriger Absatz." in user
    assert "Hello world." in user


def test_quality_check_detects_short_output():
    assert quality_check("a" * 1000, "kurz") is not None
    assert quality_check("a" * 100, "a" * 20) is not None


def test_quality_check_detects_prompt_residue():
    assert quality_check("Hello there friend", "Hier ist die Übersetzung: Hallo") is not None
    assert quality_check("Hello there friend", "Here is the translation: Hallo") is not None
    assert quality_check("Hello there friend", "```Hallo```") is not None


def test_quality_check_detects_untranslated_text():
    source = "The quick brown fox jumps over the lazy dog and runs away. " * 5
    assert quality_check(source, source) is not None  # reiner englischer Text


def test_quality_check_accepts_good_translation():
    source = "The quick brown fox jumps over the lazy dog. " * 5
    translation = "Der schnelle braune Fuchs springt über den faulen Hund. " * 5
    assert quality_check(source, translation) is None
    # deutsche Übersetzung mit einzelnen englischen Eigennamen bleibt ok
    mixed = "Sherlock Holmes ging durch London und dachte nach. " * 5
    assert quality_check(source, mixed) is None


def test_load_glossary(tmp_path):
    g = tmp_path / "glossar.txt"
    g.write_text(
        "# Kommentar\n"
        "Sherlock Holmes = Sherlock Holmes\n"
        "\n"
        "London = London\n"
        "Zeile ohne Gleichheitszeichen\n",
        encoding="utf-8",
    )
    entries = load_glossary(g)
    assert entries == [("Sherlock Holmes", "Sherlock Holmes"), ("London", "London")]
    assert load_glossary(None) == []
    assert load_glossary(tmp_path / "fehlt.txt") == []


def test_sanitize_strips_fences_markers_and_quotes():
    from gideons_uebersetzer.translator_base import sanitize_translation

    assert sanitize_translation('Translation:\n"""\nHallo Welt.\n"""') == "Hallo Welt."
    assert sanitize_translation("```de\nHallo Welt.\n```") == "Hallo Welt."
    assert sanitize_translation('"Hallo Welt."') == "Hallo Welt."
    assert sanitize_translation("Hier ist die Übersetzung: Hallo Welt.") == "Hallo Welt."
    assert sanitize_translation("Here is the translation: Hallo Welt.") == "Hallo Welt."
    assert sanitize_translation("Hallo Welt.<|im_end|>") == "Hallo Welt."
    assert sanitize_translation("Übersetzung:\nHallo Welt.") == "Hallo Welt."
    assert sanitize_translation("Hallo Welt.") == "Hallo Welt."
    assert sanitize_translation("Erster Absatz.\n\n\n\nZweiter Absatz.") == "Erster Absatz.\n\nZweiter Absatz."
    assert sanitize_translation("<think>Ich überlege kurz...\nZeile 2</think>\nHallo Welt.") == "Hallo Welt."
    assert sanitize_translation("<THINK>reasoning</THINK>Translation: Hallo Welt.") == "Hallo Welt."


def test_quality_check_passes_after_sanitize():
    from gideons_uebersetzer.translator_base import quality_check, sanitize_translation

    src = "The quick brown fox jumps over the lazy dog. " * 5
    good = "Der schnelle braune Fuchs springt über den faulen Hund. " * 5
    dirty = 'Translation:\n"""\n' + good + '\n"""'
    assert quality_check(src, sanitize_translation(dirty)) is None


def test_build_messages_translategemma_format():
    from gideons_uebersetzer.translator_base import build_messages

    msgs = build_messages("Hello world.", ["Bisheriger Absatz."], [("London", "London")], fmt="translategemma")
    assert len(msgs) == 1
    assert msgs[0]["role"] == "user"
    content = msgs[0]["content"]
    assert isinstance(content, list) and len(content) == 1
    item = content[0]
    assert item["type"] == "text"
    assert item["source_lang_code"] == "en"
    assert item["target_lang_code"] == "de"
    assert "Hello world." in item["text"]
    assert "London = London" in item["text"]


def test_prompt_format_for_detects_translategemma():
    from gideons_uebersetzer import settings as settings_mod
    from gideons_uebersetzer.translator_base import prompt_format_for

    s = settings_mod.Settings(hf_filename="translategemma-12b-it.Q4_K_M.gguf")
    assert prompt_format_for(s) == "translategemma"
    s2 = settings_mod.Settings()
    assert prompt_format_for(s2) == "default"
    # API-Betrieb: strukturiertes TranslateGemma-Content ist dort unzulaessig (Mistral: HTTP 422)
    s_api = settings_mod.Settings(tool="api", hf_filename="translategemma-12b-it.Q4_K_M.gguf")
    assert prompt_format_for(s_api) == "default"


def test_build_system_prompt_target_lang():
    from gideons_uebersetzer.translator_base import build_system_prompt

    de = build_system_prompt("literary", "en", "de")
    en = build_system_prompt("literary", "de", "en")
    assert "englischen" in de and "ins Deutsche" in de
    assert "deutschen" in en and "ins Englische" in en


def test_build_messages_default_target_in_system_prompt():
    from gideons_uebersetzer.translator_base import build_messages

    msgs = build_messages("Hello world.", [], [], source_lang="en", target_lang="fr")
    assert msgs[0]["role"] == "system"
    assert "ins Französische" in msgs[0]["content"]


def test_build_messages_translategemma_target_lang():
    from gideons_uebersetzer.translator_base import build_messages

    msgs = build_messages("Hallo Welt.", [], [], fmt="translategemma", source_lang="de", target_lang="en")
    item = msgs[0]["content"][0]
    assert item["source_lang_code"] == "de"
    assert item["target_lang_code"] == "en"


def test_quality_check_language_pairs():
    from gideons_uebersetzer.translator_base import quality_check

    src_en = "The quick brown fox jumps over the lazy dog and runs away with all the others nearby."
    good_de = "Der schnelle braune Fuchs springt über den faulen Hund und rennt mit allen anderen davon."
    assert quality_check(src_en, good_de, source_lang="en", target_lang="de") is None
    # nicht übersetzt (Ausgangssprache im Output) -> Alarm
    assert quality_check(src_en, src_en, source_lang="en", target_lang="de") is not None
    # umgekehrtes Paar de -> en
    src_de = "Der schnelle braune Fuchs springt über den faulen Hund und rennt mit allen anderen davon."
    good_en = "The quick brown fox jumps over the lazy dog and runs off with all the others."
    assert quality_check(src_de, good_en, source_lang="de", target_lang="en") is None
    assert quality_check(src_de, src_de, source_lang="de", target_lang="en") is not None


def test_llama_loadable_subprocess_probe(monkeypatch):
    from gideons_uebersetzer import translator_local

    class R:
        returncode = 0

    monkeypatch.setattr(translator_local.subprocess, "run", lambda *a, **k: R())
    assert translator_local.llama_loadable() is True

    class RBad:
        returncode = -1073741795  # 0xC000001D illegal instruction

    monkeypatch.setattr(translator_local.subprocess, "run", lambda *a, **k: RBad())
    assert translator_local.llama_loadable() is False


def test_content_to_str_normalizes_content_chunks():
    from gideons_uebersetzer.translator_base import content_to_str

    assert content_to_str(None) == ""
    assert content_to_str("") == ""
    assert content_to_str("Hallo") == "Hallo"
    # Mistral liefert delta.content mitunter als Liste von Content-Chunks
    chunks = [
        {"type": "text", "text": "Hallo "},
        {"type": "reference", "reference_ids": [0]},
        {"type": "text", "text": "Welt"},
        {"type": "thinking", "thinking": [{"type": "text", "text": "interner Gedanke"}]},
    ]
    assert content_to_str(chunks) == "Hallo Welt"
    # reine String-Liste und gemischte Typen
    assert content_to_str(["a", "b"]) == "ab"
    assert content_to_str(["a", {"text": "b"}, 3]) == "ab3"
    assert content_to_str([{"type": "image_url", "image_url": {"url": "..."}}]) == ""
    assert content_to_str(42) == "42"
