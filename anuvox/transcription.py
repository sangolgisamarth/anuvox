"""Local speech-to-text with faster-whisper (free, offline after the first model download)."""
import re
from pathlib import Path

from .utils import need, run


def extract_audio(src: Path, work: Path):
    """Return (16 kHz mono wav for Whisper, raw int16 file for analysis)."""
    ff = need("ffmpeg")
    wav, raw = work / "audio16k.wav", work / "audio16k.raw"
    run([ff, "-y", "-i", str(src), "-vn", "-ac", "1", "-ar", "16000", str(wav)])
    run([ff, "-y", "-i", str(wav), "-f", "s16le", str(raw)])
    return wav, raw


def merge_segments(segs) -> list:
    """Join Whisper fragments into natural sentences (<= 18 s) for better translation and speech."""
    out, cur = [], None
    for s in segs:
        text = s.text.strip()
        if not text:
            continue
        if (cur and s.start - cur["end"] < 0.7 and s.end - cur["start"] < 18
                and (cur["end"] - cur["start"] < 6 or not re.search(r"[.!?।]$", cur["text"]))):
            cur["text"] += " " + text
            cur["end"] = s.end
        else:
            if cur:
                out.append(cur)
            cur = dict(start=s.start, end=s.end, text=text)
    if cur:
        out.append(cur)
    return out


def transcribe(wav: Path, language, model_size: str, on_progress):
    """Transcribe with VAD. language=None -> auto-detect.
    on_progress(end_seconds) is called as segments are produced. Returns (segments, language)."""
    from faster_whisper import WhisperModel   # imported lazily: heavy
    model = WhisperModel(model_size, device="auto", compute_type="auto")
    gen, info = model.transcribe(str(wav), language=language, vad_filter=True, beam_size=5)
    raw = []
    for s in gen:
        raw.append(s)
        on_progress(s.end)
    return merge_segments(raw), info.language
