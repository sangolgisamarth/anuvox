"""Free Google Translate wrapper (deep-translator) with chunking, retries and parallelism."""
import re
import time
from concurrent.futures import ThreadPoolExecutor

from deep_translator import GoogleTranslator

from .config import LANGS


def translate(text: str, target: str) -> str:
    """Translate text (any length, auto-detected source) into `target` language code."""
    if not text.strip():
        return text
    chunks, cur = [], ""
    for sentence in re.split(r"(?<=[.!?।])\s+", text):
        if len(cur) + len(sentence) > 4000:   # Google limit is ~5000 chars
            chunks.append(cur)
            cur = ""
        cur += sentence + " "
    chunks.append(cur)

    out = []
    for chunk in chunks:
        if not chunk.strip():
            continue
        for attempt in range(4):
            try:
                out.append(GoogleTranslator(source="auto", target=target).translate(chunk.strip()))
                break
            except Exception:
                if attempt == 3:
                    raise
                time.sleep(1.5 * (attempt + 1))
    return " ".join(out)


def translate_many(texts: list, lang: str, workers: int = 6) -> list:
    """Translate many segments in parallel into language key `lang` (e.g. 'hi')."""
    code = LANGS[lang][1]
    with ThreadPoolExecutor(workers) as ex:
        return list(ex.map(lambda t: translate(t, code), texts))
