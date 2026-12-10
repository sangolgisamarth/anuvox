"""Text-to-speech with free Microsoft Edge neural voices (edge-tts)."""
import asyncio
from pathlib import Path

import edge_tts

from .config import LANGS
from .utils import need, run


def voice_for(lang: str, gender_code: str, fixed: str = None) -> str:
    """Pick a voice: the user's fixed choice, else the female/male default for the language."""
    if fixed and fixed != "auto":
        return fixed
    return LANGS[lang][3][1 if gender_code == "m" else 0]


async def tts(text: str, voice: str, rate: int, out: Path, pitch: int = 0):
    """Synthesise one piece of text to an MP3 file. rate in %, pitch in Hz."""
    await edge_tts.Communicate(text, voice, rate=f"{rate:+d}%", pitch=f"{pitch:+d}Hz").save(str(out))


def silence(out: Path, secs: float = 2.0):
    run([need("ffmpeg"), "-y", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
         "-t", str(secs), "-c:a", "libmp3lame", str(out)])


async def tts_all(items: list, base_rate: int, progress, concurrency: int = 4):
    """Synthesise many items concurrently. Each item needs: tr, voice, rate, pitch, mp3.
    Sets item['ok']. `progress(fraction)` is called as items finish."""
    sem = asyncio.Semaphore(concurrency)
    done = {"n": 0}

    async def one(item):
        async with sem:
            item["ok"] = False
            for attempt in range(3):
                try:
                    await tts(item["tr"], item["voice"], base_rate + item["rate"], item["mp3"], item["pitch"])
                    if item["mp3"].exists() and item["mp3"].stat().st_size > 0:
                        item["ok"] = True
                        break
                except Exception:
                    await asyncio.sleep(1 + attempt)
            done["n"] += 1
            progress(done["n"] / len(items))

    await asyncio.gather(*[one(i) for i in items if i["tr"].strip()])


def list_voices_sync() -> dict:
    """All Edge voices per supported language (falls back to built-in defaults when offline)."""
    try:
        all_voices = asyncio.run(edge_tts.list_voices())
    except Exception:
        return {k: v[3] for k, v in LANGS.items()}
    out = {}
    for key, v in LANGS.items():
        prefix = v[2].split("-")[0]
        names = [x["ShortName"] for x in all_voices if x["Locale"].startswith(prefix + "-")]
        names.sort(key=lambda n: (not n.startswith(v[2]), n))
        out[key] = names or v[3]
    return out
