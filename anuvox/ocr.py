"""OCR with the Tesseract engine: for scanned PDFs, photos, and slides whose text is inside pictures."""
import csv
import io
import os
import shutil
import subprocess
from pathlib import Path

# app language -> Tesseract language code
TESS = {"en": "eng", "hi": "hin", "mr": "mar", "gu": "guj", "bn": "ben", "ta": "tam", "te": "tel", "kn": "kan",
        "ml": "mal", "ur": "urd", "es": "spa", "fr": "fra", "de": "deu", "ar": "ara", "ja": "jpn"}


def find_tesseract():
    env = os.environ.get("ANUVOX_TESSERACT", "").strip().strip('"')
    cands = [env, shutil.which("tesseract"), r"C:\Program Files\Tesseract-OCR\tesseract.exe",
             r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe", "/opt/homebrew/bin/tesseract"]
    return next((c for c in cands if c and Path(c).is_file()), None)


def languages(src_lang=None) -> str:
    exe = find_tesseract()
    out = subprocess.run([exe, "--list-langs"], capture_output=True, text=True)
    have = set((out.stdout + out.stderr).split())
    want = [TESS[src_lang], "eng"] if src_lang in TESS else ["eng", "hin", "mar"]
    return "+".join(dict.fromkeys(l for l in want if l in have)) or "eng"


def ocr_blocks(image: Path, src_lang=None) -> list:
    """Paragraph blocks of an image: [{lines, size, x0, y0}] in image pixels, in reading order."""
    r = subprocess.run([find_tesseract(), str(image), "stdout", "-l", languages(src_lang), "tsv"],
                       capture_output=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise RuntimeError(f"OCR failed: {r.stderr[-300:]}")
    paras = {}
    for w in csv.DictReader(io.StringIO(r.stdout), delimiter="\t", quoting=csv.QUOTE_NONE):
        text = (w.get("text") or "").strip()
        if w["level"] != "5" or not text or float(w["conf"]) < 40:
            continue
        lines = paras.setdefault((w["block_num"], w["par_num"]), {})
        lines.setdefault(w["line_num"], []).append(
            (text, int(w["left"]), int(w["top"]), int(w["width"]), int(w["height"])))
    blocks = []
    for lines in paras.values():
        words = [x for l in lines.values() for x in l]
        heights = sorted(x[4] for x in words)
        blocks.append(dict(lines=[" ".join(x[0] for x in l) for l in lines.values()],
                           widths=[l[-1][1] + l[-1][3] for l in lines.values()],
                           size=float(heights[len(heights) // 2]),
                           x0=min(x[1] for x in words), y0=min(x[2] for x in words)))
    return blocks
