from anuvox import llm, rag
from anuvox.server import app

DECK = {"pages": [{"title": "Solar", "items": [(0, "Panels convert sunlight into electricity.")], "notes": ""},
                  {"title": "पवन", "items": [(0, "पवन चक्की बिजली बनाती है।")], "notes": ""}]}


def test_search_and_answer(monkeypatch):
    monkeypatch.setattr(llm, "embed", lambda t: None)
    monkeypatch.setattr(llm, "status", lambda: None)
    assert rag.answer(DECK, "What do panels convert?")["pages"] == [1]
    assert rag.answer(DECK, "पवन चक्की क्या बनाती है")["pages"] == [2]


def test_settings_file_is_not_served():
    from fastapi.testclient import TestClient
    assert TestClient(app).get("/files/settings.json").status_code == 404
