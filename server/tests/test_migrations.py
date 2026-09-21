from __future__ import annotations

import hashlib
import hmac
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient

from app.database import MIGRATIONS, Database
from app.main import create_app

TIMESTAMP = "2026-09-07T00:00:00+00:00"
SECRET = "branchverse-test-session-secret"
TABLES = ("users", "auth_accounts", "sessions", "stories", "nodes", "reactions", "events")
# The columns an upgrade from the v0.5 fixture may introduce, per table. Declared rather than
# ignored: an upgrade that adds a column nobody named still fails below. `users` gains the address
# and its verification state (migration 3), `events` the client's dedup key (migration 5), and
# `stories`/`nodes` the Creator, Story-lifecycle and derivation columns of migration 6.
ADDED_COLUMNS = {
    "users": {"email", "email_verified_at"},
    "events": {"event_id"},
    "stories": {
        "status", "branch_policy", "derivation_policy", "moderation_state", "derivation_kind",
        "forked_from_story_id", "forked_from_node_id", "origin_story_id", "derivation_depth",
    },
    "nodes": {"moderation_state", "derivation_permission"},
}
# Of those, the ones an existing row must come out of holding nothing: an account that predates
# registration has no address, and an event that predates client keys has none. The rest of
# migration 6's columns are deliberately *not* here - it backfills them, because a Story that
# existed before the lifecycle did was published by definition - so they are asserted by value
# instead, in `BACKFILLED` below and by the fresh/upgraded parity test in `test_email_migration.py`.
EMPTY_WHEN_ADDED = {"email", "email_verified_at", "event_id"}
# What an upgraded row holds in the columns the migration fills rather than leaves empty.
# `origin_story_id` points at the row itself, so it is written as a function of the row: that
# self-reference is what makes "walk forked_from_story_id until it stops" terminate at the Story a
# line began in.
BACKFILLED = {
    "stories": {
        "status": "published",
        "branch_policy": "open",
        "derivation_policy": "open",
        "moderation_state": "active",
        "derivation_kind": "original",
        "forked_from_story_id": None,
        "forked_from_node_id": None,
        "origin_story_id": lambda row: row["id"],
        "derivation_depth": 0,
    },
    # A community route written before the consent field existed keeps `story_only`: the migration
    # must not license old contributions for derivation retroactively.
    "nodes": {"moderation_state": "active", "derivation_permission": "story_only"},
}


def snapshot(path):
    with sqlite3.connect(path) as conn:
        conn.row_factory = sqlite3.Row
        return {table: [dict(row) for row in conn.execute(f"SELECT * FROM {table} ORDER BY rowid")] for table in TABLES}


def schema_snapshot(path):
    with sqlite3.connect(path) as conn:
        return conn.execute("SELECT type,name,sql FROM sqlite_master ORDER BY name").fetchall()


