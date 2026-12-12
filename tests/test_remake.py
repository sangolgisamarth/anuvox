import subprocess
import time

from anuvox import documents
from anuvox.factcheck import check


def test_invented_numbers_are_flagged():
    pages = [{"title": "Sales", "items": [(0, "Grew 20% to 1,500 units")], "notes": ""}]
    assert check(pages, ["Sales grew २० percent to 1500 units."]) == []
    assert "35" in check(pages, ["Sales grew 35 percent."])[0]


def test_remake_uses_edited_script(monkeypatch):
    from fastapi.testclient import TestClient
    from anuvox.server import app

    async def fake(text, voice, rate, out, pitch=0):
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=d=1", str(out)], check=True)
    monkeypatch.setattr(documents, "tts", fake)
    c = TestClient(app)

    def wait(jid):
        for _ in range(300):
            j = c.get(f"/api/jobs/{jid}").json()
            if j["status"] != "running":
                return j
            time.sleep(0.2)

    ids = [c.post("/api/jobs", data={"text": "Clean energy is growing quickly this year.", "targets": "en",
                                     "source_lang": "en", "script_style": "verbatim"}).json()["id"]]
    assert wait(ids[0])["status"] == "done"
    ids.append(c.post(f"/api/jobs/{ids[0]}/remake", json={"lang": "en", "scripts": ["My own 99 words."]}).json()["id"])
    out = wait(ids[1])["outputs"][0]
    assert out["script"] == ["My own 99 words."] and "99" in out["warnings"][0]
    assert c.get(out["mp4"]).status_code == 200
    for jid in ids:
        c.delete(f"/api/jobs/{jid}")
