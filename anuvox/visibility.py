"""Find PDF text that is in the file but that nobody can see: covered by a later box or picture
(typical for template instructions left underneath your own content), outside the page, or transparent."""
import pymupdf


def _covers(page) -> list:
    """(draw order, rect) of everything opaque painted on the page."""
    out = [(d["seqno"], d["rect"]) for d in page.get_drawings()
           if "f" in d["type"] and (d.get("fill_opacity") or 0) >= 0.95]
    see_through = [pymupdf.Rect(i["bbox"]) for i in page.get_image_info(xrefs=True) if i.get("has-mask")]
    for seq, (kind, box) in enumerate(page.get_bboxlog()):
        r = pymupdf.Rect(box)
        if kind == "fill-image" and not any(abs(r.x0 - m.x0) < 1 and abs(r.y0 - m.y0) < 1 for m in see_through):
            out.append((seq, r))
    return out


def _key(origin, text: str) -> tuple:
    """Position plus first letters: your text often starts exactly where the template prompt did."""
    return round(origin[0]), round(origin[1]), "".join(text.split())[:6]


def hidden_origins(page) -> set:
    covers, hidden, shown = _covers(page), set(), set()
    for span in page.get_texttrace():
        chars = [c for c in span["chars"] if not chr(max(c[0], 32)).isspace()]
        if not chars:
            continue
        later = [r for seq, r in covers if seq > span["seqno"]]
        lost = 0
        for c in chars:                                    # test the middle of every letter
            x0, y0, x1, y1 = c[3]
            p = pymupdf.Point((x0 + x1) / 2, (y0 + y1) / 2)
            lost += not page.rect.contains(p) or any(r.contains(p) for r in later)
        invisible = span.get("opacity", 1) == 0            # OCR layers use render mode 3, not opacity
        target = hidden if invisible or lost >= len(chars) * 0.8 else shown
        target.add(_key(span["chars"][0][2], "".join(chr(c[0]) for c in span["chars"])))
    return hidden - shown                                  # fake-bold / shadow text is drawn twice


def visible_blocks(page) -> list:
    """page.get_text('dict') blocks without the hidden spans."""
    hidden = hidden_origins(page)
    blocks = []
    for b in page.get_text("dict")["blocks"]:
        if b.get("type") != 0:
            continue
        lines = []
        for line in b["lines"]:
            spans = [s for s in line["spans"] if _key(s["origin"], s["text"]) not in hidden]
            if spans:
                lines.append(dict(line, spans=spans))
        if lines:
            blocks.append(dict(b, lines=lines))
    return blocks


def visible_text(page) -> str:
    return "\n".join("".join(s["text"] for s in line["spans"]) for b in visible_blocks(page) for line in b["lines"])
