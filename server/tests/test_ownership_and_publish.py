from __future__ import annotations

import sqlite3

import pytest

from test_api import register


def node_payload(parent_id="station", **overrides):
    return {"parent_id": parent_id, "title": "Another route", "choice_label": "Continue", "body": "The story continues.", "kind": "community", **overrides}


def create_story(client, story_id="owner-story", visibility="public"):
    response = client.post("/api/v1/stories", json={"id": story_id, "title": "A new story", "visibility": visibility})
    assert response.status_code == 201, response.text
    return response.json()


def publish(client, story_id="last-train", payload=None, key=None):
    return client.post(
        f"/api/v1/stories/{story_id}/nodes",
        json=payload if payload is not None else node_payload(),
        headers={"Idempotency-Key": key} if key is not None else {},
    )


def rows(db_path, table):
    # Table names are fixed test constants, never request data.
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        return [dict(row) for row in conn.execute(f"SELECT * FROM {table}")]


@pytest.mark.parametrize("password", ["z9!q", "x" * 129])
def test_invalid_password_is_rejected_without_account(client, db_path, password):
    response = client.post("/api/v1/auth/register", json={"handle": "invalid", "display_name": "Invalid", "password": password})
    assert response.status_code == 422
    assert password not in response.text
    assert not any(user["handle"] == "invalid" for user in rows(db_path, "users"))


def test_display_name_is_trimmed_and_whitespace_is_rejected(client, db_path):
    password = "correct-horse-battery"
    response = client.post("/api/v1/auth/register", json={"handle": "empty-name", "display_name": " \t\n ", "password": password})
    assert response.status_code == 422
    assert password not in response.text
    assert not any(user["handle"] == "empty-name" for user in rows(db_path, "users"))
    created = client.post("/api/v1/auth/register", json={"handle": "trimmed-name", "display_name": "  Reader  ", "password": password})
    assert created.status_code == 201, created.text
    assert created.json()["display_name"] == "Reader"


def test_story_ownership_comes_from_session(client, clients):
    payload = {"id": "my-story", "title": "My story"}
    assert client.post("/api/v1/stories", json=payload).status_code == 401
    author = register(client, "author")
    victim = register(clients(), "victim")
    response = client.post("/api/v1/stories", json={**payload, "owner_id": victim["id"]})
    assert response.status_code == 201, response.text
    assert response.json()["owner_id"] == author["id"]
    schema = client.get("/openapi.json").json()["components"]["schemas"]["StoryCreate"]
    assert "owner_id" not in schema["properties"]


def test_visibility_applies_to_catalog_and_every_story_access(client, clients):
    register(client, "owner")
    visitor = clients()
    register(visitor, "visitor")
    anonymous = clients()
    roots = {}
    for visibility in ["public", "unlisted", "private"]:
        story_id = f"story-{visibility}"
        create_story(client, story_id, visibility)
        result = publish(client, story_id, node_payload(None, kind="canon"))
        assert result.status_code == 201, result.text
        roots[visibility] = result.json()["id"]
    for browser in [client, visitor, anonymous]:
        catalog = {story["id"] for story in browser.get("/api/v1/stories").json()}
        assert "story-public" in catalog
        assert "story-unlisted" not in catalog
        assert "story-private" not in catalog
    for visibility, node_id in roots.items():
        story_id = f"story-{visibility}"
        paths = [f"/stories/{story_id}", f"/stories/{story_id}/nodes", f"/nodes/{node_id}", f"/nodes/{node_id}/lineage"]
        for browser in [client, visitor, anonymous]:
            expected = 404 if visibility == "private" and browser is not client else 200
            for path in paths:
                response = browser.get(f"/api/v1{path}")
                assert response.status_code == expected, (path, response.text)
        expected = 404 if visibility == "private" else 200
        assert visitor.put(f"/api/v1/nodes/{node_id}/reactions/like").status_code == expected
        assert visitor.delete(f"/api/v1/nodes/{node_id}/reactions/like").status_code == expected
        assert visitor.post("/api/v1/events", json={"story_id": story_id, "node_id": node_id, "event_type": "play"}).status_code == (404 if visibility == "private" else 202)
        assert anonymous.post("/api/v1/events", json={"story_id": story_id, "event_type": "play"}).status_code == (404 if visibility == "private" else 202)
        assert publish(visitor, story_id, node_payload(node_id)).status_code == (404 if visibility == "private" else 201)
    assert publish(client, "story-private", node_payload(roots["private"])).status_code == 201


def test_official_creation_requires_owner_and_personal_creation_is_disabled(client, clients):
    register(client, "owner")
    create_story(client)
    other = clients()
    register(other, "other")
    assert publish(other, "owner-story", node_payload(None, kind="canon")).status_code == 403
    root = publish(client, "owner-story", node_payload(None, kind="canon"))
    assert root.status_code == 201, root.text
    root_id = root.json()["id"]
    assert publish(other, "owner-story", node_payload(root_id, kind="canon")).status_code == 403
    assert publish(client, "owner-story", node_payload(root_id, kind="canon")).status_code == 201
    community = publish(other, "owner-story", node_payload(root_id))
    assert community.status_code == 201
    assert publish(client, "owner-story", node_payload(community.json()["id"], kind="canon")).status_code == 201
    assert publish(client, "owner-story", node_payload(root_id, kind="personal")).status_code == 403
    assert publish(other, "owner-story", node_payload(root_id, kind="personal")).status_code == 403


