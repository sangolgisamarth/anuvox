"""Script writer + extraction tests (offline). LibreOffice-dependent test is skipped if missing."""
import shutil
from pathlib import Path

import pymupdf
import pytest
from pptx import Presentation
from pptx.util import Inches

from anuvox.extraction import page_structure, pptx_slides, text_deck
from anuvox.langid import detect_language
from anuvox.scriptwriter import builtin_script, normalise, verbatim_script, write_script


def deck_of(*slides, kind="slides"):
    return {"title": slides[0][0], "kind": kind,
            "pages": [{"title": t, "items": [(0, b) for b in bl], "notes": n, "image": None}
                      for t, bl, n in slides]}


def test_normalise_symbols_and_links():
    assert normalise("• Save 80% & more, e.g. time", "en") == "Save 80 percent and more, for example time"
    assert "http" not in normalise("see https://x.com now", "en")


def test_welcome_transitions_closing():
    d = deck_of(("My Talk", ["By Me"], ""), ("Costs", ["Low cost", "Easy setup"], ""),
                ("Benefits", ["Fast", "Cheap"], ""), ("Thank you", ["Any questions?"], ""))
    s = builtin_script(d, "en")
    assert s[0].startswith("Welcome. This presentation is about My Talk.")
    assert s[1].startswith("Let's begin with Costs.")
    assert "Key points include" in s[1] or "Low cost" in s[1]
    assert s[3] == "Thank you for watching."


def test_sentences_get_sequence_words_and_lowercase():
    d = deck_of(("Intro", [], ""),
                ("Steps", ["Upload your file to the app", "The system writes a script", "Download the final video"], ""),
                ("End", ["Done"], ""))
    s = builtin_script(d, "en")[1]
    assert "First, upload your file to the app." in s and "Finally, download the final video." in s


def test_proper_nouns_keep_capital():
    d = deck_of(("Intro", [], ""),
                ("Tools", ["Works with Python today", "Python is easy to learn here", "Supports many things here"], ""),
                ("End", ["Done"], ""))
    assert "Next, Python is easy" in builtin_script(d, "en")[1]


def test_notes_override_bullets():
    d = deck_of(("Intro", [], ""), ("Results", ["Saves 80%"], "We saved eighty percent."), ("End", ["x"], ""))
    assert "We saved eighty percent." in builtin_script(d, "en")[1]
    assert "80" not in builtin_script(d, "en")[1]


def test_hindi_marathi_packs():
    d = deck_of(("परिचय", [], ""), ("फायदे", ["कम खर्च", "आसान", "तेज़"], ""), ("अंत", ["ठीक"], ""))
    assert builtin_script(d, "hi")[0].startswith("नमस्कार, स्वागत है।")
    assert builtin_script(d, "mr")[0].startswith("नमस्कार, स्वागत आहे.")
    assert "और" in builtin_script(d, "hi")[1]


def test_verbatim_and_engine_labels():
    d = deck_of(("A", ["one"], ""), ("B", ["two"], ""))
    assert verbatim_script(d)[0] == "A. one."
    scripts, lang, engine = write_script(d, "en", "builtin")
    assert engine == "Built-in script writer" and lang == "en"
    assert write_script(d, "fr", "builtin")[1] is None        # unsupported pack language -> always translate


def test_language_detection():
    assert detect_language("This is a presentation about the future of voice technology and AI.") == "en"
    assert detect_language("hi") is None


def test_text_deck_scenes(tmp_path):
    f = tmp_path / "story.txt"
    f.write_text("My Story\n\n" + ("This is a long paragraph. " * 40) + "\n\nChapter Two\n\nAnother paragraph here.")
    d = text_deck(f, tmp_path)
    assert d["kind"] == "document" and len(d["pages"]) >= 2
    assert all(Path(p["image"]).exists() for p in d["pages"])


def test_pdf_title_detection():
    doc = pymupdf.open()
    p = doc.new_page(width=960, height=540)
    p.insert_text((50, 80), "Big Title", fontsize=40)
    p.insert_text((50, 200), "First bullet point text", fontsize=20)
    p.insert_text((50, 240), "Second bullet point text", fontsize=20)
    title, items = page_structure(doc[0], slide_like=True)
    assert title == "Big Title" and [t for _, t in items] == ["First bullet point text", "Second bullet point text"]


def test_pptx_structure(tmp_path):
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[1])
    s.shapes.title.text = "Hello"
    tf = s.placeholders[1].text_frame
    tf.text = "Top"
    tf.add_paragraph().text = "Nested"
    tf.paragraphs[1].level = 1
    s.notes_slide.notes_text_frame.text = "Speaker words"
    f = tmp_path / "t.pptx"
    prs.save(f)
    sl = pptx_slides(f)[0]
    assert sl["title"] == "Hello" and sl["items"] == [(0, "Top"), (1, "Nested")] and sl["notes"] == "Speaker words"
    assert pptx_slides(f, use_notes=False)[0]["notes"] == ""


