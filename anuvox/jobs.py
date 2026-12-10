"""Job registry (persisted to data/<id>/job.json so history survives restarts) and background execution."""
import json
import shutil
import threading
import time
import traceback
import uuid
from pathlib import Path

from .config import DATA
from .documents import run_doc_job
from .dubbing import run_dub_job
from .utils import need

JOBS: dict = {}


def _save(job: dict):
    try:
        (DATA / job["id"] / "job.json").write_text(json.dumps(job), encoding="utf-8")
    except Exception:
        pass


def load_history():
    for f in DATA.glob("*/job.json"):
        try:
            j = json.loads(f.read_text(encoding="utf-8"))
            if j.get("status") in ("done", "error"):
                JOBS[j["id"]] = j
        except Exception:
            pass


def create_job(filename: str, mode: str) -> dict:
    jid = uuid.uuid4().hex[:10]
    (DATA / jid).mkdir(parents=True)
    job = dict(id=jid, status="running", stage="Queued", progress=0, outputs=[],
               filename=filename, error=None, mode=mode, created=time.time())
    JOBS[jid] = job
    return job


def delete_job(jid: str):
    if jid in JOBS and JOBS[jid]["status"] != "running":
        JOBS.pop(jid)
        shutil.rmtree(DATA / jid, ignore_errors=True)


def _run(job: dict, src: Path, opts: dict):
    try:
        need("ffmpeg")
        need("ffprobe")
        work = DATA / job["id"]
        (run_dub_job if job["mode"] == "media" else run_doc_job)(job, work, src, opts)
        job.update(status="done", stage="Finished", progress=100)
    except Exception as e:                       # report to the UI instead of crashing the thread
        traceback.print_exc()
        job.update(status="error", error=str(e))
    _save(job)


def start_job(job: dict, src: Path, opts: dict):
    threading.Thread(target=_run, args=(job, src, opts), daemon=True).start()


load_history()
