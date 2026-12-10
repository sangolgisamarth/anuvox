"""Read a document into a structured 'deck':

    {"title": str, "kind": "slides" | "document",
     "pages": [{"image": Path|None, "title": str, "items": [(level, text)], "notes": str}]}

level >= 0 are bullets/paragraphs (0 = top level), level -1 is a heading inside a document page.
"""
import re
from pathlib import Path

import pymupdf

from .scriptwriter import strip_marker
from .utils import clean, find_soffice, run


# ------------------------------------------------------------------ PPTX (exact structure)
def pptx_slides(src: Path, use_notes: bool = True) -> list:
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE, PP_PLACEHOLDER

    skip = {PP_PLACEHOLDER.SLIDE_NUMBER, PP_PLACEHOLDER.FOOTER, PP_PLACEHOLDER.DATE}

    def collect(shapes, title_id, out):
        for sh in sorted(shapes, key=lambda s: ((s.top or 0), (s.left or 0))):
            if sh.shape_type == MSO_SHAPE_TYPE.GROUP:
                collect(sh.shapes, title_id, out)
                continue
            if sh.shape_id == title_id:
                continue
            if sh.is_placeholder and sh.placeholder_format.type in skip:
                continue
            if sh.has_text_frame:
                for p in sh.text_frame.paragraphs:
                    text = "".join(r.text for r in p.runs).strip()
                    if text:
                        out.append((p.level, text))
            if getattr(sh, "has_table", False) and sh.has_table:
                for row in sh.table.rows:
                    cells = [c.text.strip() for c in row.cells if c.text.strip()]
                    if cells:
                        out.append((0, ", ".join(cells)))

    slides = []
    for s in Presentation(str(src)).slides:
        t = s.shapes.title
        title = t.text_frame.text.strip() if t is not None and t.has_text_frame else ""
        items = []
        collect(s.shapes, t.shape_id if t is not None else None, items)
        notes = s.notes_slide.notes_text_frame.text.strip() if (use_notes and s.has_notes_slide) else ""
        slides.append({"title": title, "items": items, "notes": notes})
    return slides



# ------------------------------------------------------------------ DOCX (native, no LibreOffice)
def _docx_blocks(doc):
    """Paragraphs and tables of a DOCX in reading order."""
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    for el in doc.element.body.iterchildren():
        if el.tag.endswith("}p"):
            yield Paragraph(el, doc)
        elif el.tag.endswith("}tbl"):
            yield Table(el, doc)


def docx_pages(src: Path) -> list:
    """Split a DOCX into pages at Title/Heading 1-2, and at ~700 characters inside long sections."""
    from docx import Document
    from docx.table import Table

    pages, cur, heading, size = [], [], "", 0

    def flush():
        nonlocal cur, size
        if cur:
            pages.append({"title": heading, "items": cur, "notes": ""})
        cur, size = [], 0

    for blk in _docx_blocks(Document(str(src))):
        if isinstance(blk, Table):
            for row in blk.rows:
                cells = []
                for c in row.cells:
                    t = c.text.strip()
                    if t and t not in cells:            # merged cells repeat their text
                        cells.append(t)
                if cells:
                    cur.append((0, ", ".join(cells)))
                    size += len(cur[-1][1])
            continue
        text = blk.text.strip()
        if not text:
            continue
        style = (blk.style.name if blk.style is not None else "") or ""
        m = re.match(r"(?:heading|titre|überschrift)\s*(\d)", style, re.I)
        if style.lower() == "title" or (m and int(m.group(1)) <= 2):
            flush()
            heading = text
        elif m:                                           # Heading 3+ = inline sub-heading
            cur.append((-1, text))
            size += len(text)
        else:
            lm = re.search(r"list\s*(?:bullet|number|paragraph)?\s*(\d)?", style, re.I)
            level = max(int(lm.group(1)) - 1, 0) if lm and lm.group(1) else 0
            cur.append((level, text))
            size += len(text)
            if size > 700:
                flush()
    flush()
    return pages


# ------------------------------------------------------------------ PDF (font-size heuristics)
_PAGE_NO = re.compile(r"(page\s*)?\d{1,4}(\s*(/|of)\s*\d+)?", re.I)