def test_local_ai_path_and_fallback(monkeypatch):
    from anuvox import llm, scriptwriter
    d = deck_of(("Intro", [], ""), ("Costs", ["Low cost", "Easy setup"], ""), ("End", ["Done"], ""))
    monkeypatch.setattr(llm, "status", lambda: "fake-model")
    calls = []

    def fake_generate(system, prompt, model, timeout=180):
        calls.append(prompt)
        if "Slide 2 of 3" in prompt:
            raise RuntimeError("model crashed")           # this slide must fall back to the built-in writer
        return "**Hello** this is a polished narration of the slide."

    monkeypatch.setattr(llm, "generate", fake_generate)
    scripts, lang, engine = scriptwriter.write_script(d, "en", "auto")
    assert engine.endswith("search · AI failed on 1 of 3 page(s), built-in writer used there: model crashed") and len(calls) == 3
    assert scripts[0].startswith("Hello this is a polished") and "*" not in scripts[0]
    assert scripts[1].startswith("Let's begin with Costs.")      # fallback
    assert scriptwriter.write_script(d, "en", "builtin")[2] == "Built-in script writer"


def test_docx_native_pages(tmp_path):
    from docx import Document
    from anuvox.extraction import docx_pages, extract_deck
    d = Document()
    d.add_heading("Report", 0)
    d.add_paragraph("Intro paragraph.")
    d.add_heading("Findings", 1)
    d.add_paragraph("Point one", style="List Bullet")
    t = d.add_table(rows=1, cols=2)
    t.rows[0].cells[0].text, t.rows[0].cells[1].text = "A", "B"
    d.add_heading("Summary", 1)
    d.add_paragraph("All done.")
    f = tmp_path / "r.docx"
    d.save(f)
    pages = docx_pages(f)
    assert [p["title"] for p in pages] == ["Report", "Findings", "Summary"]
    assert (0, "A, B") in pages[1]["items"]
    deck = extract_deck(f, tmp_path, visuals="cards")      # no LibreOffice involved
    assert deck["kind"] == "document" and all(p["image"].exists() for p in deck["pages"])


def test_pptx_without_libreoffice(tmp_path):
    from anuvox.extraction import extract_deck
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[1])
    s.shapes.title.text = "Hello"
    s.placeholders[1].text_frame.text = "Top"
    f = tmp_path / "t.pptx"
    prs.save(f)
    deck = extract_deck(f, tmp_path, visuals="cards")
    assert deck["kind"] == "slides" and deck["pages"][0]["image"].exists()


def test_custom_instructions_reach_the_model(monkeypatch):
    from anuvox import llm, scriptwriter
    seen = []
    monkeypatch.setattr(llm, "status", lambda: "fake-model")
    monkeypatch.setattr(llm, "generate",
                        lambda system, prompt, model, **k: seen.append(system) or "This is a friendly explanation of the slide.")
    d = deck_of(("Intro", ["Hello"], ""), ("Costs", ["Low cost"], ""))
    scripts, _, engine = write_script(d, "en", "auto", instructions="Explain like a friendly teacher")
    assert engine.startswith("AI") and all("friendly teacher" in s for s in seen) and len(seen) == 2


def test_instructions_ignored_without_ai(monkeypatch):
    from anuvox import llm
    monkeypatch.setattr(llm, "status", lambda: None)
    d = deck_of(("Intro", ["Hello"], ""), ("Costs", ["Low cost"], ""))
    _, _, engine = write_script(d, "en", "auto", instructions="Be funny")
    assert "need an AI model" in engine


def test_wrapped_lines_are_joined():
    from anuvox.extraction import _join_wrapped
    lines = ["The system reads every page of the", "Document and writes a script.", "Short point"]
    assert _join_wrapped(lines, [500, 420, 150]) == [
        "The system reads every page of the Document and writes a script.", "Short point"]


@pytest.mark.skipif(not __import__("anuvox.ocr").ocr.find_tesseract(), reason="tesseract required")
def test_scanned_pdf_is_read_with_ocr(tmp_path):
    from anuvox.extraction import extract_deck
    src = pymupdf.open()
    p = src.new_page(width=960, height=540)
    p.insert_text((50, 90), "Solar Energy", fontsize=44)
    p.insert_text((50, 220), "Panels convert sunlight into electricity.", fontsize=26)
    scan = pymupdf.open()
    scan.new_page(width=960, height=540).insert_image(p.rect, pixmap=p.get_pixmap(dpi=150))
    scan.save(tmp_path / "scan.pdf")
    deck = extract_deck(tmp_path / "scan.pdf", tmp_path)
    assert deck["ocr_pages"] == 1 and "sunlight" in str(deck["pages"][0])
