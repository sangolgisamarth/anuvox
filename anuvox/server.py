"""FastAPI web server: REST API + static UI."""
import json
import shutil
from pathlib import Path

from fastapi import Body, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import AUDIO_EXT, DATA, DOC_EXT, LANGS, STATIC, VIDEO_EXT, VIDEO_SIZES, WHISPER_MODELS
from . import llm, rag, settings
from .jobs import JOBS, create_job, delete_job, start_job
from .speech import list_voices_sync

app = FastAPI(title="Anuvox")
_voice_cache: dict = {}


@app.get("/api/languages")
def languages():
    return {k: {"name": v[0], "voices": v[3]} for k, v in LANGS.items()}


@app.post("/api/jobs/{jid}/ask")
def ask(jid: str, body: dict = Body(...)):
    question = str(body.get("question", "")).strip()[:1000]
    deck = DATA / jid / "deck.json"
    if jid not in JOBS or not deck.is_file():
        raise HTTPException(404, "No searchable text for this job. Generate the video again.")
    if not question:
        raise HTTPException(400, "Type a question.")
    try:
        return rag.answer(json.loads(deck.read_text(encoding="utf-8")), question)
    except Exception as e:
        raise HTTPException(502, f"The AI model failed: {e}")


@app.get("/api/video-sizes")
def video_sizes():
    return {k: (v[0] if k == "auto" else f"{v[0]} ({v[1]}×{v[2]})") for k, v in VIDEO_SIZES.items()}


@app.get("/api/script-engine")
def script_engine():
    model = llm.status()
    return {"ai_model": model, "default": f"AI ({model})" if model else "Built-in script writer"}


@app.get("/api/settings")
def get_settings():
    presets = {k: {"name": v["name"], "base": v["base"], "key": v["key"], "model": v["model"], "group": v["group"]}
               for k, v in llm.PRESETS.items()}
    return {"settings": settings.public(), "presets": presets}


@app.post("/api/settings")
def post_settings(patch: dict = Body(...)):
    try:
        settings.save(patch)
    except (ValueError, TypeError) as e:
        raise HTTPException(400, str(e))
    return settings.public()


def _form_cfg(body: dict) -> dict:
    keys = ("provider", "base_url", "api_key", "model")
    cfg = {k: body[k] for k in keys if isinstance(body.get(k), str)}
    if not cfg.get("api_key"):                       # untouched key box -> use the saved key
        cfg.pop("api_key", None)
    return cfg


@app.post("/api/llm/test")
def llm_test(body: dict = Body(...)):
    try:
        return {"ok": True, "message": llm.test(_form_cfg(body))}
    except Exception as e:
        return {"ok": False, "message": str(e) or e.__class__.__name__}


@app.post("/api/llm/models")
def llm_models(body: dict = Body(...)):
    try:
        return {"ok": True, "models": llm.list_models(_form_cfg(body))}
    except Exception as e:
        return {"ok": False, "models": [], "message": str(e) or e.__class__.__name__}


@app.get("/api/voices")
def voices():
    if not _voice_cache:
        _voice_cache.update(list_voices_sync())
    return _voice_cache


