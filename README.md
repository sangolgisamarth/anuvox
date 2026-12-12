# Anuvox

> **Every language. Your voice.**

*Anuvox* = *anuvaad* (translation) + *vox* (voice).

Local, free, no-login software that **dubs videos into other languages** and **turns documents and slides into narrated videos** — with natural Indian voices.

| Input | Output |
|---|---|
| Video or audio of any length (MP4, MKV, MOV, AVI, WEBM, MP3, WAV, M4A…) | Dubbed MP4 / MP3, SRT subtitles, translated script |
| PPTX, PDF, DOCX, TXT or pasted text | **Auto-written narration script** → narrated MP4 (slides + voice), MP3, SRT subtitles, script |

**Languages:** English (Indian accent), Hindi, Marathi, Gujarati, Bengali, Tamil, Telugu, Kannada, Malayalam, Urdu, Spanish, French, German, Arabic, Japanese. Generate several languages in one run.

---

## Features

- **Upload → finished video, no typing** – for slides and documents the app reads each slide's *structure* (title, bullets, sub-bullets, tables, speaker notes) and **writes the narration script for you**: a welcome, smooth transitions between slides, bullets turned into flowing sentences, and a closing line. See [Automatic script writer](#automatic-script-writer).
- **Long videos** – uploads are streamed to disk, audio is mixed on a disk-backed track and the video stream is copied (not re-encoded), so multi-hour files work without exhausting RAM.
- **Automatic male / female voices** – each sentence's pitch selects the matching voice (e.g. Hindi *Madhur* / *Swara*). Override with *Always male / female* or pick any specific voice.
- **Automatic tone** – excited/loud speech gets a slightly faster, higher voice; soft speech gets a slower, lower one.
- **Time-synced dubbing** – every sentence is fitted into its original time slot (speed-up capped at 1.45×) so lips and scenes stay roughly aligned.
- **Auto language detection** of the source speech.
- **Subtitles** – SRT file plus a soft subtitle track inside the MP4.
- **PPTX speaker notes** are narrated when present.
- **100 % free tooling** – Whisper (local), Microsoft Edge neural voices, Google Translate, FFmpeg, LibreOffice.

## How it works

```
VIDEO / AUDIO                                   DOCUMENT
     │                                              │
 FFmpeg: extract 16 kHz audio                  LibreOffice → PDF → page images
     │                                         + structure (title/bullets/notes)
 faster-whisper: transcribe + auto language          │
     │                                         scriptwriter: auto-write narration
 analysis: pitch → male/female, loudness → tone  (built-in or optional local AI)
     │                                              │
     └──────────► deep-translator (Google) ◄────────┘
                          │
                 edge-tts neural voices
                          │
        mixer: fit to timing → master track      FFmpeg: slide + audio clips
                          │                              │
                 FFmpeg: mux into video          concat → MP4 / MP3 / SRT
```

## Project structure

```
anuvox/
├── main.py                  # entry point (starts the web server)
├── requirements.txt         # runtime dependencies
├── requirements-dev.txt     # + test dependencies
├── run.bat / run.sh         # one-click setup + start (Windows / macOS-Linux)
├── static/
│   └── index.html           # web UI
├── anuvox/
│   ├── config.py            # paths, languages, voices, limits
│   ├── server.py            # FastAPI routes (/api/jobs, /api/voices, ...)
│   ├── jobs.py              # job registry + background threads
│   ├── extraction.py        # PPTX/PDF/DOCX/TXT → structured deck (title, bullets, notes)
│   ├── scriptwriter.py      # automatic narration script (EN/HI/MR packs, notes, AI)
│   ├── llm.py               # optional local AI client (Ollama)
│   ├── langid.py            # document language detection
│   ├── documents.py         # document → script → narrated video pipeline
│   ├── dubbing.py           # video/audio dubbing pipeline
│   ├── transcription.py     # audio extraction + Whisper + sentence merging
│   ├── analysis.py          # gender (pitch) and tone (loudness) detection
│   ├── translation.py       # chunked, retrying, parallel translation
│   ├── speech.py            # edge-tts synthesis + voice selection
│   ├── mixer.py             # timing fit + disk-backed master audio track
│   ├── subtitles.py         # SRT builder
│   └── utils.py             # ffmpeg/ffprobe helpers, text cleanup
├── tests/
│   ├── test_core.py         # pipeline unit tests
│   └── test_scriptwriter.py # script writer + extraction tests
└── data/                    # generated outputs (created automatically)
```

## Requirements

