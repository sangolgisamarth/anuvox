"""FastAPI web server: REST API + static UI."""
import json
import shutil
from pathlib import Path

from fastapi import Body, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import AUDIO_EXT, DATA, DOC_EXT, LANGS, STATIC, VIDEO_EXT, WHISPER_MODELS
from . import llm, settings
from .jobs import JOBS, create_job, delete_job, start_job
from .speech import list_voices_sync

app = FastAPI(title="Anuvox")
_voice_cache: dict = {}


@app.get("/api/languages")
def languages():
    return {k: {"name": v[0], "voices": v[3]} for k, v in LANGS.items()}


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
):
    cfg = settings.get()                      # anything not sent by the page comes from Settings
    targets = targets or cfg["language"]
    rate = cfg["rate"] if rate is None else rate
    gender = gender or cfg["voice"]
    use_notes = cfg["use_notes"] if use_notes is None else use_notes
    script_style = script_style or cfg["script_style"]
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
            raise HTTPException(400, "Supported: PPTX PDF DOCX TXT | MP4 MKV MOV AVI WEBM | MP3 WAV M4A")
    elif not text.strip():
        raise HTTPException(400, "Upload a file or paste text.")

    job = create_job(fname, mode)
    src = DATA / job["id"] / f"input{ext}"
    if file and file.filename:
        with open(src, "wb") as f:                      # streamed: multi-GB videos are fine
            shutil.copyfileobj(file.file, f, 1024 * 1024)
    else:
        src.write_text(text, encoding="utf-8")

    start_job(job, src, dict(
        src_lang=source_lang if mode == "media" else (None if source_lang == "auto" else source_lang),
        targets=target_list, voices=json.loads(voices or "{}"), rate=max(-50, min(50, rate)),
        gender=gender if gender in ("auto", "female", "male") else "auto", tone=tone, wmodel=wmodel, bg=bg,
        use_notes=use_notes,
        script_style=script_style if script_style in ("auto", "builtin", "verbatim") else "auto"))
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


app.mount("/files", StaticFiles(directory=DATA), name="files")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")
