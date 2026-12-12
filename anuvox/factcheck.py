"""Flag numbers that are spoken in the narration but appear nowhere in the document."""
import re
import unicodedata

_NUM = re.compile(r"\d+(?:[.,]\d+)*")


def numbers(text: str) -> set:
    text = "".join(str(unicodedata.digit(c)) if c.isdigit() else c for c in text)   # १२ -> 12
    return {n.replace(",", "") for n in _NUM.findall(text)}


def check(pages: list, scripts: list) -> list:
    known = set()
    for p in pages:
        known |= numbers(" ".join([p.get("title", ""), p.get("notes", "")] + [t for _, t in p.get("items", [])]))
    out = []
    for i, script in enumerate(scripts, 1):
        extra = sorted(numbers(script) - known)
        if extra:
            out.append(f"Page {i}: {', '.join(extra)} not found in the document")
    return out
