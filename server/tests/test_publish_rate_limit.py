"""Publishing is the one write path that was never throttled.

docs/security-hardening.md listed it as a known limitation: a signed-in account could publish
in a loop. These tests cover the budget that closes it, keyed by account rather than address.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

GOOD_PASSWORD = "a-long-enough-password"


@pytest.fixture
def app_factory(tmp_path, monkeypatch):
    def factory(*, attempts=3, window=300):
        monkeypatch.setenv("BRANCHVERSE_COOKIE_SECURE", "0")
        monkeypatch.setenv("BRANCHVERSE_SESSION_SECRET", "publish-limit-test-secret")
        monkeypatch.setenv("BRANCHVERSE_PUBLISH_RATE_LIMIT_ATTEMPTS", str(attempts))
        monkeypatch.setenv("BRANCHVERSE_PUBLISH_RATE_LIMIT_WINDOW_SECONDS", str(window))
        return create_app(tmp_path / "publish.db", seed=True)

    return factory


def sign_up(client: TestClient, handle: str) -> dict:
    response = client.post("/api/v1/auth/register", json={
        "handle": handle, "display_name": handle, "bio": "", "password": GOOD_PASSWORD,
    })
    assert response.status_code == 201, response.text
    return response.json()


def first_story(client: TestClient) -> dict:
    stories = client.get("/api/v1/stories").json()
    assert stories, "the seeded demo data should provide a story to branch from"
    return stories[0]


def publish(client: TestClient, story_id: str, parent_id: str, title: str = "A new route"):
    return client.post(f"/api/v1/stories/{story_id}/nodes", json={
        "parent_id": parent_id, "title": title, "choice_label": "Board",
        "body": "The rain had not stopped.", "kind": "community", "ending": False,
    })


def test_publishing_is_refused_with_retry_after_once_the_budget_is_spent(app_factory):
    with TestClient(app_factory(attempts=2)) as client:
        sign_up(client, "writer")
        story = first_story(client)
        for index in range(2):
            assert publish(client, story["id"], story["root_node_id"], f"Route {index}").status_code == 201

        refused = publish(client, story["id"], story["root_node_id"], "One too many")

    assert refused.status_code == 429
    assert int(refused.headers["retry-after"]) >= 1
    assert refused.json()["detail"]


def test_a_refused_publish_never_reaches_the_database(app_factory):
    with TestClient(app_factory(attempts=1)) as client:
        sign_up(client, "writer")
        story = first_story(client)
        publish(client, story["id"], story["root_node_id"], "The only one")

        refused = publish(client, story["id"], story["root_node_id"], "Never written")
        titles = [node["title"] for node in client.get(f"/api/v1/stories/{story['id']}/nodes").json()]

    assert refused.status_code == 429
    assert "Never written" not in titles
    assert "The only one" in titles


def test_the_budget_belongs_to_the_account_not_the_address(app_factory):
    """Both accounts arrive from the same address; only the spendthrift is stopped."""
    with TestClient(app_factory(attempts=1)) as client:
        sign_up(client, "first")
        story = first_story(client)
        assert publish(client, story["id"], story["root_node_id"], "First route").status_code == 201
        assert publish(client, story["id"], story["root_node_id"], "Blocked").status_code == 429

        client.post("/api/v1/auth/logout")
        sign_up(client, "second")
        allowed = publish(client, story["id"], story["root_node_id"], "Second route")

    assert allowed.status_code == 201


def test_creating_a_story_spends_the_same_budget_as_publishing_a_route(app_factory, creator_grant, tmp_path):
    """Otherwise the budget is trivially dodged by switching endpoint."""
    with TestClient(app_factory(attempts=2)) as client:
        sign_up(client, "writer")
        # Starting an Original Story needs a creator grant, and the two budgets are the same one:
        # the point of this test is the shared budget, not who may create a Story.
        creator_grant(tmp_path / "publish.db", "writer")
        story = first_story(client)
        assert publish(client, story["id"], story["root_node_id"], "Route").status_code == 201

        created = client.post("/api/v1/stories", json={
            "title": "Another world", "subtitle": "", "description": "",
            "tags": [], "visibility": "public",
        })
        assert created.status_code == 201

        exhausted = client.post("/api/v1/stories", json={
            "title": "One world too many", "subtitle": "",
            "description": "", "tags": [], "visibility": "public",
        })

    assert exhausted.status_code == 429
    assert int(exhausted.headers["retry-after"]) >= 1


def test_reading_is_unaffected_while_the_publishing_budget_is_spent(app_factory):
    with TestClient(app_factory(attempts=1)) as client:
        sign_up(client, "writer")
        story = first_story(client)
        publish(client, story["id"], story["root_node_id"], "Route")

        catalog = client.get("/api/v1/stories")
        nodes = client.get(f"/api/v1/stories/{story['id']}/nodes")
        health = client.get("/health")

    assert catalog.status_code == 200
    assert nodes.status_code == 200
    assert health.status_code == 200


def test_disabling_the_budget_allows_publishing(app_factory):
    with TestClient(app_factory(attempts=0)) as client:
        sign_up(client, "writer")
        story = first_story(client)
        for index in range(5):
            assert publish(client, story["id"], story["root_node_id"], f"Route {index}").status_code == 201
