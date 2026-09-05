from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import create_app


def make_client(tmp_path) -> TestClient:
    return TestClient(create_app(tmp_path / "test.db", seed=True))


def test_health_and_seeded_catalog(tmp_path):
    client = make_client(tmp_path)
    assert client.get("/health").json()["ok"] is True
    stories = client.get("/api/v1/stories").json()
    assert {story["id"] for story in stories} >= {"last-train", "lunar-echo"}


def test_branch_provenance_is_server_derived(tmp_path):
    client = make_client(tmp_path)
    assert client.put(
        "/api/v1/users/user-leo",
        json={"handle": "leo", "display_name": "Leo", "bio": "community author"},
    ).status_code == 200

    first = client.post(
        "/api/v1/stories/last-train/nodes",
        json={
            "parent_id": "station",
            "title": "冲进雨里",
            "choice_label": "追出去",
            "body": "你越过安全线追了出去。",
            "author_id": "user-leo",
            "kind": "community",
        },
    )
    assert first.status_code == 201, first.text
    branch = first.json()
    assert branch["branched_from_node_id"] == "station"
    assert branch["branch_root_node_id"] == branch["id"]
    assert branch["branch_depth"] == 1

    second = client.post(
        "/api/v1/stories/last-train/nodes",
        json={
            "parent_id": branch["id"],
            "title": "雨中的出租车",
            "choice_label": "继续追",
            "body": "你们钻进同一辆出租车。",
            "author_id": "user-leo",
            "kind": "community",
            "ending": True,
        },
    )
    assert second.status_code == 201, second.text
    child = second.json()
    assert child["branch_root_node_id"] == branch["id"]
    assert child["branch_depth"] == 2

    lineage = client.get(f"/api/v1/nodes/{child['id']}/lineage").json()
    assert lineage["branch_root"]["id"] == branch["id"]
    assert lineage["ancestors"][-1]["id"] == branch["id"]


def test_reactions_and_events_affect_metrics(tmp_path):
    client = make_client(tmp_path)
    client.put(
        "/api/v1/users/reader-1",
        json={"handle": "reader1", "display_name": "Reader One", "bio": ""},
    )
    before = client.get("/api/v1/nodes/ask-stay").json()
    liked = client.put(
        "/api/v1/nodes/ask-stay/reactions/like",
        json={"user_id": "reader-1"},
    ).json()
    assert liked["likes"] == before["likes"] + 1

    for event_type in ["play", "complete"]:
        response = client.post(
            "/api/v1/events",
            json={
                "user_id": "reader-1",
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
        json={"user_id": "reader-1"},
    ).json()
    assert unliked["likes"] == before["likes"]
