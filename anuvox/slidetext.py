"""Read only what is visible on a slide, in the order a presenter would explain it."""
import re
from collections import Counter

JUNK = re.compile(r"‹#›|<#>|^\s*\[[^\]]*\](\s*[·|,-]\s*\[[^\]]*\])*\s*$")


def _norm(t: str) -> str:
    return re.sub(r"\W+", "", t).lower()


def reading_order(shapes: list) -> list:
    """XY-cut: finish one column or row block before moving to the next."""
    if len(shapes) < 2:
        return shapes
    for pos, size in (("left", "width"), ("top", "height")):
        ordered = sorted(shapes, key=lambda s: (getattr(s, pos) or 0))
        end = 0
        for i, s in enumerate(ordered):
            if i and (getattr(s, pos) or 0) >= end:
                return reading_order(ordered[:i]) + reading_order(ordered[i:])
            end = max(end, (getattr(s, pos) or 0) + (getattr(s, size) or 0))
    return sorted(shapes, key=lambda s: (s.top or 0, s.left or 0))


def only_visible(slide: dict, page_text: str) -> dict:
    """Drop text that does not appear on the rendered page (hidden boxes, off-slide notes, placeholders)."""
    seen = _norm(page_text)
    if len(seen) < 20:                      # nothing to compare with
        ok = lambda t: not JUNK.search(t)
    else:
        def ok(t):
            words = [_norm(w) for w in t.split() if len(_norm(w)) > 2]
            return not JUNK.search(t) and (not words or sum(w in seen for w in words) >= len(words) * .6)
    return dict(slide, title=slide["title"] if ok(slide["title"]) else "",
                items=[(l, t) for l, t in slide["items"] if ok(t)])


def drop_repeated(pages: list) -> None:
    """Headers and footers repeated on most slides are not content."""
    if len(pages) < 4:
        return
    count = Counter(k for p in pages for k in {_norm(t) for _, t in p["items"]})
    for p in pages:
        p["items"] = [(l, t) for l, t in p["items"] if count[_norm(t)] < max(3, len(pages) * .6) or len(t) < 15]
