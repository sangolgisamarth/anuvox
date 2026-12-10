"""Small shared helpers: external tools, text cleanup, media duration."""
import re
import shutil
import subprocess
from pathlib import Path


def need(tool: str) -> str:
    """Return the path of an external tool or raise a friendly error."""
    path = shutil.which(tool)
    if not path:
        raise RuntimeError(f"'{tool}' was not found. Install it and restart (see README).")
    return path


def find_soffice():
    """Locate LibreOffice (used to render PPT/DOCX slides). Checks, in order: the ANUVOX_SOFFICE
    environment variable, PATH, then the usual install folders on Windows / macOS / Linux."""
    import glob
    import os
    env = os.environ.get("ANUVOX_SOFFICE", "").strip().strip('"')
    if env and Path(env).exists():
        return env
    for name in ("soffice", "soffice.exe", "libreoffice"):
        if shutil.which(name):
            return shutil.which(name)
    roots = [os.environ.get(k) for k in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "LOCALAPPDATA")]
    cands = [str(Path(r) / "LibreOffice" / "program" / "soffice.exe") for r in roots if r]
    cands += [str(Path(r) / "Programs" / "LibreOffice" / "program" / "soffice.exe") for r in roots[3:] if r]
    cands += [r"C:\Program Files\LibreOffice\program\soffice.exe",
              r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
              "/Applications/LibreOffice.app/Contents/MacOS/soffice",
              "/usr/bin/soffice", "/usr/local/bin/soffice", "/opt/libreoffice/program/soffice",
              "/snap/bin/libreoffice", "/var/lib/flatpak/exports/bin/org.libreoffice.LibreOffice"]
    cands += glob.glob("/opt/libreoffice*/program/soffice")
    for p in cands:
        if Path(p).exists():
            return p
    return None


def run(cmd: list) -> str:
    """Run a command, return stdout, raise RuntimeError with stderr tail on failure."""
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"{Path(cmd[0]).name} failed: {r.stderr[-600:]}")
    return r.stdout


def duration(path: Path) -> float:
    """Media duration in seconds (ffprobe)."""
    out = run([need("ffprobe"), "-v", "error", "-show_entries", "format=duration",
               "-of", "default=nw=1:nk=1", str(path)])
    return float(out.strip())


def clean(text: str) -> str:
    """Turn raw slide/page text into narration-friendly prose (adds pauses after short lines)."""
    lines = [l.strip() for l in text.replace("\r", "\n").split("\n") if l.strip()]
    out = []
    for line in lines:
        if len(line) < 90 and not re.search(r"[.!?:;,।]$", line):
            line += "."
        out.append(line)
    return re.sub(r"\s+", " ", " ".join(out)).strip()