def _join_wrapped(lines: list) -> list:
    """Lines of one text block -> bullets (re-joins lines that are just wrapped text)."""
    out = []
    for ln in lines:
        new_marker = bool(re.match(r"^\s*([\u2022\u25CF\u25CB\u25AA\u25A0\u25BA\-–—*·]|\d{1,2}[.)])\s", ln))
        text = strip_marker(ln)
        if not text:
            continue
        if out and not new_marker and text[0].islower() and len(out[-1]) >= 30:
            out[-1] += " " + text
        else:
            out.append(text)
    return out


def page_structure(page, slide_like: bool):
    """(title, items) for one PDF page."""
    H = page.rect.height
    blocks = []
    for b in page.get_text("dict")["blocks"]:
        if b.get("type") != 0:
            continue
        lines, size = [], 0.0
        for l in b["lines"]:
            spans = [s for s in l["spans"] if s["text"].strip()]
            if spans:
                lines.append("".join(s["text"] for s in spans).strip())
                size = max(size, max(s["size"] for s in spans))
        if lines:
            blocks.append(dict(lines=lines, size=size, y0=b["bbox"][1], x0=b["bbox"][0]))
    blocks.sort(key=lambda b: (b["y0"], b["x0"]))

    keep = []
    for b in blocks:
        txt = " ".join(b["lines"]).strip()
        if _PAGE_NO.fullmatch(txt):
            continue
        if b["y0"] > H * 0.93 and len(txt.split()) <= 8:      # footer
            continue
        keep.append(b)
    if not keep:
        return "", []

    sizes = sorted(b["size"] for b in keep)
    if slide_like:      # slides: anything clearly bigger than the smallest text is a heading
        base, ratio = sizes[0], 1.2
        if len(keep) == 1 and len(" ".join(keep[0]["lines"])) <= 100 and not keep[0]["lines"][-1].endswith("."):
            base = keep[0]["size"] / 1.3        # lone short block on a slide = its title
    else:               # documents: compare with typical body text
        base, ratio = sizes[len(sizes) // 2], 1.15
    title, items = "", []
    for b in keep:
        txt = strip_marker(" ".join(b["lines"]))
        heading = b["size"] >= base * ratio and len(txt) <= 140
        if heading and not title and b["y0"] < H * 0.5:
            title = txt
        elif slide_like:
            items += [(0, t) for t in _join_wrapped(b["lines"])]
        elif heading:
            items.append((-1, txt))
        else:
            items.append((0, txt))
    return title, items


def _make_pdf(src: Path, work: Path) -> Path:
    if src.suffix.lower() == ".pdf":
        return src
    soffice = find_soffice()
    if not soffice:
        raise RuntimeError("LibreOffice was not found. Install it (winget install TheDocumentFoundation.LibreOffice), restart Anuvox, "
                           "or set ANUVOX_SOFFICE to the full path of soffice.exe. You can also upload a PDF, which needs no LibreOffice.")
    run([soffice, "--headless", "--convert-to", "pdf", "--outdir", str(work), str(src)])
    return work / (src.stem + ".pdf")


# ------------------------------------------------------------------ plain text -> scenes with title cards
def _latin(s: str) -> bool:
    return all(ord(c) < 0x250 or c in "–—’‘“”•…" for c in s)


def make_card(path: Path, title: str, lines: list, number: int):
    """Simple 1280x720 title card (used for plain text input)."""
    doc = pymupdf.open()
    page = doc.new_page(width=1280, height=720)
    page.draw_rect(page.rect, color=None, fill=(0.06, 0.09, 0.16))
    page.draw_rect(pymupdf.Rect(0, 0, 14, 720), color=None, fill=(0.39, 0.4, 0.95))
    if title and _latin(title):
        page.insert_textbox(pymupdf.Rect(80, 70, 1200, 230), title, fontsize=46, fontname="helv", color=(1, 1, 1))
    else:
        page.insert_textbox(pymupdf.Rect(80, 70, 1200, 230), f"Part {number}", fontsize=46, fontname="helv",
                            color=(1, 1, 1))
    y = 250
    for ln in lines[:6]:
        if _latin(ln):
            page.insert_textbox(pymupdf.Rect(90, y, 1190, y + 70), "•  " + ln[:110], fontsize=24,
                                fontname="helv", color=(0.8, 0.84, 0.9))
            y += 70
    page.get_pixmap(dpi=72).save(str(path))


def text_deck(src: Path, work: Path) -> dict:
    text = src.read_text(encoding="utf-8", errors="ignore")
    paras = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    pages, cur, heading, size = [], [], "", 0

    def flush():
        nonlocal cur, size
        if cur:
            pages.append({"title": heading, "items": [(0, p) for p in cur], "notes": ""})
        cur, size = [], 0

    for i, p in enumerate(paras):
        is_head = (len(p) < 80 and not re.search(r"[.!?:;,।]$", p) and i + 1 < len(paras)
                   and len(paras[i + 1]) > len(p))
        if is_head:
            flush()
            heading = p
        else:
            cur.append(p)
            size += len(p)
            if size > 700:
                flush()
    flush()
    if not pages:
        pages = [{"title": "", "items": [(0, text.strip())], "notes": ""}]
    for i, pg in enumerate(pages, 1):
        img = work / f"card_{i:03d}.png"
        make_card(img, pg["title"], [t for _, t in pg["items"]], i)
        pg["image"] = img
    first = pages[0]["title"] if pages else ""
    return {"title": first or src.stem.replace("_", " "), "kind": "document", "pages": pages}


# ------------------------------------------------------------------ native decks (no LibreOffice)
def _cards(pages: list, work: Path):
    """Give every page a generated title-card image (used when slides cannot be rendered faithfully)."""
    for i, pg in enumerate(pages, 1):
        img = work / f"card_{i:03d}.png"
        make_card(img, pg["title"], [t for _, t in pg["items"] if _ >= -1], i)
        pg["image"] = img


def native_deck(src: Path, work: Path, use_notes: bool) -> dict:
    """PPTX / DOCX read with python-pptx / python-docx; visuals are generated text cards."""
    ext = src.suffix.lower()
    pages = pptx_slides(src, use_notes) if ext == ".pptx" else docx_pages(src)
    if not any(p["title"] or p["items"] or p["notes"] for p in pages):
        raise RuntimeError("No readable text found in this file.")
    _cards(pages, work)
    first = pages[0]["title"] or ""
    return {"title": first or src.stem.replace("_", " "),
            "kind": "slides" if ext == ".pptx" else "document", "pages": pages}


# ------------------------------------------------------------------ public entry
def extract_deck(src: Path, work: Path, use_notes: bool = True, visuals: str = "faithful") -> dict:
    """visuals: "faithful" (default) = the uploaded file's own pages/slides are the video frames;
    PDFs are rendered directly, PPTX/DOCX via LibreOffice (error if missing, never a silent swap).
    "cards" = opt-in only: ignore the original look and use generated text cards."""
    ext = src.suffix.lower()
    if ext == ".txt":
        return text_deck(src, work)

    if ext in (".pptx", ".docx") and visuals == "cards":
        return native_deck(src, work, use_notes)
    if ext in (".ppt", ".doc", ".odp") and not find_soffice():
        raise RuntimeError(f"{ext} files need LibreOffice to keep their original look. Install it or upload a PDF.")

    pdf = _make_pdf(src, work)
    doc = pymupdf.open(pdf)
    slide_like = sum(p.rect.width > p.rect.height for p in doc) > len(doc) / 2
    exact = None
    if ext == ".pptx":
        try:
            exact = pptx_slides(src, use_notes)
            if len(exact) != len(doc):          # hidden slides etc. -> fall back to PDF text
                exact = None
        except Exception:
            exact = None

    pages = []
    for i, page in enumerate(doc):
        img = work / f"page_{i + 1:03d}.png"
        page.get_pixmap(dpi=110).save(str(img))
        if exact:
            d = dict(exact[i])
        else:
            title, items = page_structure(page, slide_like)
            d = {"title": title, "items": items, "notes": ""}
        d["image"] = img
        pages.append(d)

    if not any(p["title"] or p["items"] or p["notes"] for p in pages):
        raise RuntimeError("No readable text found (scanned file?). OCR is not included.")
    first = pages[0]["title"] or ""
    kind = "slides" if (ext in (".pptx", ".ppt", ".odp") or slide_like) else "document"
    return {"title": first or src.stem.replace("_", " "), "kind": kind, "pages": pages}
