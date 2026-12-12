"""User settings, saved to data/settings.json (API keys never leave this PC except to the provider you choose)."""
import json
import os
import threading

from .config import DATA, LANGS, VIDEO_SIZES

FILE = DATA / "settings.json"
_lock = threading.Lock()

DEFAULTS = dict(
    provider="auto",        # see llm.PRESETS
    base_url="",            # empty = preset default
    api_key="",
    model="",               # empty = preset default / first available
    language="same",        # "same" = the document's own language, or a key of LANGS
    voice="auto",           # auto | female | male
    rate=0,                 # speaking speed, -30..30 (%)
    script_style="auto",    # auto | builtin | verbatim
    video_size="auto",      # a key of config.VIDEO_SIZES
    embed_model="",         # empty = automatic with Ollama
    use_notes=True,         # narrate PPTX speaker notes when present
    custom_prompt="",       # default "how to narrate" instructions for the AI writer
)


def get() -> dict:
    s = dict(DEFAULTS)
    try:
        s.update(json.loads(FILE.read_text(encoding="utf-8")))
    except Exception:
        pass
    return s


def public() -> dict:
    """Settings safe to send to the browser: the API key is replaced by a flag."""
    s = get()
    s["api_key_set"] = bool(s.pop("api_key"))
    return s


def save(patch: dict) -> dict:
    """Validate and merge a partial update. Omit 'api_key' to keep the stored key; send '' to remove it."""
    from . import llm
    s = get()
    if patch.get("provider") in llm.PRESETS:
        s["provider"] = patch["provider"]
    for k in ("base_url", "model", "embed_model"):
        if isinstance(patch.get(k), str):
            s[k] = patch[k].strip()
    if s["base_url"] and not s["base_url"].lower().startswith(("http://", "https://")):
        raise ValueError("Base URL must start with http:// or https://")
    if isinstance(patch.get("api_key"), str):
        s["api_key"] = patch["api_key"].strip()
    if patch.get("language") in LANGS or patch.get("language") == "same":
        s["language"] = patch["language"]
    if patch.get("voice") in ("auto", "female", "male"):
        s["voice"] = patch["voice"]
    if patch.get("script_style") in ("auto", "builtin", "verbatim"):
        s["script_style"] = patch["script_style"]
    if isinstance(patch.get("custom_prompt"), str):
        s["custom_prompt"] = patch["custom_prompt"].strip()[:1500]
    if patch.get("video_size") in VIDEO_SIZES:
        s["video_size"] = patch["video_size"]
    if "rate" in patch:
        s["rate"] = max(-30, min(30, int(patch["rate"])))
    if "use_notes" in patch:
        s["use_notes"] = bool(patch["use_notes"])
    with _lock:
        FILE.write_text(json.dumps(s, indent=2), encoding="utf-8")
        try:
            os.chmod(FILE, 0o600)
        except OSError:
            pass
    llm.reset_cache()
    return s
