"""The shape of a node id, which used to have no rule at all.

`StoryCreate.id` was checked and `NodeCreate.id` / `NodeCreate.parent_id` were not, while being
the two values that reach furthest: the API path, a frontend route and a localStorage key. The
pattern accepts what exists - the seeded slugs and the ids the server generates - and refuses
anything that would have to be escaped somewhere downstream.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

BRANCH = {"title": "冲进雨里", "choice_label": "追出去", "body": "你越过安全线追了出去。", "kind": "community"}
PASSWORD = "a-long-enough-password"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("BRANCHVERSE_COOKIE_SECURE", "0")
    monkeypatch.setenv("BRANCHVERSE_SESSION_SECRET", "node-id-test-secret")
    monkeypatch.setenv("BRANCHVERSE_AUTH_RATE_LIMIT_ATTEMPTS", "0")
    monkeypatch.setenv("BRANCHVERSE_REQUIRE_VERIFIED_EMAIL", "0")
    with TestClient(create_app(tmp_path / "node-ids.db", seed=True)) as open_client:
        open_client.post("/api/v1/auth/register", json={"handle": "writer", "password": PASSWORD})
        yield open_client


@pytest.mark.parametrize("parent_id", ["station", "ask-stay", "node-a1b2c3d4e5f6", "route_a", "A1"])
def test_the_ids_in_use_are_accepted(client, parent_id):
    """Whatever the seed data and the server generate has to keep working."""
    created = client.post("/api/v1/stories/last-train/nodes", json={**BRANCH, "parent_id": parent_id})

    # 'station' and 'ask-stay' exist in the seed; the others do not, so a 404 is the honest answer
    # and still proves the id was accepted by validation rather than refused by it.
    assert created.status_code in (201, 404), created.text
    assert created.status_code != 422, created.text


@pytest.mark.parametrize("hostile", [
    "../../etc/passwd",
    "has space",
    "has/slash",
    "has.dot",
    "-leading",
    "@at",
    "emoji🙂",
])
def test_an_id_that_would_need_escaping_is_refused(client, hostile):
    """The rule is about characters that cause trouble elsewhere, not about tidiness.

    A trailing hyphen is allowed on purpose: it is harmless, and inventing a rule against it would
    be enforcing a preference rather than a constraint.
    """
    for field in ("parent_id", "id"):
        refused = client.post("/api/v1/stories/last-train/nodes", json={**BRANCH, field: hostile})
        assert refused.status_code == 422, f"{field}={hostile!r} was accepted: {refused.text}"


def test_an_overlong_id_is_still_refused(client):
    refused = client.post("/api/v1/stories/last-train/nodes", json={**BRANCH, "parent_id": "a" * 101})

    assert refused.status_code == 422
