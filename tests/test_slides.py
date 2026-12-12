from anuvox.explain import explain, fit
from anuvox.extraction import extract_deck
from anuvox.utils import find_soffice
import pytest


@pytest.mark.skipif(not find_soffice(), reason="LibreOffice required")
def test_hidden_template_text_is_not_narrated(tmp_path):
    from pptx import Presentation
    from pptx.util import Inches
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "Problem Understanding"
    for x, y, text in [(0.5, 2, "Vendors cannot tell how many days a banana has left."),
                       (12, 2, "Replace the prompts with your own content.")]:     # second box is off the slide
        s.shapes.add_textbox(Inches(x), Inches(y), Inches(6), Inches(1)).text_frame.text = text
    prs.save(tmp_path / "a.pptx")
    text = str(extract_deck(tmp_path / "a.pptx", tmp_path)["pages"][0]["items"])
    assert "banana" in text and "Replace" not in text


def test_explain_and_fit():
    out = explain("Problem", [(0, "EVIDENCE"), (0, "~25%"), (0, "of the world's bananas are grown in India."),
                              (0, "Fruit vendors"), (0, "Wholesalers")])
    assert "Now, evidence." in out and "~25%" in out and "Fruit vendors and Wholesalers." in out
    assert "lists the sources" in explain("Research & References", [(0, "[1] A paper"), (0, "[2] Another")])
    long = ["One two three four five. " * 40]
    assert len(fit(long, 0.5)[0].split()) <= 75 and fit(long, 0) == long


def test_covered_template_text_is_not_narrated(tmp_path):
    import pymupdf
    doc = pymupdf.open()
    page = doc.new_page(width=960, height=540)
    page.insert_text((60, 200), "Replace the prompts with your own content.", fontsize=18)
    page.draw_rect(pymupdf.Rect(40, 160, 600, 230), color=None, fill=(1, 1, 1))     # your box on top
    page.insert_text((60, 200), "Carbide ripened fruit can reach plates.", fontsize=18)
    page.insert_text((60, 60), "Problem Understanding", fontsize=36)
    doc.save(tmp_path / "a.pdf")
    deck = extract_deck(tmp_path / "a.pdf", tmp_path)
    text = str(deck["pages"][0])
    assert "Carbide" in text and "Problem Understanding" in text and "Replace" not in text