| Tool | Needed for | Install |
|---|---|---|
| Python 3.10+ | everything | python.org |
| FFmpeg (on PATH) | everything | Windows `winget install Gyan.FFmpeg` · macOS `brew install ffmpeg` · Ubuntu `sudo apt install ffmpeg` |
| LibreOffice | PPTX / PPT / DOCX / DOC / ODP, so the video shows your original slides exactly. **PDFs need no LibreOffice** and keep their look as-is | Windows `winget install TheDocumentFoundation.LibreOffice` · macOS `brew install --cask libreoffice` · Ubuntu `sudo apt install libreoffice` |
| Tesseract OCR | scanned PDFs, photos, text inside pictures | Windows `winget install UB-Mannheim.TesseractOCR` (tick Hindi / Marathi in the installer) · macOS `brew install tesseract tesseract-lang` · Ubuntu `sudo apt install tesseract-ocr tesseract-ocr-hin tesseract-ocr-mar`. Custom path: `ANUVOX_TESSERACT` |
| Internet | voices + translation + first model download | — |

Check FFmpeg with `ffmpeg -version`.

## Quick start

**Windows:** double-click `run.bat`  
**macOS / Linux:** `./run.sh`

Or manually:

```bash
python -m venv venv
venv\Scripts\activate            # macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
python main.py
```

The browser opens at <http://127.0.0.1:8000>. Options: `python main.py --port 9000 --no-browser`.

## Automatic script writer

You never have to write a script. For slides and documents the app does it in three steps:

1. **Understand the structure** – PPTX files are read natively (title placeholder, bullets, sub-bullet levels, tables; footers and slide numbers are ignored). PDFs/DOCX are analysed by font size to find titles and body text. Plain text is split into scenes at headings.
2. **Write the narration** – for example, the slide *"Why Voice AI? • Fast performance • Low cost • Easy setup"* becomes:
   > *Let's begin with Why Voice AI. Key points include fast performance, low cost, and easy setup.*

   Slide 1 gets a welcome, the last slide a closing line, long bullet lists get sequence words (*First… Next… Finally…*), sub-bullets are folded into their parent, and symbols/links are made speakable (`80%` → "80 percent", `e.g.` → "for example", URLs removed). **If a PPTX slide has speaker notes, the notes are used as the script** (you already wrote it).
3. **Translate and voice it** – the script is written in the document's own language (auto-detected; English, Hindi and Marathi have native phrase packs) and then translated to every language you selected.

| Script writer setting | What it does |
|---|---|
| **Auto** (default) | Local AI if available, otherwise the built-in writer |
| **Built-in only** | Fast, offline, predictable rule-based writer |
| **Read exactly** | Reads the slide text as written, without adding intro/transitions |

The generated script is shown under each result (*View narration script*) and downloadable as a text file.

### Optional: better flow with a free local AI

