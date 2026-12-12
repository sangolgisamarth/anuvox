"""Video/audio dubbing pipeline of any length:
transcribe -> analyse speakers -> translate -> synthesise -> sync/mix -> mux into video."""
import asyncio
from pathlib import Path

import numpy as np

from .analysis import analyse_segments
from .config import LANGS, VIDEO_SIZES
from .mixer import place_and_mix
from .speech import tts_all, voice_for
from .subtitles import build_srt
from .transcription import extract_audio, transcribe
from .translation import translate_many
from .utils import duration, need, run

BG_FILTER = "[0:a]volume=0.12[b];[b][1:a]amix=inputs=2:duration=first,volume=2[a]"


def _mux_video(src: Path, master: Path, srt: Path, out: Path, total_dur: float, keep_bg: bool,
               size: tuple = None):
    """Replace the audio of `src` with the dubbed master (video stream is copied) + soft subtitles."""
    ff = need("ffmpeg")
    if keep_bg:
        amap = ["-filter_complex", BG_FILTER, "-map", "0:v:0", "-map", "[a]"]
    else:
        amap = ["-map", "0:v:0", "-map", "1:a"]
    tail = ["-map", "2", "-c:a", "aac", "-b:a", "192k", "-c:s", "mov_text",
            "-t", f"{total_dur:.3f}", "-movflags", "+faststart", str(out)]
    ins = [ff, "-y", "-i", str(src), "-f", "s16le", "-ar", "24000", "-ac", "1", "-i", str(master), "-i", str(srt)]
    scale, encode = [], ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p"]
    if size:
        w, h = size
        scale = ["-vf", f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1"]
    try:
        run(ins + amap + (scale + encode if size else ["-c:v", "copy"]) + tail)
    except RuntimeError:   # source codec not valid inside MP4 -> re-encode video
        run(ins + amap + scale + encode + tail)


def run_dub_job(job: dict, work: Path, src: Path, opts: dict):
    """opts: src_lang ('auto' or code), targets, voices, rate, gender, tone, wmodel, bg."""
    jid, ff = job["id"], need("ffmpeg")
    need("ffprobe")
    audio_only = src.suffix.lower() in {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg"}
    total_dur = duration(src)
    targets, voices = opts["targets"], opts["voices"]

    # 1) audio + transcription
    job.update(stage="Extracting audio", progress=1)
    wav, raw = extract_audio(src, work)
    pcm = np.memmap(raw, dtype=np.int16, mode="r")

    job["stage"] = f"Loading speech model '{opts['wmodel']}' (first run downloads it)"

    def on_progress(end):
        job["progress"] = min(35, 2 + int(33 * end / max(total_dur, 1)))
        job["stage"] = (f"Transcribing {int(end // 60)}:{int(end % 60):02} "
                        f"of {int(total_dur // 60)}:{int(total_dur % 60):02}")

    language = None if opts["src_lang"] == "auto" else opts["src_lang"]
    segs, detected = transcribe(wav, language, opts["wmodel"], on_progress)
    src_code = detected if opts["src_lang"] == "auto" else opts["src_lang"]
    if not segs:
        raise RuntimeError("No speech detected in this file.")
    job["pages"] = len(segs)

    # 2) speaker gender + tone
    job["stage"] = "Analysing speakers (male/female, tone)"
    genders = analyse_segments(segs, pcm, opts["gender"], opts["tone"])

    # 3) per target language
    count = len(targets)
    for li, lang in enumerate(targets):
        name = LANGS[lang][0]
        p0, span = 35 + 65 * li / count, 65 / count
        ldir = work / lang
        ldir.mkdir(exist_ok=True)
        fixed = voices.get(lang)

        job["stage"] = f"{name}: translating {len(segs)} segments"
        texts = [s["text"] for s in segs]
        trs = texts if lang == src_code else translate_many(texts, lang)
        job["progress"] = int(p0 + span * 0.1)

        items = [dict(start=s["start"], end=s["end"], tr=tr or "", rate=s["rate"], pitch=s["pitch"],
                      voice=voice_for(lang, s["g"], fixed), mp3=ldir / f"s_{i:05d}.mp3")
                 for i, (s, tr) in enumerate(zip(segs, trs))]

        job["stage"] = f"{name}: generating voices"
        asyncio.run(tts_all(items, opts["rate"], lambda f: job.__setitem__(
            "progress", int(p0 + span * (0.1 + 0.6 * f)))))

        job["stage"] = f"{name}: syncing and mixing audio"
        if not any(it.get("ok") for it in items):
            raise RuntimeError("The voice service (edge-tts) failed. Check your internet and run 'pip install -U edge-tts'.")
        master = place_and_mix(items, total_dur, ldir)
        job["progress"] = int(p0 + span * 0.85)

        base = f"{Path(job['filename']).stem}_{lang}_dub"
        srt = ldir / f"{base}.srt"
        srt.write_text(build_srt([(it["pos"], it["pos_dur"] + 0.3, it["tr"])
                                  for it in items if it.get("ok")]), encoding="utf-8")
        voice_mp3 = ldir / f"{base}.mp3"
        run([ff, "-y", "-f", "s16le", "-ar", "24000", "-ac", "1", "-i", str(master),
             "-c:a", "libmp3lame", "-q:a", "3", str(voice_mp3)])

        mp4_url = None
        if not audio_only:
            job["stage"] = f"{name}: building final video"
            mp4 = ldir / f"{base}.mp4"
            vs = opts.get("video_size", "auto")
            _mux_video(src, master, srt, mp4, total_dur, opts["bg"], None if vs == "auto" else VIDEO_SIZES[vs][1:])
            mp4_url = f"/files/{jid}/{lang}/{mp4.name}"

        (ldir / f"{base}.txt").write_text("\n\n".join(it["tr"] for it in items), encoding="utf-8")
        for f in ldir.glob("s_*.mp3"):
            f.unlink(missing_ok=True)
        master.unlink(missing_ok=True)

        if fixed and fixed != "auto":
            vlabel = fixed
        else:
            f_name = LANGS[lang][3][0].split("-")[2][:-6]
            m_name = LANGS[lang][3][1].split("-")[2][:-6]
            vlabel = f"Auto: {f_name} (F) / {m_name} (M)"
        job["outputs"].append({
            "lang": lang, "name": name, "voice": vlabel, "script": [it["tr"] for it in items],
            "mp4": mp4_url, "mp3": f"/files/{jid}/{lang}/{voice_mp3.name}",
            "srt": f"/files/{jid}/{lang}/{srt.name}", "txt": f"/files/{jid}/{lang}/{base}.txt",
            "info": f"{genders.count('f')} female / {genders.count('m')} male segments"})
        job["progress"] = int(p0 + span)

    del pcm
    for f in (wav, raw):
        f.unlink(missing_ok=True)
