from dataclasses import replace
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from app.agents import Route
from app.services.gemini import GeminiModel, GeminiBlocked, GeminiError
from app.settings import Settings
from app.main import create_app


def result(text, finish="STOP"):
    return SimpleNamespace(ok=True, status_code=200, json=lambda: {
        "candidates": [{"finishReason": finish, "content": {"parts": [{"text": text}]}}],
        "usageMetadata": {"promptTokenCount": 20, "candidatesTokenCount": 8, "totalTokenCount": 28}})


def test_structured_gemini_uses_header_and_schema():
    def post(url, **kwargs):
        assert url.startswith("https://generativelanguage.googleapis.com/")
        assert "test-placeholder" not in url
        assert kwargs["headers"]["x-goog-api-key"] == "test-placeholder"
        assert kwargs["allow_redirects"] is False
        assert kwargs["json"]["generationConfig"]["responseJsonSchema"]["properties"]["route"]
        assert kwargs["json"]["safetySettings"]
        return result('{"route":"support","reason":"general","confidence":0.95}')
    route = GeminiModel(api_key="test-placeholder", post=post).with_structured_output(Route).invoke(
        [("system", "Route requests"), ("human", "Packing advice")])
    assert route.route == "support"


def test_handle_gemini_block_quota_incomplete_and_invalid():
    for payload, error in [
        (result("", "SAFETY"), GeminiBlocked),
        (result("partial", "MAX_TOKENS"), GeminiError),
        (SimpleNamespace(ok=False, status_code=429), GeminiError),
    ]:
        with pytest.raises(error):
            GeminiModel(api_key="test-placeholder", post=lambda *a, **k: payload).invoke([("human", "test")])


def test_live_gemini_and_offline_preview(tmp_path, monkeypatch):
    calls = []
    def post(url, **kwargs):
        calls.append(kwargs)
        if kwargs["json"]["generationConfig"].get("responseMimeType") == "application/json":
            return result('{"route":"support","reason":"general","confidence":0.95}')
        return result("Pack light layers, water and a hat.")
    monkeypatch.setenv("TRIPDESK_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "test-placeholder")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr("app.services.gemini.requests.post", post)
    from app.config import get_llm
    get_llm.cache_clear()
    try:
        with TestClient(create_app(Settings(tmp_path, "x"*48, mode="live"))) as client:
            assert client.get("/health").json()["capabilities"]["provider"] == "gemini"
            preview = client.post("/api/preview", json={"question":"What should I pack?"})
            assert preview.json()["mode"] == "demo" and not calls
            assert client.post("/api/register", json={"username":"test-user", "password":"test-only-phrase"}).status_code == 201
            r = client.post("/api/chat", json={"question":"What should I pack?"})
            assert r.status_code == 200 and r.json()["answer"] == "Pack light layers, water and a hat."
            assert r.json()["mode"] == "live" and "Gemini safety" in r.json()["guardrails"]
            assert len(calls) == 2
            blocked = client.post("/api/chat", json={"question":"1234 5678 9000 1234"})
            assert blocked.json()["route"] == "guardrails" and len(calls) == 2
    finally:
        get_llm.cache_clear()