def test_existing_personal_nodes_and_hidden_ancestors_do_not_leak(client, clients, db_path):
    register(client, "owner")
    create_story(client)
    root = publish(client, "owner-story", node_payload(None, kind="canon")).json()
    author_client = clients()
    author = register(author_client, "personal-author")
    with sqlite3.connect(db_path) as conn:
        for node_id, parent, kind, depth in [("personal-node", root["id"], "personal", 1), ("hidden-descendant", "personal-node", "community", 2)]:
            conn.execute(
                "INSERT INTO nodes(id,story_id,parent_id,title,choice_label,body,author_id,kind,branched_from_node_id,branch_root_node_id,branch_depth,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (node_id, "owner-story", parent, "Private writing", "Continue", "Private content", author["id"], kind, parent, node_id, depth, "2026-09-08T00:00:00+00:00"),
            )
    assert author_client.get("/api/v1/nodes/personal-node").status_code == 200
    assert author_client.get("/api/v1/nodes/hidden-descendant/lineage").status_code == 200
    for browser in [client, clients()]:
        listed = browser.get("/api/v1/stories/owner-story/nodes").json()
        assert not {"personal-node", "hidden-descendant"}.intersection(node["id"] for node in listed)
        for node_id in ["personal-node", "hidden-descendant"]:
            assert browser.get(f"/api/v1/nodes/{node_id}").status_code == 404
            assert browser.get(f"/api/v1/nodes/{node_id}/lineage").status_code == 404
            assert browser.post("/api/v1/events", json={"story_id": "owner-story", "node_id": node_id, "event_type": "play"}).status_code == 404
    assert client.put("/api/v1/nodes/personal-node/reactions/like").status_code == 404
    assert client.delete("/api/v1/nodes/personal-node/reactions/like").status_code == 404
    assert publish(client, "owner-story", node_payload("personal-node")).status_code == 404


def test_idempotent_publish_is_scoped_to_actor_and_request(client, clients, db_path):
    actor = register(client, "author")
    first = publish(client, key="publish-once")
    assert first.status_code == 201, first.text
    replay = publish(client, key="publish-once")
    assert replay.status_code in [200, 201], replay.text
    assert replay.json()["id"] == first.json()["id"]
    events = [event for event in rows(db_path, "events") if event["node_id"] == first.json()["id"] and event["event_type"] == "branch_publish"]
    assert len(events) == 1
    assert events[0]["user_id"] == actor["id"]
    assert publish(client, payload=node_payload(body="A different draft."), key="publish-once").status_code == 409
    other = clients()
    other_actor = register(other, "second-author")
    independent = publish(other, key="publish-once")
    assert independent.status_code == 201, independent.text
    assert independent.json()["id"] != first.json()["id"]
    assert independent.json()["author_id"] == other_actor["id"]


def test_publish_event_failure_rolls_back_node_and_retry_key(clients, db_path):
    client = clients(raise_server_exceptions=False)
    register(client, "author")
    before_nodes = rows(db_path, "nodes")
    before_events = rows(db_path, "events")
    with sqlite3.connect(db_path) as conn:
        conn.executescript("CREATE TRIGGER fail_publish BEFORE INSERT ON events WHEN NEW.event_type = 'branch_publish' BEGIN SELECT RAISE(ABORT, 'test publish event failure'); END;")
    failed = publish(client, key="atomic-publish")
    assert failed.status_code >= 400
    assert rows(db_path, "nodes") == before_nodes
    assert rows(db_path, "events") == before_events
    with sqlite3.connect(db_path) as conn:
        conn.execute("DROP TRIGGER fail_publish")
    successful = publish(client, key="atomic-publish")
    assert successful.status_code == 201, successful.text
    assert len([event for event in rows(db_path, "events") if event["node_id"] == successful.json()["id"] and event["event_type"] == "branch_publish"]) == 1


def test_idempotent_replay_checks_current_story_visibility(client, clients, db_path):
    register(client, "owner")
    create_story(client)
    root = publish(client, "owner-story", node_payload(None, kind="canon")).json()
    contributor = clients()
    register(contributor, "contributor")
    payload = node_payload(root["id"])
    first = publish(contributor, "owner-story", payload, key="published-before-private")
    assert first.status_code == 201, first.text
    before_nodes = rows(db_path, "nodes")
    before_events = rows(db_path, "events")
    with sqlite3.connect(db_path) as conn:
        conn.execute("UPDATE stories SET visibility = 'private' WHERE id = 'owner-story'")
    replay = publish(contributor, "owner-story", payload, key="published-before-private")
    assert replay.status_code == 404
    assert rows(db_path, "nodes") == before_nodes
    assert rows(db_path, "events") == before_events


def test_clients_cannot_report_publication_or_cross_story_events(client):
    assert client.post("/api/v1/events", json={"story_id": "last-train", "node_id": "station", "event_type": "branch_publish"}).status_code == 422
    assert client.post("/api/v1/events", json={"story_id": "last-train", "node_id": "lunar-signal", "event_type": "play"}).status_code == 400
    register(client, "author")
    assert publish(client, payload=node_payload("lunar-signal")).status_code == 400
    assert publish(client, payload=node_payload("does-not-exist")).status_code in [400, 404]
