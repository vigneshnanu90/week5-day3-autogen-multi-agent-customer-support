from fastapi.testclient import TestClient

from app.api.main import app, get_orchestrator
from app.schemas.api import ChatRequest


def test_chat_payload_contract(orch_factory, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-not-used")
    from tests.conftest import triage
    orch = orch_factory([triage(["small_talk"], sentiment="positive", direct_reply="Hi! How can I help?")], [])
    app.dependency_overrides[get_orchestrator] = lambda: orch
    try:
        with TestClient(app) as client:
            assert client.post("/chat", json={"message": "hi"}).status_code == 401  # no identity
            r = client.post("/chat", json={"message": "hi"}, headers={"X-Customer-Id": "CUST-1001"})
            assert r.status_code == 200
            body = r.json()
            assert {"reply", "active_agent", "avatar_mood", "suggested_actions", "escalated", "handoff",
                    "session_id", "turn_id", "contributing_agents"} <= body.keys()
            assert body["active_agent"] == {"id": "support_assistant", "label": "Support Assistant"}
            assert body["avatar_mood"] == "happy" and body["escalated"] is False
            assert client.get("/health").json() == {"status": "ok"}
            assert client.post("/chat", json={"message": ""}, headers={"X-Customer-Id": "CUST-1001"}).status_code == 422
    finally:
        app.dependency_overrides.clear()


def test_request_schema_limits():
    import pytest
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        ChatRequest(message="x" * 5000)


def test_chat_stream_events(orch_factory, monkeypatch):
    import json
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-not-used")
    from tests.conftest import triage
    orch = orch_factory([triage(["small_talk"], sentiment="positive", direct_reply="Hi! How can I help?")], [])
    app.dependency_overrides[get_orchestrator] = lambda: orch
    try:
        with TestClient(app) as client:
            assert client.post("/chat/stream", json={"message": "hi"}).status_code == 401
            r = client.post("/chat/stream", json={"message": "hi"}, headers={"X-Customer-Id": "CUST-1001"})
            assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
            events = [json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: ")]
            assert events[0] == {"type": "routed", "agents": [], "escalating": False}
            assert events[-1]["type"] == "final"
            assert events[-1]["response"]["reply"] == "Hi! How can I help?"
    finally:
        app.dependency_overrides.clear()
