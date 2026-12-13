import json
import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        yield test_client


def test_health(client):
    body = client.get("/api/health").json()
    assert body["status"] == "ok"
    assert body["index_loaded"] is True


def test_corpus_lists_five_pages(client):
    body = client.get("/api/corpus").json()
    assert len(body["pages"]) == 5
    assert all(page["chunks"] > 0 for page in body["pages"])


def test_chat_happy_path(client):
    response = client.post(
        "/api/chat",
        json={"message": "What is the expense ratio of HDFC Mid Cap Fund?", "stream": False},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["verdict"] == "answered"
    assert "0.73%" in body["answer"]
    assert body["citation"]["url"].startswith("https://groww.in/mutual-funds/")
    assert body["last_updated"]
    assert body["session_id"]


def test_pii_is_rejected_without_echo(client):
    response = client.post(
        "/api/chat",
        json={"message": "My PAN is ABCDE1234F", "stream": False},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["verdict"] == "pii_blocked"
    assert "ABCDE1234F" not in body["answer"]


def test_long_message_is_rejected(client):
    response = client.post("/api/chat", json={"message": "x" * 501, "stream": False})
    assert response.status_code == 422


def test_rate_limit(client):
    session = f"rate-{uuid.uuid4()}"
    statuses = []
    for index in range(22):
        response = client.post(
            "/api/chat",
            json={"message": "What is the exit load on HDFC ELSS?", "session_id": session, "stream": False},
        )
        statuses.append(response.status_code)
        if response.status_code == 429:
            break
    assert 429 in statuses
    assert statuses.index(429) >= 20


def test_sse_event_order(client):
    with client.stream(
        "POST",
        "/api/chat",
        json={"message": "What is the lock-in for HDFC ELSS?", "stream": True},
    ) as response:
        assert response.status_code == 200
        events = []
        current = None
        for line in response.iter_lines():
            if line.startswith("event:"):
                current = line.split(":", 1)[1].strip()
                events.append(current)
        assert events[0] == "status"
        assert "delta" in events
        assert events[-2:] == ["citation", "done"]


def test_unknown_route_has_error_shape(client):
    response = client.get("/api/does-not-exist")
    assert response.status_code == 404
    assert response.json()["code"] == "not_found"


def test_debug_retrieve_is_gated(client):
    response = client.post("/api/debug/retrieve", json={"query": "ELSS lock in"})
    assert response.status_code == 404
    assert "disabled" in response.json()["message"].lower()


def test_examples_shape(client):
    body = client.get("/api/examples").json()
    assert len(body["examples"]) == 3
    assert body["disclaimer"] == "Facts-only. No investment advice."
