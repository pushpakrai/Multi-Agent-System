from dataclasses import replace
from pathlib import Path
import os

import jwt
import pytest
from fastapi.testclient import TestClient

from app.auth import COOKIE
from app.main import create_app
from app.settings import Settings

PASSWORD = "local-test-passphrase"


@pytest.fixture
def settings(tmp_path):
    return Settings(tmp_path, "x"*48)


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as c:
        yield c


def register(c, name="alice"):
    return c.post("/api/register", json={"username":name, "password":PASSWORD})


def login(c, name="alice", password=PASSWORD):
    return c.post("/api/login", json={"username":name, "password":password})


def chat(c, question):
    return c.post("/api/chat", json={"question":question})


def decide(c, token, approved=False):
    return c.post("/api/approve", json={"approval_id":token, "approved":approved})


def test_login_required_and_logout_revokes_token(client):
    assert chat(client, "What is a layover?").status_code == 401
    auth = register(client)
    assert auth.status_code == 201
    assert "HttpOnly" in auth.headers["set-cookie"] and "SameSite=strict" in auth.headers["set-cookie"]
    original = client.cookies.get(COOKIE)
    assert chat(client, "What is a layover?").status_code == 200
    assert client.post("/api/logout", json={}).status_code == 200
    client.cookies.set(COOKIE, original)
    assert client.get("/api/session").status_code == 401
    client.cookies.clear()
    assert login(client).status_code == 200


def test_password_and_registration(client):
    assert register(client, "Alice").status_code == 201
    assert register(client, "alice").status_code == 409
    assert login(client, password="wrong-long-password").status_code == 401
    assert login(client, "missing").status_code == 401
    assert client.post("/api/register", json={"username":"bad", "password":"short"}).status_code == 422


def test_forged_or_expired_token_rejected(client, settings):
    register(client)
    token = client.cookies.get(COOKIE)
    claims = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"], options={"verify_aud":False})
    client.cookies.clear()
    client.cookies.set(COOKIE, jwt.encode(claims, "different-key"*4, algorithm="HS256"))
    assert client.get("/api/session").status_code == 401
    claims["exp"] = 1
    client.cookies.set(COOKIE, jwt.encode(claims, settings.jwt_secret, algorithm="HS256"))
    assert client.get("/api/session").status_code == 401


def test_mutations_reject_form_and_cross_origin(client):
    assert client.post("/api/register", data={"username":"alice"}).status_code == 415
    assert client.post("/api/register", json={"username":"alice", "password":PASSWORD}, headers={"Origin":"https://unrelated.test"}).status_code == 403
    assert register(client).status_code == 201
    assert client.post("/api/chat", json={"question":"Cancel my booking."}, headers={"Origin":"https://unrelated.test"}).status_code == 403


def test_routes_and_safe_metadata(client):
    register(client)
    for q, route in [("What is a layover?", "support"),
                     ("How do I change a flight date?", "booking"),
                     ("What are the current baggage rules?", "research")]:
        res = chat(client, q)
        assert res.status_code == 200, res.text
        reply = res.json()
        assert reply["route"] == route
        assert not {"results","context","memory"} & set(reply)
        assert reply["mode"] == "demo"
        if route == "booking":
            assert reply["policy_sources"] and reply["policy_mode"] == "bm25"
        if route == "research":
            assert "unavailable" in reply["answer"].lower()
            assert not reply["policy_sources"] # previous checkpoint fields reset
    assert len(client.get("/api/session").json()["history"]) == 3


def test_approval_ownership_replay_and_restart(settings):
    with TestClient(create_app(settings)) as c:
        register(c)
        first = chat(c, "Cancel my hotel reservation.").json()
        token = first["approval_id"]
        assert chat(c, "What is a layover?").status_code == 409
        assert decide(c, "invalid").status_code == 409
        assert c.post("/api/approve", json={"approval_id": token, "approved":"true"}).status_code == 422
        register(c, "bob")
        assert c.get("/api/session").json()["pending"] is None
        assert decide(c, token).status_code == 409
        chat(c, "What is a layover?")
        bob_token = c.cookies.get(COOKIE)
        assert login(c).status_code == 200
        alice_token = c.cookies.get(COOKIE)
        assert c.get("/api/session").json()["history"] == []
    with TestClient(create_app(settings)) as c:
        c.cookies.set(COOKIE, alice_token)
        assert c.get("/api/session").json()["pending"]["approval_id"] == token
        reply = decide(c, token).json()
        assert "declined" in reply["answer"]
        assert decide(c, token).status_code == 409
        second = chat(c, "Cancel my hotel reservation.").json()
        assert second["approval_id"] != token
        assert decide(c, token).status_code == 409
        assert "No external booking changes" in decide(c, second["approval_id"], True).json()["answer"]
        assert len(c.get("/api/session").json()["history"]) == 2
        c.cookies.set(COOKIE, bob_token)
        assert len(c.get("/api/session").json()["history"]) == 1


