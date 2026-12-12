"""Optional AI script writer. Works with local servers (Ollama, LM Studio, vLLM) or any cloud API.

Providers speak one of three protocols: Ollama's native API, the OpenAI-compatible API
(LM Studio, vLLM, OpenAI, Gemini, OpenRouter, Groq, any custom server) or Anthropic's API.
"""
import json
import os
import time
import urllib.request

from . import settings

# key -> name, protocol, default base URL, key needed?, default model ("" = pick automatically), group
PRESETS = {
    "auto":       dict(name="Auto (use Ollama if it is running)", kind="ollama", base="http://127.0.0.1:11434", key=False, model="", group="Auto"),
    "builtin":    dict(name="No AI – built-in script writer", kind="none", base="", key=False, model="", group="Auto"),
    "ollama":     dict(name="Ollama", kind="ollama", base="http://127.0.0.1:11434", key=False, model="", group="Local"),
    "lmstudio":   dict(name="LM Studio", kind="openai", base="http://127.0.0.1:1234/v1", key=False, model="", group="Local"),
    "vllm":       dict(name="vLLM", kind="openai", base="http://127.0.0.1:8000/v1", key="optional", model="", group="Local"),
    "openai":     dict(name="OpenAI", kind="openai", base="https://api.openai.com/v1", key=True, model="gpt-4o-mini", group="Cloud"),
    "anthropic":  dict(name="Anthropic (Claude)", kind="anthropic", base="https://api.anthropic.com", key=True, model="claude-haiku-5-5", group="Cloud"),
    "gemini":     dict(name="Google Gemini", kind="openai", base="https://generativelanguage.googleapis.com/v1beta/openai", key=True, model="gemini-2.0-flash", group="Cloud"),
    "openrouter": dict(name="OpenRouter", kind="openai", base="https://openrouter.ai/api/v1", key=True, model="", group="Cloud"),
    "groq":       dict(name="Groq", kind="openai", base="https://api.groq.com/openai/v1", key=True, model="llama-3.1-8b-instant", group="Cloud"),
    "custom":     dict(name="Custom (OpenAI-compatible)", kind="openai", base="", key="optional", model="", group="Other"),
}
PREFERRED = ["qwen2.5:7b", "qwen2.5:3b", "llama3.1:8b", "llama3.2:3b", "gemma2:2b", "llama3.2:1b", "mistral:7b"]
_cache = {"t": 0.0, "sig": None, "model": None}


def reset_cache():
    _cache.update(t=0.0, sig=None, model=None)


def _cfg(override: dict | None = None) -> dict:
    s = {**settings.get(), **(override or {})}
    p = PRESETS.get(s["provider"], PRESETS["auto"])
    host = os.environ.get("OLLAMA_HOST", "").strip()
    default_base = (host if host.startswith("http") else f"http://{host}") if host and p["kind"] == "ollama" else p["base"]
    return dict(provider=s["provider"], kind=p["kind"], base=(s["base_url"] or default_base).rstrip("/"),
                key=s["api_key"], model=s["model"] or os.environ.get("ANUVOX_LLM", "") or p["model"],
                needs_key=p["key"] is True)


def _http(method, url, body=None, headers=None, timeout=10):
    data = json.dumps(body).encode() if body is not None else None
    h = {"Content-Type": "application/json", "User-Agent": "anuvox", **(headers or {})}
    req = urllib.request.Request(url, data, h, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def _auth(c):
    if c["kind"] == "anthropic":
        return {"x-api-key": c["key"], "anthropic-version": "2023-06-01"}
    return {"Authorization": f"Bearer {c['key']}"} if c["key"] else {}


def list_models(override: dict | None = None) -> list:
    """Model names offered by the configured provider (raises on connection problems)."""
    c = _cfg(override)
    if c["kind"] == "none":
        return []
    if c["kind"] == "ollama":
        names = [m["name"] for m in _http("GET", f"{c['base']}/api/tags", timeout=4).get("models", [])]
        return [n for n in names if "embed" not in n]
    url = f"{c['base']}/v1/models?limit=100" if c["kind"] == "anthropic" else f"{c['base']}/models"
    return [m["id"] for m in _http("GET", url, headers=_auth(c), timeout=10).get("data", [])]


def embed(texts: list):
    """Embedding vectors from the configured provider, or None (not available / not configured)."""
    c, wanted = _cfg(), settings.get().get("embed_model", "")
    try:
        if c["kind"] == "ollama":
            names = [m["name"] for m in _http("GET", f"{c['base']}/api/tags", timeout=4).get("models", [])]
            model = wanted or next((n for n in names if "embed" in n or "bge" in n), "")
            if not model:
                return None
            url, key = f"{c['base']}/api/embed", "embeddings"
        elif c["kind"] == "openai" and wanted:
            model, url, key = wanted, f"{c['base']}/embeddings", "data"
        else:
            return None
        out = []
        for i in range(0, len(texts), 32):
            r = _http("POST", url, dict(model=model, input=texts[i:i + 32]), _auth(c), 120)[key]
            out += [x["embedding"] for x in r] if key == "data" else r
        return out if len(out) == len(texts) else None
    except Exception:
        return None


def status():
    """Name of the model that will write scripts, or None (-> built-in writer)."""
    c = _cfg()
    if c["kind"] == "none" or (c["needs_key"] and not c["key"]):
        return None
    sig = (c["provider"], c["base"], c["model"], bool(c["key"]))
    if _cache["sig"] == sig and time.time() - _cache["t"] < 15:
        return _cache["model"]
    model = None
    try:
        if c["kind"] == "ollama":
            names = list_models()
            model = (c["model"] if c["model"] in names else
                     next((p for p in PREFERRED if p in names), names[0] if names else None))
        elif c["model"]:
            model = c["model"]                      # cloud / explicit model: no probing needed
        else:
            names = list_models()                   # local server without a chosen model: use the first loaded
            model = names[0] if names else None
    except Exception:
        model = None
    _cache.update(t=time.time(), sig=sig, model=model)
    return model


def generate(system: str, prompt: str, model: str, timeout: int = 180, override: dict | None = None) -> str:
    c = _cfg(override)
    if c["kind"] == "ollama":
        r = _http("POST", f"{c['base']}/api/generate", dict(
            model=model, system=system, prompt=prompt, stream=False,
            options={"temperature": 0.4, "num_predict": 1200, "num_ctx": 8192}), timeout=timeout)
        return r.get("response", "").strip()
    if c["kind"] == "anthropic":
        r = _http("POST", f"{c['base']}/v1/messages", dict(
            model=model, max_tokens=2000, system=system,
            messages=[{"role": "user", "content": prompt}]), _auth(c), timeout)
        return "".join(b.get("text", "") for b in r.get("content", [])).strip()
    r = _http("POST", f"{c['base']}/chat/completions", dict(
        model=model, temperature=0.4, max_tokens=1500,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": prompt}]), _auth(c), timeout)
    return (r["choices"][0]["message"].get("content") or "").strip()


def test(override: dict | None = None) -> str:
    """Send a tiny prompt; returns the model's reply or raises with the provider's error."""
    c = _cfg(override)
    if c["kind"] == "none":
        return "Built-in writer needs no connection."
    model = c["model"]
    if not model:
        names = list_models(override)
        if not names:
            raise RuntimeError("Connected, but the server has no model loaded.")
        model = names[0]
    return f"{model}: " + generate("Reply with the single word OK.", "Say OK.", model, timeout=40, override=override)[:60]
