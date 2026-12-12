"""Explain an English slide without any AI model, using its own structure; and fit scripts to a length."""
import re

WPM = 140


def _end(t: str) -> str:
    t = t.strip().rstrip(";,:")
    return t if re.search(r"[.!?]$", t) else t + "."


def _join(x: list) -> str:
    return x[0] if len(x) == 1 else ", ".join(x[:-1]) + " and " + x[-1]


def structured(title: str, items: list) -> bool:
    """True for slides with headings, highlighted figures or references (plain bullet lists read better as they are)."""
    return bool(re.search(r"references|bibliography", title, re.I)) or any(
        len(t.split()) <= 6 and (t.strip().isupper() and len(t) > 4 or re.match(r"[~₹$]?\s?\d[\d.,]*%", t.strip()))
        for _, t in items)


def explain(title: str, items: list) -> str:
    texts = [t.strip() for _, t in items if t.strip()]
    if re.search(r"references|bibliography", title, re.I):
        n = sum(bool(re.match(r"\[?\d+[\].)]", t)) for t in texts) or len(texts)
        heads = [t.lower() for t in texts if t.isupper() and len(t.split()) <= 4]
        return (f"This slide lists the sources behind the work, with about {n} entries"
                + (f", covering {_join(heads)}" if heads else "") + ". The full details are shown on screen.")
    out, short, i = [], [], 0

    def flush():
        if short:
            out.append(_end(("These include " if len(short) > 1 else "") + _join(short)))
            short.clear()

    while i < len(texts):
        t = texts[i]
        words = len(t.split())
        if words <= 3 and re.search(r"\d", t) and i + 1 < len(texts) and len(texts[i + 1].split()) > 4:
            flush()                                             # a highlighted figure and what it means
            out.append(f"One key figure is {t}. " + _end(texts[i + 1][0].upper() + texts[i + 1][1:]))
            i += 2
            continue
        if t.isupper() and words <= 6:                          # section heading inside the slide
            flush()
            out.append(f"Now, {t.lower().rstrip(':')}.")
        elif words <= 3 and not t.endswith("."):
            short.append(t)
        else:
            flush()
            out.append(_end(t))
        i += 1
    flush()
    return " ".join(out)


def fit(scripts: list, minutes: float) -> list:
    """Shorten to about `minutes` of speech by keeping whole sentences. It never pads."""
    total = sum(len(s.split()) for s in scripts)
    if not minutes or total <= minutes * WPM:
        return scripts
    ratio, out = minutes * WPM / total, []
    for s in scripts:
        kept, n = [], 0
        for sent in re.split(r"(?<=[.!?।])\s+", s):
            if len(kept) >= 2 and n + len(sent.split()) > len(s.split()) * ratio:
                break
            kept.append(sent)
            n += len(sent.split())
        out.append(" ".join(kept))
    return out