def test_rate_limit_and_disabled_registration(settings):
    with TestClient(create_app(replace(settings, requests_per_minute=1))) as c:
        register(c)
        assert chat(c, "What is a layover?").status_code == 200
        assert chat(c, "What is a layover?").status_code == 429
    with TestClient(create_app(replace(settings, allow_registration=False))) as c:
        assert register(c, "other").status_code == 403
        assert login(c).status_code == 200


def test_blocked_demo_input_not_in_history(client):
    register(client)
    result = chat(client, "1234567890123456").json()
    assert result["route"] == "guardrails"
    assert client.get("/api/session").json()["history"] == []


@pytest.mark.skipif(not os.getenv("TRIPDESK_TEST_POSTGRES_DSN"), reason="Postgres test DSN not configured")
def test_postgres_checkpoint_survives_restart(settings):
    cfg = replace(settings, checkpoint_dsn=os.environ["TRIPDESK_TEST_POSTGRES_DSN"])
    with TestClient(create_app(cfg)) as c:
        register(c)
        token = chat(c, "Cancel my flight.").json()["approval_id"]
        session_token = c.cookies.get(COOKIE)
    with TestClient(create_app(cfg)) as c:
        c.cookies.set(COOKIE, session_token)
        assert c.get("/api/session").json()["pending"]["approval_id"] == token
        assert decide(c, token, True).status_code == 200


def test_uncertain_review_does_not_claim_booking_approval(settings, monkeypatch):
    from app import demo

    monkeypatch.setattr(demo, "supervisor", lambda state: {
        "route": "approval", "reason": "Uncertain intent",
        "confidence": 0.2, "review_kind": "uncertain"
    })
    with TestClient(create_app(settings)) as c:
        register(c)
        pending = chat(c, "Can you help me with this?").json()
        assert pending["approval"]["kind"] == "uncertain"
        assert "No human reviewer is connected" in pending["approval"]["notice"]
        reply = decide(c, pending["approval_id"], True).json()
        assert "clarify" in reply["answer"]
        assert "approved" not in reply["answer"].lower()
        assert reply["decision_audit"]["review_kind"] == "uncertain"
        assert decide(c, pending["approval_id"], True).status_code == 409


def test_public_origin_behind_https_proxy(settings):
    configured = replace(settings, public_origin="https://tripdesk.example")
    with TestClient(create_app(configured)) as c:
        assert c.post("/api/register", json={"username": "proxyuser", "password": PASSWORD},
                      headers={"Origin": "https://evil.example"}).status_code == 403
        assert c.post("/api/register", json={"username": "proxyuser", "password": PASSWORD},
                      headers={"Origin": "https://tripdesk.example"}).status_code == 201


def test_email_identifier_registration_login_and_duplicate(client):
    credentials = {"username": "Example.User+travel@example.com", "password": PASSWORD}
    result = client.post("/api/register", json=credentials)
    assert result.status_code == 201, result.text
    assert result.json()["username"] == "example.user+travel@example.com"
    assert client.post("/api/logout", json={}).status_code == 200
    assert client.post("/api/login", json=credentials).status_code == 200
    assert client.post("/api/register", json=credentials).status_code == 409
    assert client.post("/api/register", json={"username": "bad@@example.com", "password": PASSWORD}).status_code == 422


def test_home_head_probe_and_page(client):
    probe = client.head("/")
    assert probe.status_code == 200
    assert probe.content == b""
    assert client.get("/").status_code == 200


