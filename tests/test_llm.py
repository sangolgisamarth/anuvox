"""Settings + multi-provider AI client, tested against a tiny fake local server (no internet)."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from anuvox import llm, settings

SEEN = []


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _send(self, obj):
        b = json.dumps(obj).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        SEEN.append(("GET", self.path, dict(self.headers)))
        if self.path.startswith("/api/tags"):
            self._send({"models": [{"name": "llama3.2:3b"}, {"name": "nomic-embed-text"}]})
        else:
            self._send({"data": [{"id": "model-a"}, {"id": "model-b"}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        SEEN.append(("POST", self.path, dict(self.headers), body))
        if self.path == "/api/generate":
            self._send({"response": "ollama says hi"})
        elif self.path == "/v1/messages":
            self._send({"content": [{"type": "text", "text": "claude says hi"}]})
        else:
            self._send({"choices": [{"message": {"content": "openai says hi"}}]})


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "FILE", tmp_path / "settings.json")
    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    SEEN.clear(); llm.reset_cache()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def test_defaults_and_validation(server):
    assert settings.get()["provider"] == "auto" and settings.get()["language"] == "same"
    with pytest.raises(ValueError):
        settings.save({"base_url": "ftp://nope"})
    s = settings.save({"rate": 999, "voice": "bogus", "provider": "lmstudio"})
    assert s["rate"] == 30 and s["voice"] == "auto" and s["provider"] == "lmstudio"


def test_api_key_is_never_public(server):
    settings.save({"provider": "openai", "api_key": "sk-secret"})
    pub = settings.public()
    assert "api_key" not in pub and pub["api_key_set"] is True
    settings.save({"model": "x"})                      # key omitted -> kept
    assert settings.get()["api_key"] == "sk-secret"
    settings.save({"api_key": ""})                     # explicit empty -> removed
    assert settings.public()["api_key_set"] is False


def test_openai_compatible_lmstudio_vllm_custom(server):
    for prov in ("lmstudio", "vllm", "custom"):
        SEEN.clear()
        settings.save({"provider": prov, "base_url": server + "/v1", "model": "", "api_key": "k" if prov == "vllm" else ""})
        llm.reset_cache()
        assert llm.status() == "model-a"               # first loaded model is picked
        assert llm.generate("sys", "hi", "model-a") == "openai says hi"
        post = [s for s in SEEN if s[0] == "POST"][0]
        assert post[1] == "/v1/chat/completions" and post[3]["messages"][0]["role"] == "system"
        assert ("Authorization" in post[2]) == (prov == "vllm")


def test_ollama_native_prefers_chat_models(server):
    settings.save({"provider": "ollama", "base_url": server})
    assert llm.status() == "llama3.2:3b"
    assert llm.generate("s", "p", "llama3.2:3b") == "ollama says hi"
    assert llm.list_models() == ["llama3.2:3b"]        # embedding models hidden


def test_anthropic_protocol_and_headers(server):
    settings.save({"provider": "anthropic", "base_url": server, "api_key": "ak", "model": "claude-x"})
    assert llm.status() == "claude-x"
    assert llm.generate("s", "p", "claude-x") == "claude says hi"
    post = [s for s in SEEN if s[0] == "POST"][0]
    assert post[1] == "/v1/messages" and {k.lower(): v for k, v in post[2].items()}["x-api-key"] == "ak" and post[3]["system"] == "s"


def test_cloud_provider_without_key_falls_back_to_builtin(server):
    settings.save({"provider": "openai", "model": "gpt-4o-mini"})
    assert llm.status() is None
    settings.save({"provider": "builtin"})
    assert llm.status() is None


def test_test_uses_unsaved_form_values(server):
    msg = llm.test({"provider": "custom", "base_url": server + "/v1", "model": "m1", "api_key": ""})
    assert "m1" in msg and "openai says hi" in msg
    with pytest.raises(Exception):
        llm.test({"provider": "custom", "base_url": "http://127.0.0.1:9/v1", "model": "m"})


def test_api_endpoints(server):
    from fastapi.testclient import TestClient
    from anuvox.server import app
    c = TestClient(app)
    d = c.get("/api/settings").json()
    assert "lmstudio" in d["presets"] and "api_key" not in d["settings"]
    assert c.post("/api/settings", json={"base_url": "bad"}).status_code == 400
    r = c.post("/api/llm/models", json={"provider": "custom", "base_url": server + "/v1"}).json()
    assert r["ok"] and r["models"] == ["model-a", "model-b"]
    assert c.post("/api/llm/test", json={"provider": "custom", "base_url": "http://127.0.0.1:9/v1"}).json()["ok"] is False
    assert c.get("/api/jobs").status_code == 200