The built-in writer needs no setup. For more natural, "human presenter" wording you can add a free local model through [Ollama](https://ollama.com):

```bash
ollama pull qwen2.5:7b      # or llama3.2:3b for low-RAM PCs
```

Keep Ollama running; the app detects it automatically (the UI shows *"Auto will use: Local AI (model)"*). It only rewrites slide content — it is told not to invent facts — and any slide it fails on falls back to the built-in writer. Expect roughly 10–30 s per slide on CPU. Use `ANUVOX_LLM=model:tag` to pick a specific model.

## Settings & AI providers

The main screen is a simple chat: **attach a PPT or document and the video is generated automatically**. Everything else lives in **⚙ Settings**.

**AI model tab** – choose who writes the narration script (the built-in writer works with no setup):

| Provider | Type | Default address | API key |
|---|---|---|---|
| Auto | Ollama if running | `http://127.0.0.1:11434` | – |
| Ollama | local | `http://127.0.0.1:11434` | – |
| LM Studio | local (OpenAI-compatible) | `http://127.0.0.1:1234/v1` | – |
| vLLM | local (OpenAI-compatible) | `http://127.0.0.1:8000/v1` | optional |
| OpenAI · Gemini · OpenRouter · Groq | cloud (OpenAI-compatible) | built in | required |
| Anthropic (Claude) | cloud | `https://api.anthropic.com` | required |
| Custom | any OpenAI-compatible server | your URL | optional |

Use **Fetch models** to list what the server offers and **Test connection** before saving. Keys are stored only in `data/settings.json` (git-ignored, owner-only permissions) and are sent only to the provider you picked; cloud providers do receive your slide text. If the AI fails on a slide, the built-in writer covers it.

**Video & voice tab** – output language (default: the document's own), voice, speed, script style, speaker notes.

History of generated videos is kept in the sidebar and survives restarts.

## Document search (RAG) and questions

With an AI model connected, the writer looks up related passages from the whole document for each page. Search combines keywords with embeddings when available (`ollama pull nomic-embed-text`, or set an embedding model in Settings). After a video is made, tick **Ask about this document** in Settings to ask questions; answers cite page numbers. Without an AI model you get the closest passages.

## Check and edit before you share

Numbers spoken in the narration that are not in your document are flagged under the video (this checks digits only, not wording or meaning). Open **Edit narration script**, correct any page and click **Remake video with my edits**.

## Video size

Pick it in Settings → Video & voice: 16:9 (480p / 720p / 1080p), 9:16 vertical, 1:1 square or 4:5. Pages keep their shape, with black bars where needed. **Auto** = 720p for documents, original size for dubbed videos.

## Using the app

1. **Drop a file** (video, audio or document) or paste text.
2. Choose the **source language** (Auto-detect is fine) and tick one or more **output languages**.
3. Set **Voice** (Auto matches each speaker), **Tone**, **Speed**, and for video **Transcription accuracy**.
4. For documents, leave **Script writer** on Auto. Click **Generate** and watch progress. Play results in the page or download MP4 / MP3 / SRT / script.

Results are also saved on disk in `data/<job-id>/<language>/`.

### Options

| Option | Values | Notes |
|---|---|---|
| Script writer | Auto / Built-in only / Read exactly | See above |
| Voice | Auto / Always female / Always male | Auto = per-sentence pitch detection (video) or female (documents) |
| Per-language voice | Auto or any Edge voice | Overrides gender logic for that language |
| Tone | Auto / Neutral | Auto adjusts rate and pitch to the speaker's energy |
| Speed | −30 % … +30 % | Base speaking rate |
| Transcription accuracy | Fast (base) / Balanced (small) / Best (medium) | Use **medium** for Indian-language source audio |
| Keep original audio | on/off | Mixes original sound at 12 % under the dub |
| Use PPTX notes | on/off | Narrate speaker notes instead of slide text |

## Performance guide

| Model | Download | Speed on a typical CPU | Accuracy |
|---|---|---|---|
| base | ~75 MB | fastest | okay for clear English |
| small | ~250 MB | roughly 2–4× faster than real time | good (default) |
| medium | ~1.5 GB | slower | best for Hindi / Marathi etc. |

A 2-hour video typically takes about 1–2 hours end to end on CPU (transcription dominates); a GPU is much faster. Keep the computer awake and the app running during long jobs.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

Tests run offline and cover pitch/gender detection, tone, voice selection, subtitles, sentence merging, timing/mixing, API basics, PPTX/PDF/text extraction, script writing (English/Hindi/Marathi) and the local-AI fallback logic.

## Troubleshooting

| Problem | Fix |
|---|---|
| `'ffmpeg' was not found` | Install FFmpeg and reopen the terminal so PATH updates |
| `LibreOffice not found` | Install it, **restart Anuvox**; if installed in a custom folder set `ANUVOX_SOFFICE` to the full path of `soffice.exe`. Or upload a PDF |
| `No readable text found` | Install Tesseract OCR (see Requirements), or use a clearer scan |
| Translation errors / timeouts | Free Google endpoint rate-limited you; wait a minute and retry (retries are automatic) |
| First run seems stuck at "Loading speech model" | The Whisper model is downloading — wait |
| Out-of-memory with `medium` | Use `small` or `base` |
| Wrong male/female voice on a clip | Set Voice to *Always male/female*, or choose a fixed voice per language |

## Limitations

- Voices are neural but still synthetic; expect good quality, not a human actor. Paid services (e.g. ElevenLabs) sound more natural.
- Gender/tone detection is pitch- and loudness-based. It does not identify individual speakers, so two people of the same gender share one voice.
- *Keep original audio* leaves the original speech faintly audible (no vocal/background separation).
- Machine translation can be imperfect; review the downloaded script for important content.
- The built-in writer rearranges and connects your slide content; it does not research or add new facts. Only the optional local AI rewrites more freely.
- Title cards for plain `.txt` input show text only for Latin scripts (Hindi/Marathi text files still get correct audio, subtitles and numbered cards).
- OCR quality depends on the scan; handwriting is not reliable
- No lip-sync, no voice cloning.
- Edge voices and Google Translate are free online services without an SLA.

## Responsible use

Only dub or narrate content you own or are licensed to adapt. Do not use the output to impersonate real people or to mislead. Voice cloning is intentionally not included.

## Roadmap

Editable script before rendering · speaker diarization (distinct voices per person) · vocal/background separation · per-sentence script editor · local TTS fallback (Piper) · batch queue.