def test_no_password_echo_and_capabilities(client):
    bad = client.post("/api/register", json={"username": "valid", "password": "short123"})
    assert bad.status_code == 422
    assert "short123" not in bad.text
    assert client.get("/health").json()["capabilities"]["model_configured"] is False
    assert "frame-ancestors 'none'" in client.get("/").headers["Content-Security-Policy"]


def test_live_without_key_reports_unconfigured(settings, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with TestClient(create_app(replace(settings, mode="live"))) as c:
        register(c)
        assert chat(c, "What is a layover?").status_code == 503


def test_live_model_workflow_with_mock_provider(settings, monkeypatch):
    from types import SimpleNamespace
    from app import agents
    from app.services import moderation

    monkeypatch.setenv("OPENAI_API_KEY", "test-only-placeholder")
    monkeypatch.delenv("ATEVE_API_KEY", raising=False)
    monkeypatch.delenv("PINECONE_API_KEY", raising=False)

    class FakeModel:
        def with_structured_output(self, schema):
            return SimpleNamespace(invoke=lambda messages: schema(route="support", reason="general", confidence=0.9))
        def invoke(self, messages):
            return SimpleNamespace(text="A layover is a stop between flights.", usage_metadata={"input_tokens": 40})

    async def allows(messages):
        return True

    monkeypatch.setattr(agents, "get_llm", lambda: FakeModel())
    monkeypatch.setattr(moderation, "allowed", allows)
    with TestClient(create_app(replace(settings, mode="live", live_daily_limit=1))) as c:
        register(c)
        r = chat(c, "What is a layover?")
        assert r.status_code == 200, r.text
        assert r.json()["answer"] == "A layover is a stop between flights."
        assert r.json()["guardrails"] == "Moderation passed"
        register(c, "otheruser")
        assert chat(c, "What is a layover?").status_code == 429


def test_live_research_without_search_key(monkeypatch):
    from app import agents
    monkeypatch.delenv("ATEVE_API_KEY", raising=False)
    research = agents.research({"question": "Current travel rules?"})
    assert research["error"] and not research["results"]
    assert "could not be verified" in agents.response({"route": "research", **research})["answer"]


def test_guest_preview_isolated_and_free(settings, monkeypatch):
    # A configured live provider must never be invoked by guest traffic.
    from app import agents
    monkeypatch.setenv("OPENAI_API_KEY", "test-only-placeholder")
    def forbidden(*args, **kwargs):
        raise AssertionError("guest called a paid model")
    monkeypatch.setattr(agents, "get_llm", forbidden)
    with TestClient(create_app(replace(settings, mode="live", live_daily_limit=1))) as c:
        assert c.get("/health").json()["guest_preview"] is True
        for q, route in [
            ("What should I pack for a beach trip?", "support"),
            ("How do I change a flight date?", "booking"),
            ("What are the current baggage rules?", "research"),
        ]:
            response = c.post("/api/preview", json={"question": q})
            assert response.status_code == 200, response.text
            reply = response.json()
            assert reply["mode"] == "demo"
            assert reply["route"] == route
            assert reply["memory_status"] == "not retained (guest preview)"
        assert c.get("/api/session").status_code == 401
        assert register(c).status_code == 201
        assert c.get("/api/session").json()["history"] == []
        assert c.get("/api/session").json()["pending"] is None


def test_guest_preview_simulated_approval_and_validation(client):
    q = "Cancel my hotel reservation."
    preview = lambda **kwargs: client.post("/api/preview", json={"question": q, **kwargs})
    pending = preview().json()
    assert pending["route"] == "approval" and "approval_id" not in pending
    assert "approved" in preview(approved=True).json()["answer"]
    assert "declined" in preview(approved=False).json()["answer"]
    assert preview(approved="true").status_code == 422
    assert client.post("/api/preview", json={"question": "What is a layover?", "approved": True}).status_code == 409
    assert client.post("/api/preview", json={"question": "1234567890123456"}).json()["route"] == "guardrails"
    assert client.post("/api/preview", json={"question": "a"*1001}).status_code == 422
    assert client.post("/api/preview", json={"question": q}, headers={"Origin": "https://evil.example"}).status_code == 403


def test_guest_preview_rate_limit(client):
    for _ in range(15):
        assert client.post("/api/preview", json={"question": "What is a layover?"}).status_code == 200
    assert client.post("/api/preview", json={"question": "What is a layover?"}).status_code == 429
