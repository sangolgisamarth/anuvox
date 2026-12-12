"""Document pipeline: upload -> auto-written narration script -> translate -> voice -> MP4/MP3/SRT."""
import asyncio
import json
import time
from pathlib import Path

from .config import LANGS, VIDEO_SIZES
from .extraction import extract_deck
from .factcheck import check
from .langid import detect_language
from .scriptwriter import write_script
from .speech import silence, tts, voice_for
from .subtitles import build_srt
from .translation import translate
from .utils import duration, need, run


def make_clip(image, audio: Path, dur: float, out: Path, size: tuple = (1280, 720)):
    """One video clip: still image (or dark background) + narration audio."""
    w, h = size
    vf = (f"scale={w}:{h}:force_original_aspect_ratio=decrease,"
          f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:black,setsar=1,format=yuv420p")
    src = (["-loop", "1", "-i", str(image)] if image
           else ["-f", "lavfi", "-i", f"color=c=0x1e293b:s={w}x{h}:r=25"])
    run([need("ffmpeg"), "-y", *src, "-i", str(audio), "-vf", vf, "-af", "apad", "-t", f"{dur:.2f}",
         "-r", "25", "-c:v", "libx264", "-tune", "stillimage", "-c:a", "aac",
         "-ar", "44100", "-ac", "2", "-b:a", "160k", str(out)])


def concat(files: list, out: Path, reencode_audio: bool = False):
    lst = out.with_suffix(".txt")
    paths = [Path(f).resolve().as_posix().replace("'", "'\\''") for f in files]     # folders like "Ravi's PC"
    lst.write_text("".join(f"file '{p}'\n" for p in paths), encoding="utf-8")
    codec = ["-c:a", "libmp3lame", "-q:a", "3"] if reencode_audio else ["-c", "copy"]
    run([need("ffmpeg"), "-y", "-f", "concat", "-safe", "0", "-i", str(lst), *codec, str(out)])
    lst.unlink()


def run_doc_job(job: dict, work: Path, src: Path, opts: dict):
    """opts: src_lang (None=auto), targets, voices, rate, gender, use_notes, script_style."""
    jid = job["id"]
    job["stage"] = "Reading document"
    _, width, height = VIDEO_SIZES[opts.get("video_size", "auto")]
    deck = extract_deck(src, work, opts["use_notes"], src_lang=opts["src_lang"], long_side=max(width, height))
    pages = deck["pages"]
    (work / "deck.json").write_text(json.dumps(                      # kept for questions about the document
        {"pages": [{k: p[k] for k in ("title", "items", "notes")} for p in pages]}), encoding="utf-8")
    job["pages"] = len(pages)
    targets = opts["targets"]
    total = len(pages) + len(targets) * (len(pages) * 2 + 1)
    done = 0

    # ---- 1) write the narration script automatically (in the document's language)
    sample = " ".join([deck["title"]] + [t for p in pages for _, t in p["items"]] +
                      [p["notes"] for p in pages])
    src_lang = opts["src_lang"] or detect_language(sample)
    job["stage"] = "Writing narration script"

    def slide_done():
        nonlocal done
        done += 1
        job["progress"] = int(done * 100 / total)
        job["stage"] = f"Writing narration script ({min(done, len(pages))}/{len(pages)})"

    if opts.get("scripts"):                                    # the user's edited script, read exactly
        if len(opts["scripts"]) != len(pages):
            raise RuntimeError("The edited script no longer matches the number of pages.")
        scripts, script_lang, engine = opts["scripts"], targets[0], "Edited by you"
    else:
        scripts, script_lang, engine = write_script(deck, src_lang, opts["script_style"], slide_done,
                                                    opts.get("instructions", ""), opts.get("minutes", 0))
    if deck.get("ocr_pages"):
        engine += f" · OCR read {deck['ocr_pages']} page(s)"
    if deck.get("unread_pages"):
        engine += f" · page(s) {', '.join(map(str, deck['unread_pages']))} need Tesseract OCR (not installed)"
    job["engine"] = engine
    job["detected"] = src_lang
    # "same" = explain in the document's own language (one-click default)
    targets = [(src_lang if src_lang in LANGS else "en") if t == "same" else t for t in targets]
    targets = list(dict.fromkeys(targets))
    gcode = "m" if opts["gender"] == "male" else "f"

    # ---- 2) per language: translate -> speak -> video
    for lang in targets:
        name = LANGS[lang][0]
        ldir = work / lang
        ldir.mkdir(exist_ok=True)
        voice = voice_for(lang, gcode, opts["voices"].get(lang))
        clips, audios, segs, script = [], [], [], []
        t = 0.0
        spoken, failed, tts_error = 0, 0, ""

        for i, pg in enumerate(pages, 1):
            job["stage"] = f"{name}: narrating page {i}/{len(pages)}"
            text = scripts[i - 1]
            if text and lang != script_lang:
                try:
                    text = translate(text, LANGS[lang][1])
                except Exception as e:
                    raise RuntimeError(f"Translation to {name} failed (check your internet and retry): {e}")
            script.append(text)

            audio = ldir / f"a_{i:03d}.mp3"
            ok = False
            if text.strip():
                for attempt in range(3):
                    try:
                        asyncio.run(tts(text, voice, opts["rate"], audio))
                        ok = audio.exists() and audio.stat().st_size > 0
                        if ok:
                            break
                    except Exception as e:
                        tts_error = str(e)
                        time.sleep(1 + attempt)
                spoken += ok
                failed += not ok
            if not ok:
                silence(audio, 3.0)
                text = ""
            d = duration(audio) + 0.5
            done += 1
            job["progress"] = int(done * 100 / total)

            job["stage"] = f"{name}: rendering slide {i}/{len(pages)}"
            clip = ldir / f"c_{i:03d}.mp4"
            make_clip(pg["image"], audio, d, clip, (width, height))
            clips.append(clip)
            audios.append(audio)
            segs.append((t, d, text))
            t += d
            done += 1
            job["progress"] = int(done * 100 / total)

        if failed and not spoken:
            raise RuntimeError("The voice service (edge-tts) failed on every page. Check your internet and run "
                               f"'pip install -U edge-tts'. Details: {tts_error or 'no audio returned'}")
        job["stage"] = f"{name}: assembling files"
        base = f"{Path(job['filename']).stem}_{lang}"
        srt = ldir / f"{base}.srt"
        srt.write_text(build_srt(segs), encoding="utf-8")
        mp3 = ldir / f"{base}.mp3"
        concat(audios, mp3, reencode_audio=True)
        joined = ldir / "joined.mp4"
        concat(clips, joined)
        mp4 = ldir / f"{base}.mp4"
        subs = ["-i", str(srt), "-c:s", "mov_text"] if srt.stat().st_size else []    # ffmpeg rejects an empty SRT
        run([need("ffmpeg"), "-y", "-i", str(joined), *subs, "-c:v", "copy", "-c:a", "copy",
             "-movflags", "+faststart", str(mp4)])
        for f in (*clips, *audios, joined):
            f.unlink(missing_ok=True)
        (ldir / f"{base}.txt").write_text("\n\n".join(script), encoding="utf-8")

        length = f"{int(t // 60)}:{int(t % 60):02d}"
        if opts.get("minutes") and t < opts["minutes"] * 60 * .75:
            length += " (shorter than asked: there is not enough content, or no AI model to expand it)"
        job["outputs"].append({
            "warnings": check(pages, script),
            "lang": lang, "name": name, "voice": voice, "script": script, "info": f"Length {length} · Script: {engine} · {width}×{height}" + (f" · {failed} page(s) have no voice" if failed else ""),
            "mp3": f"/files/{jid}/{lang}/{mp3.name}", "mp4": f"/files/{jid}/{lang}/{mp4.name}",
            "srt": f"/files/{jid}/{lang}/{srt.name}", "txt": f"/files/{jid}/{lang}/{base}.txt"})
        done += 1
        job["progress"] = int(done * 100 / total)
