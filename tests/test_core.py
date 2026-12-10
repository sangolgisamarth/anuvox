"""Offline unit tests (no internet needed). Run:  python -m pytest -q"""
import shutil
import subprocess
from types import SimpleNamespace

import numpy as np
import pytest

from anuvox.analysis import decide_genders, estimate_f0, tone_params
from anuvox.config import LANGS
from anuvox.speech import voice_for
from anuvox.subtitles import build_srt, srt_time
from anuvox.transcription import merge_segments
from anuvox.utils import clean

SR = 16000


def _voice(f0, secs=2):
    t = np.arange(SR * secs) / SR
    return (sum(np.sin(2 * np.pi * f0 * h * t) / h for h in range(1, 12)) * 0.1).astype(np.float32)


def test_pitch_estimation():
    assert abs(estimate_f0(_voice(110)) - 110) < 6
    assert abs(estimate_f0(_voice(220)) - 220) < 8
    assert estimate_f0(np.zeros(SR, dtype=np.float32)) is None


def test_gender_decision():
    assert decide_genders([110, None, 220, 100]) == ["m", "m", "f", "m"]


def test_tone():
    assert tone_params(1.6, "ok") == (8, 3)
    assert tone_params(0.5, "ok") == (-6, -2)
    assert tone_params(1.0, "Wow!") == (8, 3)
    assert tone_params(1.0, "ok") == (0, 0)


def test_voice_selection():
    assert voice_for("hi", "f") == "hi-IN-SwaraNeural"
    assert voice_for("hi", "m") == "hi-IN-MadhurNeural"
    assert voice_for("mr", "m", "auto") == "mr-IN-ManoharNeural"
    assert voice_for("mr", "m", "mr-IN-AarohiNeural") == "mr-IN-AarohiNeural"
    assert all(len(v[3]) == 2 for v in LANGS.values())


def test_srt():
    assert srt_time(3661.5) == "01:01:01,500"
    srt = build_srt([(1.0, 4.0, "Hello there. Second sentence.")])
    assert srt.count("-->") == 2 and srt.startswith("1\n00:00:01,000")


def test_merge_segments():
    seg = lambda a, b, t: SimpleNamespace(start=a, end=b, text=t)
    out = merge_segments([seg(0, 2, "Hello"), seg(2.2, 4, "world."), seg(10, 12, "New one.")])
    assert len(out) == 2 and out[0]["text"] == "Hello world."


def test_clean_adds_pauses():
    assert clean("Title\nSome bullet\n") == "Title. Some bullet."


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg required")
def test_place_and_mix(tmp_path):
    from anuvox.mixer import place_and_mix
    items = []
    for i, (st, en, ln) in enumerate([(1, 4, 2.5), (5, 7, 4.0), (7.5, 10, 2.0)]):
        p = tmp_path / f"s_{i}.mp3"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                        f"sine=f={300 + i * 100}:d={ln}", "-ar", "24000", "-ac", "1", str(p)], check=True)
        items.append(dict(start=st, end=en, tr="x", mp3=p, ok=True))
    master = place_and_mix(items, 12, tmp_path)
    assert items[0]["pos"] == 1                      # starts on time
    assert 1.0 < items[1]["tempo"] <= 1.45           # too-long clip is sped up, capped
    assert items[2]["pos"] >= items[1]["pos"] + items[1]["pos_dur"]   # no overlap
    assert master.stat().st_size >= 12 * 24000 * 2


def test_api_basics():
    from fastapi.testclient import TestClient
    from anuvox.server import app
    c = TestClient(app)
    assert len(c.get("/api/languages").json()) == len(LANGS)
    assert c.get("/").status_code == 200
    assert c.post("/api/jobs", data={"targets": "hi"}).status_code == 400      # nothing to process
    assert c.get("/api/jobs/nope").status_code == 404
