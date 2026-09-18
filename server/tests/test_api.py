from __future__ import annotations

from fastapi.testclient import TestClient


def register(client: TestClient, handle: str, password: str = "correct-horse-battery") -> dict:
    response = client.post("/api/v1/auth/register", json={"handle": handle, "display_name": handle.title(), "password": password})
    assert response.status_code == 201, response.text
    return response.json()


def test_health_and_seeded_catalog(client):
    assert client.get("/health").json()["ok"] is True
    stories = client.get("/api/v1/stories").json()
    assert {story["id"] for story in stories} >= {"last-train", "lunar-echo"}
    assert client.get("/api/v1/nodes/ask-stay").json()["viewer_has_liked"] is False


def test_branch_provenance_is_server_derived(client, clients):
    author = register(client, "leo")

    first = client.post(
        "/api/v1/stories/last-train/nodes",
        json={
            "parent_id": "station",
            "title": "冲进雨里",
            "choice_label": "追出去",
            "body": "你越过安全线追了出去。",
            "author_id": "branchverse-demo",
            "kind": "community",
        },
    )
    assert first.status_code == 201, first.text
    branch = first.json()
    assert branch["author_id"] == author["id"]
    assert branch["branched_from_node_id"] == "station"
    assert branch["branch_root_node_id"] == branch["id"]
    assert branch["branch_depth"] == 1

    other = clients()
    other_author = register(other, "mei")
    second = other.post(
        "/api/v1/stories/last-train/nodes",
        json={
            "parent_id": branch["id"],
            "title": "雨中的出租车",
            "choice_label": "继续追",
            "body": "你们钻进同一辆出租车。",
            "kind": "community",
            "ending": True,
        },
    )
    assert second.status_code == 201, second.text
    child = second.json()
    assert child["author_id"] == other_author["id"]
    assert child["branch_root_node_id"] == child["id"]
    assert child["branch_depth"] == 2

    lineage = client.get(f"/api/v1/nodes/{child['id']}/lineage").json()
    assert lineage["branch_root"]["id"] == child["id"]
    assert lineage["ancestors"][-1]["id"] == branch["id"]


def test_reactions_and_events_affect_metrics(client):
    register(client, "reader1")
    before = client.get("/api/v1/nodes/ask-stay").json()
    liked = client.put(
        "/api/v1/nodes/ask-stay/reactions/like",
    ).json()
    assert liked["likes"] == before["likes"] + 1

    for event_type in ["play", "complete"]:
        response = client.post(
            "/api/v1/events",
            json={
                "story_id": "last-train",
                "node_id": "ask-stay",
                "event_type": event_type,
                "session_id": "s1",
            },
        )
        assert response.status_code == 202

    after = client.get("/api/v1/nodes/ask-stay").json()
    assert after["plays"] >= 1
    assert after["completions"] >= 1
    assert after["hot_score"] > before["hot_score"]

    unliked = client.request(
        "DELETE",
        "/api/v1/nodes/ask-stay/reactions/like",
    ).json()
    assert unliked["likes"] == before["likes"]


def test_registration_login_logout_and_duplicate_handle(client):
    created = register(client, "leo")
    assert client.get("/api/v1/auth/me").json()["id"] == created["id"]
    assert client.post("/api/v1/auth/register", json={"handle": "leo", "display_name": "Other", "password": "correct-horse-battery"}).status_code == 409
    assert client.post("/api/v1/auth/logout").status_code == 204
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.post("/api/v1/auth/login", json={"identifier": "leo", "password": "wrong-password"}).status_code == 401
    assert client.post("/api/v1/auth/login", json={"identifier": "leo", "password": "correct-horse-battery"}).status_code == 200


def test_writes_require_login_and_likes_follow_the_session(client, clients):
    anonymous = client
    payload = {"parent_id": "station", "title": "无名路线", "choice_label": "继续", "body": "无名。", "kind": "community"}
    assert anonymous.post("/api/v1/stories/last-train/nodes", json=payload).status_code == 401
    assert anonymous.put("/api/v1/nodes/ask-stay/reactions/like").status_code == 401
    reader = clients()
    register(reader, "reader")
    liked = reader.put("/api/v1/nodes/ask-stay/reactions/like")
    assert liked.status_code == 200
    assert liked.json()["viewer_has_liked"] is True
    assert reader.get("/api/v1/nodes/ask-stay").json()["viewer_has_liked"] is True
    assert anonymous.get("/api/v1/nodes/ask-stay").json()["viewer_has_liked"] is False
    reader.post("/api/v1/auth/logout")
    assert reader.get("/api/v1/nodes/ask-stay").json()["viewer_has_liked"] is False
    reader.post("/api/v1/auth/login", json={"identifier": "reader", "password": "correct-horse-battery"})
    assert reader.get("/api/v1/nodes/ask-stay").json()["viewer_has_liked"] is True
    assert reader.request("DELETE", "/api/v1/nodes/ask-stay/reactions/like").json()["viewer_has_liked"] is False


def test_events_associate_the_authenticated_user_without_client_user_id(client):
    user = register(client, "reader")
    response = client.post("/api/v1/events", json={"story_id": "last-train", "node_id": "ask-stay", "event_type": "play", "user_id": "branchverse-demo"})
    assert response.status_code == 202
    assert client.get("/api/v1/nodes/ask-stay").json()["plays"] >= 1
    with client.app.state.repository.db.connect() as conn:
        assert conn.execute("SELECT user_id FROM events ORDER BY id DESC LIMIT 1").fetchone()["user_id"] == user["id"]
    client.post("/api/v1/auth/logout")
    assert client.post("/api/v1/events", json={"story_id": "last-train", "node_id": "ask-stay", "event_type": "play"}).status_code == 202
    with client.app.state.repository.db.connect() as conn:
        assert conn.execute("SELECT user_id FROM events ORDER BY id DESC LIMIT 1").fetchone()["user_id"] is None


def test_expired_session_is_not_accepted(client):
    register(client, "expired")
    repository = client.app.state.repository
    with repository.db.connect() as conn:
        conn.execute("UPDATE sessions SET expires_at = ?", ("2000-01-01T00:00:00+00:00",))
        conn.commit()
    assert client.get("/api/v1/auth/me").status_code == 401