def create_legacy(path):
    schema = (Path(__file__).parent / "fixtures" / "v05.sql").read_text(encoding="utf-8")
    with sqlite3.connect(path) as conn:
        conn.executescript(schema)
        for user_id in ["legacy-owner", "legacy-author"]:
            conn.execute("INSERT INTO users(id,handle,display_name,bio,created_at,updated_at) VALUES (?,?,?,?,?,?)", (user_id, user_id, user_id, "Existing biography", TIMESTAMP, TIMESTAMP))
        conn.execute("INSERT INTO auth_accounts VALUES (?,?,?)", ("legacy-owner", PasswordHasher().hash("legacy-password"), TIMESTAMP))
        token_hash = hmac.new(SECRET.encode(), b"legacy-session-token", hashlib.sha256).hexdigest()
        conn.execute("INSERT INTO sessions VALUES (?,?,?,?)", (token_hash, "legacy-owner", "2050-01-01T00:00:00+00:00", TIMESTAMP))
        for story_id, root_id in [("legacy-story", "legacy-root"), ("other-story", "other-root")]:
            conn.execute("INSERT INTO stories(id,owner_id,title,subtitle,description,tags_json,root_node_id,visibility,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)", (story_id, "legacy-owner", "Existing story", "Subtitle", "Description", '["legacy"]', root_id, "public", TIMESTAMP, TIMESTAMP))
        for node_id, story, parent, kind, branch_root, depth in [
            ("legacy-root", "legacy-story", None, "canon", None, 0),
            ("route-a", "legacy-story", "legacy-root", "community", "route-a", 1),
            ("route-b", "legacy-story", "route-a", "community", "route-a", 2),
            ("other-root", "other-story", None, "canon", None, 0),
        ]:
            conn.execute("INSERT INTO nodes(id,story_id,parent_id,title,choice_label,body,author_id,kind,ending,base_likes,branched_from_node_id,branch_root_node_id,branch_depth,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (node_id, story, parent, node_id, "Existing choice", "Original content must survive.", "legacy-author", kind, int(node_id == "route-b"), 3, parent, branch_root, depth, TIMESTAMP))
        conn.execute("INSERT INTO reactions VALUES (?,?,?,?)", ("legacy-owner", "route-b", "like", TIMESTAMP))
        for event_type in ["play", "complete", "branch_publish"]:
            conn.execute("INSERT INTO events(user_id,story_id,node_id,event_type,session_id,created_at) VALUES (?,?,?,?,?,?)", ("legacy-owner", "legacy-story", "route-b", event_type, "old-reading-session", TIMESTAMP))


def test_empty_database_migrates_once_without_backup(tmp_path):
    path = tmp_path / "new.db"
    database = Database(path)
    database.initialize()
    with database.connect() as conn:
        # Derived rather than spelled out: the contract is "every registered migration ran, in
        # order, and was recorded", not "there happen to be three".
        assert MIGRATIONS, "MIGRATIONS must not be empty"
        assert [row[0] for row in conn.execute("SELECT version FROM schema_migrations ORDER BY version")] == [version for version, _ in MIGRATIONS]
        assert conn.execute("SELECT COUNT(*) FROM publish_requests").fetchone()[0] == 0
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    before = schema_snapshot(path)
    database.initialize()
    assert schema_snapshot(path) == before
    assert list(tmp_path.glob("new.db.backup-*.sqlite3")) == []


def test_concurrent_legacy_initialization_applies_migrations_and_backup_once(tmp_path):
    path = tmp_path / "concurrent.db"
    create_legacy(path)
    before = snapshot(path)
    start = Barrier(2)

    def initialize():
        start.wait(timeout=10)
        Database(path).initialize()

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(initialize) for _ in range(2)]
        for future in futures:
            future.result(timeout=20)
    with sqlite3.connect(path) as conn:
        # The v0.5 database already carries the v1 tables, so the baseline is skipped and only
        # the migrations that actually changed something are recorded.
        assert conn.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall() == [(version,) for version, _ in MIGRATIONS if version != 1]
        assert conn.execute("SELECT branch_root_node_id FROM nodes WHERE id = 'route-b'").fetchone()[0] == "route-b"
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    backups = list(tmp_path.glob("concurrent.db.backup-*.sqlite3"))
    assert len(backups) == 1
    assert snapshot(backups[0]) == before


