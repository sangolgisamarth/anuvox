"""Speaker analysis: male/female detection from pitch and tone from loudness."""
import numpy as np

from .config import GENDER_PITCH_THRESHOLD


def estimate_f0(x: np.ndarray, sr: int = 16000):
    """Median fundamental frequency (Hz) of voiced frames via autocorrelation; None if unvoiced."""
    frame = hop = int(0.04 * sr)
    lo, hi = int(sr / 400), int(sr / 70)   # search 70-400 Hz
    f0s = []
    for i in range(0, len(x) - frame, hop):
        f = x[i:i + frame]
        if np.sqrt(np.mean(f * f)) < 0.01:   # too quiet
            continue
        f = f - f.mean()
        ac = np.correlate(f, f, "full")[frame - 1:]
        if ac[0] <= 0:
            continue
        k = int(np.argmax(ac[lo:hi])) + lo
        if ac[k] / ac[0] > 0.35:             # clearly periodic = voiced
            f0s.append(sr / k)
    return float(np.median(f0s)) if len(f0s) >= 4 else None


def decide_genders(f0s: list, thr: float = GENDER_PITCH_THRESHOLD) -> list:
    """Map pitches to 'f'/'m'. Ambiguous values use neighbours; unvoiced inherits the previous."""
    out, last = [], "f"
    for i, f in enumerate(f0s):
        if f is None:
            g = last
        else:
            if abs(f - thr) < 20:
                window = [v for v in f0s[max(0, i - 3):i + 4] if v]
                f = float(np.median(window))
            g = "f" if f >= thr else "m"
        out.append(g)
        last = g
    return out


def tone_params(ratio: float, text: str):
    """(rate %, pitch Hz) from relative loudness: energetic -> faster/higher, soft -> slower/lower."""
    if ratio > 1.35 or text.rstrip().endswith("!"):
        return 8, 3
    if ratio < 0.7:
        return -6, -2
    return 0, 0


def analyse_segments(segs: list, pcm: np.ndarray, gender: str = "auto", tone: str = "auto"):
    """Annotate each segment dict with 'g' (gender code), 'rate' and 'pitch'.
    pcm: 16 kHz mono int16 samples of the whole recording."""
    f0s, rmss = [], []
    for sg in segs:
        a = int(sg["start"] * 16000)
        b = int(min(sg["end"], sg["start"] + 10) * 16000)
        x = pcm[a:b].astype(np.float32) / 32768
        f0s.append(estimate_f0(x) if len(x) > 1000 else None)
        rmss.append(float(np.sqrt(np.mean(x * x))) if len(x) else 0.0)

    if gender in ("female", "male"):
        genders = ["f" if gender == "female" else "m"] * len(segs)
    else:
        genders = decide_genders(f0s)

    positive = [r for r in rmss if r > 0]
    median_rms = float(np.median(positive)) if positive else 1e-3
    for sg, g, r in zip(segs, genders, rmss):
        sg["g"] = g
        sg["rate"], sg["pitch"] = tone_params(r / median_rms, sg["text"]) if tone == "auto" else (0, 0)
    return genders