@app.post("/api/jobs")
async def post_job(
    file: UploadFile = File(None),
    text: str = Form(""),
    source_lang: str = Form("auto"),
    targets: str = Form(""),
    voices: str = Form("{}"),
    rate: int = Form(None),
    gender: str = Form(None),
    tone: str = Form("auto"),
    wmodel: str = Form("small"),
    bg: bool = Form(False),
    use_notes: bool = Form(None),
    script_style: str = Form(None),
    instructions: str = Form(""),
    video_size: str = Form(None),
    minutes: float = Form(0),
):
    cfg = settings.get()                      # anything not sent by the page comes from Settings
    targets = targets or cfg["language"]
    rate = cfg["rate"] if rate is None else rate
    gender = gender or cfg["voice"]
    use_notes = cfg["use_notes"] if use_notes is None else use_notes
    script_style = script_style or cfg["script_style"]
    video_size = video_size or cfg["video_size"]
    if video_size not in VIDEO_SIZES:
        raise HTTPException(400, "Unknown video size.")
    # saved default instructions + the ones typed for this video
    instructions = "\n".join(x.strip() for x in (cfg.get("custom_prompt", ""), instructions) if x.strip())[:2500]
    target_list = [t for t in targets.split(",") if t in LANGS or t == "same"]   # "same" = document's own language
    if not target_list or (source_lang != "auto" and source_lang not in LANGS):
        raise HTTPException(400, "Choose at least one valid language.")
    if wmodel not in WHISPER_MODELS:
        wmodel = "small"

    mode, fname, ext = "doc", "pasted_text.txt", ".txt"
    if file and file.filename:
        fname, ext = file.filename, Path(file.filename).suffix.lower()
        if ext in DOC_EXT:
            mode = "doc"
        elif ext in AUDIO_EXT | VIDEO_EXT:
            mode = "media"
        else:
            raise HTTPException(400, "Supported: PPTX PDF DOCX TXT PNG JPG | MP4 MKV MOV AVI WEBM | MP3 WAV M4A")
    elif not text.strip():
        raise HTTPException(400, "Upload a file or paste text.")

    job = create_job(fname, mode)
    src = DATA / job["id"] / f"input{ext}"
    if file and file.filename:
        with open(src, "wb") as f:                      # streamed: multi-GB videos are fine
            shutil.copyfileobj(file.file, f, 1024 * 1024)
    else:
        src.write_text(text, encoding="utf-8")

    start_job(job, src, _keep(job, dict(
        src_lang=source_lang if mode == "media" else (None if source_lang == "auto" else source_lang),
        targets=target_list, voices=json.loads(voices or "{}"), rate=max(-50, min(50, rate)),
        gender=gender if gender in ("auto", "female", "male") else "auto", tone=tone, wmodel=wmodel, bg=bg,
        use_notes=use_notes, instructions=instructions, video_size=video_size, minutes=min(max(minutes, 0), 30),
        script_style=script_style if script_style in ("auto", "builtin", "verbatim") else "auto")))
    return {"id": job["id"]}


def _keep(job: dict, opts: dict) -> dict:
    (DATA / job["id"] / "opts.json").write_text(json.dumps(opts), encoding="utf-8")
    return opts


@app.post("/api/jobs/{jid}/remake")
def remake(jid: str, body: dict = Body(...)):
    old, lang, scripts = DATA / jid, body.get("lang"), body.get("scripts")
    if jid not in JOBS or JOBS[jid]["mode"] != "doc" or not (old / "opts.json").is_file():
        raise HTTPException(404, "This video cannot be remade. Generate it again from the file.")
    if lang not in LANGS or not isinstance(scripts, list) or not all(isinstance(s, str) for s in scripts):
        raise HTTPException(400, "Invalid script.")
    source = next(old.glob("input.*"))
    job = create_job(JOBS[jid]["filename"], "doc")
    src = DATA / job["id"] / source.name
    shutil.copy(source, src)
    opts = json.loads((old / "opts.json").read_text(encoding="utf-8"))
    voices = opts["voices"]
    opts.update(targets=[lang], scripts=[s[:5000] for s in scripts], voices=voices)
    start_job(job, src, _keep(job, opts))
    return {"id": job["id"]}


@app.get("/api/jobs")
def list_jobs():
    rows = sorted(JOBS.values(), key=lambda j: j.get("created", 0), reverse=True)
    return [{"id": j["id"], "filename": j["filename"], "status": j["status"], "created": j.get("created", 0)}
            for j in rows]


@app.delete("/api/jobs/{jid}")
def remove_job(jid: str):
    if jid not in JOBS:
        raise HTTPException(404, "Unknown job")
    delete_job(jid)
    return {"ok": True}


@app.get("/api/jobs/{jid}")
def get_job(jid: str):
    if jid not in JOBS:
        raise HTTPException(404, "Unknown job")
    return JOBS[jid]


class JobFiles(StaticFiles):
    """Serves generated files only: data/ also holds settings.json with the API key."""
    async def get_response(self, path, scope):
        parts = Path(path).parts
        if len(parts) != 3 or parts[0] not in JOBS or parts[1] not in LANGS:
            raise HTTPException(404)
        return await super().get_response(path, scope)


app.mount("/files", JobFiles(directory=DATA), name="files")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")
