from __future__ import annotations

import sqlite3

from test_api import register


def test_reader_aggregate_returns_choices_lineage_and_safe_authors(client, db_path):
    register(client, "reader-author")
    child = client.post("/api/v1/stories/last-train/nodes", json={
        "parent_id": "station", "title": "社区路线", "choice_label": "留下", "body": "继续", "kind": "community",
    })
    assert child.status_code == 201
    response = client.get("/api/v1/stories/last-train/reader/station")
    assert response.status_code == 200
    body = response.json()
    assert body["story"]["id"] == "last-train"
    assert body["current_node"]["id"] == "station"
    assert {node["id"] for node in body["choices"]} == {"ask-stay", "board-train", child.json()["id"]}
    assert body["lineage"] == []
    assert body["branch_root"] is None
    assert body["authors"]
    assert all(set(author) == {"id", "handle", "display_name", "bio"} for author in body["authors"])
    assert all("email" not in author and "session" not in author for author in body["authors"])


def test_reader_reuses_visibility_policy_for_private_story(client, db_path):
    with sqlite3.connect(db_path) as conn:
        conn.execute("UPDATE stories SET visibility='private' WHERE id='last-train'")
    assert client.get("/api/v1/stories/last-train/reader/station").status_code == 404
