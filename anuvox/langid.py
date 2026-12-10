"""Detect the language of a document (returns a key of config.LANGS or None)."""
from .config import LANGS


def detect_language(text: str):
    sample = (text or "")[:3000]
    if len(sample.strip()) < 20:
        return None
    try:
        from langdetect import DetectorFactory, detect
        DetectorFactory.seed = 0
        code = detect(sample)
    except Exception:
        return None
    return code if code in LANGS else None
