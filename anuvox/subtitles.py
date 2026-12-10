"""SRT subtitle generation."""
import re


def srt_time(t: float) -> str:
    ms = int(max(t, 0) * 1000)
    return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"


def build_srt(segments) -> str:
    """segments: iterable of (start_sec, duration_sec, text).
    Each segment is split into sentences whose timing is proportional to their length."""
    lines, n = [], 1
    for start, dur, text in segments:
        sents = [s for s in re.split(r"(?<=[.!?।])\s+", text) if s.strip()]
        total = sum(len(s) for s in sents) or 1
        t = start
        for s in sents:
            d = max(dur - 0.3, 0.5) * len(s) / total
            lines.append(f"{n}\n{srt_time(t)} --> {srt_time(t + d)}\n{s}\n")
            t += d
            n += 1
    return "\n".join(lines)
