"""Lay dubbed sentences onto a master audio track at the right times (disk-backed for long videos)."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from mutagen.mp3 import MP3

from .config import MAX_SPEEDUP
from .utils import need, run

SR = 24000


def place_and_mix(items: list, total_dur: float, ldir: Path, max_speedup: float = MAX_SPEEDUP) -> Path:
    """Fit each synthesised clip into its time slot (speeding up slightly if needed) and write
    a raw 24 kHz mono int16 master track to disk. Adds 'pos' and 'pos_dur' to each item.
    Items need: start, end, mp3, ok. Returns the master .raw path."""
    ff = need("ffmpeg")
    spoken = [it for it in items if it.get("ok")]
    for it in spoken:
        it["dur"] = MP3(str(it["mp3"])).info.length

    # 1) timing: tempo + start position (a cursor prevents overlaps, gaps absorb any drift)
    cursor = 0.0
    for idx, it in enumerate(spoken):
        nxt = spoken[idx + 1]["start"] if idx + 1 < len(spoken) else it["start"] + it["dur"] + 60
        slot = max(nxt - it["start"] - 0.1, it["end"] - it["start"], 0.5)
        it["tempo"] = min(max(it["dur"] / slot, 1.0), max_speedup)
        it["pos"] = max(it["start"], cursor)
        cursor = it["pos"] + it["dur"] / it["tempo"] + 0.05

    # 2) render clips (parallel) and add them into a memory-mapped master track
    n_samples = int((max(total_dur, cursor) + 5) * SR)
    master_path = ldir / "master.raw"
    master = np.memmap(master_path, dtype=np.int16, mode="w+", shape=(n_samples,))

    def convert(it):
        out = it["mp3"].with_suffix(".raw")
        cmd = [ff, "-y", "-i", str(it["mp3"])]
        if it["tempo"] > 1.01:
            cmd += ["-filter:a", f"atempo={it['tempo']:.3f}"]
        run(cmd + ["-ar", str(SR), "-ac", "1", "-f", "s16le", str(out)])
        data = np.fromfile(out, dtype=np.int16)
        out.unlink(missing_ok=True)
        return data

    with ThreadPoolExecutor(4) as ex:
        for b in range(0, len(spoken), 32):          # batches keep memory flat
            batch = spoken[b:b + 32]
            for it, pcm in zip(batch, ex.map(convert, batch)):
                a = int(it["pos"] * SR)
                e = min(a + len(pcm), n_samples)
                mixed = master[a:e].astype(np.int32) + pcm[:e - a]
                master[a:e] = np.clip(mixed, -32768, 32767).astype(np.int16)
                it["pos_dur"] = len(pcm) / SR
    master.flush()
    del master
    return master_path
