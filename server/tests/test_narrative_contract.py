from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from test_api import register

from app.database import Database
from app.route_rules import hot_score, provenance


def test_shared_narrative_contract_has_identical_roots_depths_and_rankings():
    fixture = json.loads((Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "narrative-contract.json").read_text(encoding="utf-8"))
    now = datetime.fromisoformat(fixture["asOf"])
    resolved = {}
    scores = {}
    for node in fixture["nodes"]:
        parent = resolved.get(node["parentId"])
        actual = provenance(node["id"], node["kind"], parent)
        expected = node.get("provenance")
        assert actual == {
            "branched_from_node_id": expected["branchedFromNodeId"] if expected else None,
            "branch_root_node_id": expected["branchRootId"] if expected else None,
            "branch_depth": expected["depth"] if expected else 0,
        }
        resolved[node["id"]] = {"id": node["id"], **actual}
        scores[node["id"]] = hot_score(node["likes"], node["plays"], node["completions"], node["createdAt"], now)
        assert scores[node["id"]] == node["expectedHotScore"]
    assert sorted(scores, key=scores.get, reverse=True) == fixture["expectedOrder"]["hot"]
    assert [node["id"] for node in sorted(fixture["nodes"], key=lambda node: node["createdAt"], reverse=True)] == fixture["expectedOrder"]["newest"]
    assert [node["id"] for node in sorted(fixture["nodes"], key=lambda node: (node["kind"] != "canon", -scores[node["id"]]))] == fixture["expectedOrder"]["canon"]


def test_node_list_batches_metrics_in_a_bounded_number_of_queries(client, db_path, monkeypatch):
    user = register(client, "reader")
    assert client.put("/api/v1/nodes/ask-stay/reactions/like").status_code == 200
    for event in ["play", "complete"]:
        assert client.post("/api/v1/events", json={"story_id": "last-train", "node_id": "ask-stay", "event_type": event}).status_code == 202
    statements = []
    original = Database.connect

    @contextmanager
    def traced(database):
        with original(database) as connection:
            connection.set_trace_callback(lambda query: statements.append(query) if query.lstrip().upper().startswith(("SELECT", "WITH")) else None)
            yield connection

    monkeypatch.setattr(Database, "connect", traced)
    baseline = client.get("/api/v1/stories/last-train/nodes")
    assert baseline.status_code == 200
    small_count = len(statements)
    with sqlite3.connect(db_path) as conn:
        for index in range(60):
            node_id = f"bulk-{index}"
            conn.execute("INSERT INTO nodes(id,story_id,parent_id,title,choice_label,body,author_id,kind,branched_from_node_id,branch_root_node_id,branch_depth,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (node_id, "last-train", "station", "Bulk route", "Continue", "Bulk content", user["id"], "community", "station", node_id, 1, "2026-09-08T00:00:00+00:00"))
    statements.clear()
    response = client.get("/api/v1/stories/last-train/nodes")
    assert response.status_code == 200
    assert len(response.json()) == len(baseline.json()) + 60
    assert len(statements) <= small_count + 2, statements
    assert len(statements) <= 12, statements
    liked = next(node for node in response.json() if node["id"] == "ask-stay")
    assert liked["likes"] >= 1
    assert liked["plays"] == 1
    assert liked["completions"] == 1
    assert liked["viewer_has_liked"] is True


def test_equal_rankings_are_stable_by_node_id(client, db_path):
    with sqlite3.connect(db_path) as conn:
        conn.execute("UPDATE nodes SET created_at = ?, base_likes = 0 WHERE story_id = 'last-train'", ("2026-09-08T00:00:00+00:00",))
    for ranking in ["hot", "newest", "canon"]:
        response = client.get(f"/api/v1/stories/last-train/nodes?ranking={ranking}")
        assert response.status_code == 200
        expected = ["board-train", "station", "ask-stay"] if ranking == "canon" else ["ask-stay", "board-train", "station"]
        assert [node["id"] for node in response.json()] == expected


def test_newest_ranking_compares_instants_across_timezone_offsets(client, db_path):
    with sqlite3.connect(db_path) as conn:
        conn.executemany("UPDATE nodes SET created_at = ? WHERE id = ?", [
            ("2026-09-08T00:00:00+00:00", "ask-stay"),
            ("2026-09-08T09:00:00+10:00", "board-train"),
            ("2026-09-07T20:00:00-05:00", "station"),
        ])
    response = client.get("/api/v1/stories/last-train/nodes?ranking=newest")
    assert response.status_code == 200
    assert [node["id"] for node in response.json()] == ["station", "ask-stay", "board-train"]