def test_legacy_migration_preserves_content_identity_and_live_accounts(tmp_path, monkeypatch):
    path = tmp_path / "legacy.db"
    create_legacy(path)
    before = snapshot(path)
    database = Database(path)
    database.initialize()
    after = snapshot(path)
    # Migration 2 rewrites node provenance, and is the only thing allowed to change a value that
    # already existed. Everything else survives by value, including the columns this upgrade adds,
    # which are asserted against what they are supposed to be rather than merely not-NULL.
    provenance_columns = {"branched_from_node_id", "branch_root_node_id", "branch_depth"}
    for table in TABLES:
        allowed_changes = provenance_columns if table == "nodes" else set()
        added = ADDED_COLUMNS.get(table, set())
        expected_novel = dict.fromkeys(added) | BACKFILLED.get(table, {})
        # Columns that did not exist before the upgrade are compared against what they are
        # supposed to hold below, not against their own absence: a row that gains a column has no
        # previous value for it, so including it here would compare a value with nothing.
        for previous, migrated in zip(before[table], after[table], strict=True):
            assert {
                key: value for key, value in previous.items() if key not in allowed_changes | added
            } == {
                key: value for key, value in migrated.items() if key not in allowed_changes | added
            }, table
            novel = set(migrated) - set(previous)
            assert novel <= added, table
            for column in novel:
                want = expected_novel[column]
                assert migrated[column] == (want(migrated) if callable(want) else want), (table, column)
            # An address or a client key invented for a row that already existed would be a lie.
            assert all(migrated[column] is None for column in novel & EMPTY_WHEN_ADDED), table
    migrated = {node["id"]: node for node in after["nodes"]}
    assert migrated["route-a"]["branch_root_node_id"] == "route-a"
    assert migrated["route-b"]["branch_root_node_id"] == "route-b"
    assert migrated["route-b"]["branch_depth"] == 2
    # The old community routes are not retroactively licensed for derivation, one by one: this is
    # the promise migration 6 makes with `derivation_permission`'s default.
    assert migrated["route-a"]["derivation_permission"] == "story_only"
    assert migrated["route-b"]["derivation_permission"] == "story_only"
    assert migrated["legacy-root"]["derivation_permission"] == "story_only"
    # And every pre-existing Story is published, which is what keeps the catalog from going empty
    # on the day the lifecycle columns arrive.
    stories = {story["id"]: story for story in after["stories"]}
    assert stories["legacy-story"]["status"] == "published"
    assert stories["legacy-story"]["origin_story_id"] == "legacy-story"
    assert stories["legacy-story"]["derivation_depth"] == 0
    assert stories["other-story"]["status"] == "published"
    assert all(story["origin_story_id"] == story["id"] for story in after["stories"])
    backups = list(tmp_path.glob("legacy.db.backup-*.sqlite3"))
    assert len(backups) == 1
    assert snapshot(backups[0]) == before
    assert not any(row[1] == "schema_migrations" for row in schema_snapshot(backups[0]))
    database.initialize()
    assert list(tmp_path.glob("legacy.db.backup-*.sqlite3")) == backups
    monkeypatch.setenv("BRANCHVERSE_SESSION_SECRET", SECRET)
    monkeypatch.setenv("BRANCHVERSE_COOKIE_SECURE", "0")
    with TestClient(create_app(path, seed=False)) as client:
        client.cookies.set("branchverse_session", "legacy-session-token")
        assert client.get("/api/v1/auth/me").json()["id"] == "legacy-owner"
        assert client.get("/api/v1/nodes/route-b").json()["viewer_has_liked"] is True
        client.cookies.clear()
        assert client.post("/api/v1/auth/login", json={"identifier": "legacy-owner", "password": "legacy-password"}).status_code == 200


@pytest.mark.parametrize("invalid", ["cycle", "missing-parent", "cross-story", "extra-root"])
def test_invalid_legacy_graph_rolls_back_the_entire_migration(tmp_path, invalid):
    path = tmp_path / "invalid.db"
    create_legacy(path)
    with sqlite3.connect(path) as conn:
        if invalid == "cycle":
            conn.execute("UPDATE nodes SET parent_id = 'route-b' WHERE id = 'route-a'")
        elif invalid == "missing-parent":
            conn.execute("UPDATE nodes SET parent_id = 'missing' WHERE id = 'route-a'")
        elif invalid == "cross-story":
            conn.execute("UPDATE nodes SET parent_id = 'other-root' WHERE id = 'route-a'")
        else:
            conn.execute("UPDATE nodes SET parent_id = NULL WHERE id = 'route-b'")
    before_schema, before_data = schema_snapshot(path), snapshot(path)
    with pytest.raises(ValueError):
        Database(path).initialize()
    assert schema_snapshot(path) == before_schema
    assert snapshot(path) == before_data
    backups = list(tmp_path.glob("invalid.db.backup-*.sqlite3"))
    assert len(backups) == 1
    assert snapshot(backups[0]) == before_data
