"""The anonymous events endpoint must be throttled, and must throttle nothing else.

Unthrottled, `POST /api/v1/events` was a tool that accepted writes from strangers: a loop could
inflate play counts on public stories (which feed the hot ranking) and fill the events table
without limit. The reader UI treats telemetry as best-effort, so refusing a flood never breaks
reading - the same page keeps reading fine while its surplus pings are refused.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

EVENT = {"story_id": "last-train", "node_id": "station", "event_type": "play"}


@pytest.fixture
def app_factory(tmp_path, monkeypatch):
    def factory(*, attempts=3, window=60, trust_proxy=False):
        monkeypatch.setenv("BRANCHVERSE_COOKIE_SECURE", "0")
        monkeypatch.setenv("BRANCHVERSE_SESSION_SECRET", "events-rate-limit-test-secret")
        monkeypatch.setenv("BRANCHVERSE_EVENTS_RATE_LIMIT_ATTEMPTS", str(attempts))
        monkeypatch.setenv("BRANCHVERSE_EVENTS_RATE_LIMIT_WINDOW_SECONDS", str(window))
        monkeypatch.setenv("BRANCHVERSE_TRUST_PROXY", "1" if trust_proxy else "0")
        return create_app(tmp_path / "events-rate-limit.db", seed=True)

    return factory


def test_events_are_refused_with_retry_after_once_the_budget_is_spent(app_factory):
    with TestClient(app_factory(attempts=3)) as client:
        for _ in range(3):
            assert client.post("/api/v1/events", json=EVENT).status_code == 202

        response = client.post("/api/v1/events", json=EVENT)

    assert response.status_code == 429
    assert int(response.headers["retry-after"]) >= 1
    assert response.json()["detail"]


def test_a_rejected_payload_does_not_consume_the_events_budget(app_factory):
    with TestClient(app_factory(attempts=2)) as client:
        for _ in range(5):
            invalid = client.post("/api/v1/events", json={"story_id": "last-train", "event_type": "nope"})
            assert invalid.status_code == 422

        assert client.post("/api/v1/events", json=EVENT).status_code == 202
        assert client.post("/api/v1/events", json=EVENT).status_code == 202
        assert client.post("/api/v1/events", json=EVENT).status_code == 429


def test_spent_events_budget_does_not_disturb_reading_or_auth(app_factory):
    with TestClient(app_factory(attempts=1)) as client:
        assert client.post("/api/v1/events", json=EVENT).status_code == 202
        assert client.post("/api/v1/events", json=EVENT).status_code == 429

        # Reading was never the thing being throttled.
        assert client.get("/api/v1/stories").status_code == 200
        assert client.get("/api/v1/nodes/station").status_code == 200
        # The auth budget is a different budget: exhausting one cannot lock the other.
        assert client.post("/api/v1/auth/login", json={"identifier": "nobody", "password": "wrong-password"}).status_code == 401


def test_forwarded_addresses_get_independent_event_budgets(app_factory):
    origin = {"X-Forwarded-For": "203.0.113.7"}
    other_origin = {"X-Forwarded-For": "203.0.113.8"}

    with TestClient(app_factory(attempts=1, trust_proxy=True)) as client:
        assert client.post("/api/v1/events", json=EVENT, headers=origin).status_code == 202
        assert client.post("/api/v1/events", json=EVENT, headers=origin).status_code == 429
        assert client.post("/api/v1/events", json=EVENT, headers=other_origin).status_code == 202


def test_a_spoofed_forwarded_header_cannot_evade_an_untrusted_proxy(app_factory):
    with TestClient(app_factory(attempts=1, trust_proxy=False)) as client:
        assert client.post("/api/v1/events", json=EVENT, headers={"X-Forwarded-For": "203.0.113.7"}).status_code == 202
        assert client.post("/api/v1/events", json=EVENT, headers={"X-Forwarded-For": "203.0.113.8"}).status_code == 429


def test_disabling_the_events_throttle_refuses_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv("BRANCHVERSE_COOKIE_SECURE", "0")
    monkeypatch.setenv("BRANCHVERSE_SESSION_SECRET", "events-rate-limit-test-secret")
    monkeypatch.setenv("BRANCHVERSE_EVENTS_RATE_LIMIT_ATTEMPTS", "0")
    monkeypatch.setenv("BRANCHVERSE_EVENTS_RATE_LIMIT_WINDOW_SECONDS", "60")
    with TestClient(create_app(tmp_path / "events-unthrottled.db", seed=True)) as client:
        for _ in range(80):
            assert client.post("/api/v1/events", json=EVENT).status_code == 202
