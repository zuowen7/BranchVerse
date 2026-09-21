"""A client may carry its own identity for an event, and the server is what makes it mean one row.

Telemetry is retried. A page posts an event, the response is lost, the page posts it again - and
without an identity for the event itself the second copy is indistinguishable from a reader who
really did open the story twice. So `EventIn.event_id` is optional, and the dedup is
`events_event_id_unique`, a partial unique index that `insert_event` writes against with
`INSERT OR IGNORE`.

Why these tests exist rather than a single "duplicate is refused" case:

  * the mechanism has to be the database. A set in the process forgets on restart, disagrees
    between workers, and is a check-then-act race besides, so the second insert is attempted
    through a *second* Repository and a bare SQL INSERT, not through the same object that wrote
    the first one;
  * an event without a key must still be stored every time. That is what "partial" buys, and a
    plain UNIQUE would break it on the second NULL - so the null case is asserted, not assumed;
  * an upgrade must reach the same place a fresh install starts. The v0.5 fixture carries the
    CHECK constraint migration 4 rebuilds the table around, which is exactly the path where an
    added column can go missing, so both paths are compared and both are asked to enforce.
"""

from __future__ import annotations

import sqlite3

import pytest
from test_api import register
from test_email_migration import schema_shape
from test_migrations import create_legacy

from app.clock import now_iso
from app.database import Database
from app.repository import Repository

TIMESTAMP = "2026-09-07T00:00:00+00:00"
EVENT_ID_MIGRATION = 5
INDEX_NAME = "events_event_id_unique"


def event_payload(event_id=None, event_type="story_open", node_id="station", **overrides):
    payload = {
        "story_id": "last-train",
        "node_id": node_id,
        "event_type": event_type,
        "session_id": "reading-session",
    }
    if event_id is not None:
        payload["event_id"] = event_id
    payload.update(overrides)
    return payload


def stored_with(path, event_id) -> list[dict]:
    with sqlite3.connect(path) as conn:
        conn.row_factory = sqlite3.Row
        return [dict(row) for row in conn.execute("SELECT * FROM events WHERE event_id = ? ORDER BY id", (event_id,))]


def count_without_key(path) -> int:
    with sqlite3.connect(path) as conn:
        return conn.execute("SELECT COUNT(*) FROM events WHERE event_id IS NULL").fetchone()[0]


def seed_minimal(database: Database) -> None:
    """One account, one story, one node - the least an event can reference."""
    with database.transaction() as conn:
        conn.execute(
            "INSERT INTO users(id, handle, display_name, created_at, updated_at) VALUES ('u1','u1','U1',?,?)",
            (TIMESTAMP, TIMESTAMP),
        )
        conn.execute(
            "INSERT INTO stories(id, owner_id, title, created_at, updated_at) VALUES ('s1','u1','S1',?,?)",
            (TIMESTAMP, TIMESTAMP),
        )
        conn.execute(
            """INSERT INTO nodes(id, story_id, title, choice_label, body, author_id, kind, created_at)
               VALUES ('n1','s1','N1','go','body','u1','canon',?)""",
            (TIMESTAMP,),
        )


def index_sql(path) -> str:
    with sqlite3.connect(path) as conn:
        row = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'index' AND name = ?", (INDEX_NAME,)).fetchone()
    return row[0] if row else ""


def null_keys_and_a_duplicate(path) -> tuple[int, bool]:
    """How many keyless events for `s1` the table accepted, and whether a repeat key was refused.

    Scoped to the story `seed_minimal` writes, so a legacy database's own keyless events - which
    are legitimately there and also legitimately NULL - are not counted as if this test had
    inserted them.
    """
    with sqlite3.connect(path) as conn:
        for _ in range(2):
            conn.execute("INSERT INTO events(story_id, event_type, created_at) VALUES ('s1','play',?)", (TIMESTAMP,))
        nulls = conn.execute(
            "SELECT COUNT(*) FROM events WHERE event_id IS NULL AND story_id = 's1'"
        ).fetchone()[0]
        conn.execute(
            "INSERT INTO events(story_id, event_type, created_at, event_id) VALUES ('s1','play',?, 'evt-dup-0001')",
            (TIMESTAMP,),
        )
        try:
            conn.execute(
                "INSERT INTO events(story_id, event_type, created_at, event_id) VALUES ('s1','play',?, 'evt-dup-0001')",
                (TIMESTAMP,),
            )
        except sqlite3.IntegrityError:
            return nulls, True
    return nulls, False


def test_a_retried_report_is_accepted_and_stored_once(client, db_path):
    payload = event_payload("evt-00000001")

    first = client.post("/api/v1/events", json=payload)
    second = client.post("/api/v1/events", json=payload)

    # 202 both times: a duplicate event is not a failure the reader's page should have to handle.
    assert first.status_code == 202, first.text
    assert second.status_code == 202, second.text
    assert first.json()["deduplicated"] is False
    assert second.json()["deduplicated"] is True
    # The replay reports the row that won, not a second, invented identity.
    assert second.json()["id"] == first.json()["id"]
    assert len(stored_with(db_path, "evt-00000001")) == 1


def test_two_keys_are_two_events_and_no_key_is_never_deduplicated(client, db_path):
    for event_id in ("evt-00000002", "evt-00000003"):
        assert client.post("/api/v1/events", json=event_payload(event_id)).status_code == 202
    assert len(stored_with(db_path, "evt-00000002")) == 1
    assert len(stored_with(db_path, "evt-00000003")) == 1

    # No key is not "the same key twice": those rows are outside the partial index entirely.
    before = count_without_key(db_path)
    for _ in range(2):
        assert client.post("/api/v1/events", json=event_payload()).status_code == 202
    assert count_without_key(db_path) == before + 2


def test_the_deduplication_is_the_database_and_not_this_process(db_path):
    """A second Repository over a fresh connection, and then the raw INSERT underneath it."""
    database = Database(db_path)
    database.initialize()
    seed_minimal(database)

    with database.transaction() as conn:
        first = Repository(database).interactions.insert_event(
            conn, "s1", "n1", None, "story_open", "reading-session", now_iso(), "evt-00000010",
        )
    assert first["deduplicated"] is False
    assert first["id"] is not None

    with database.transaction() as conn:
        replay = Repository(database).interactions.insert_event(
            conn, "s1", "n1", None, "story_open", "reading-session", now_iso(), "evt-00000010",
        )
    assert replay["deduplicated"] is True
    assert replay["id"] == first["id"]

    # Nothing about that came from the repository: the index refuses the row on its own.
    with database.transaction() as conn:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO events(story_id, event_type, created_at, event_id) VALUES ('s1','story_open',?, 'evt-00000010')",
                (now_iso(),),
            )


def test_the_index_is_partial_on_both_the_fresh_and_the_upgraded_database(tmp_path):
    """Two install paths, one schema - and the constraint asked to do its job on both.

    The upgraded database comes from the v0.5 fixture, so it reaches this column through
    migration 4's table rebuild and then migration 5's ALTER. That is the path where a column can
    be added to a table that no longer looks like the one SCHEMA creates.
    """
    fresh = tmp_path / "fresh.db"
    Database(fresh).initialize()
    upgraded = tmp_path / "upgraded.db"
    create_legacy(upgraded)
    Database(upgraded).initialize()

    assert index_sql(fresh) and index_sql(upgraded)
    for path in (fresh, upgraded):
        with sqlite3.connect(path) as conn:
            conn.row_factory = sqlite3.Row
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(events)")}
            indexes = {row["name"]: row for row in conn.execute("PRAGMA index_list(events)")}
        assert "event_id" in columns, path
        assert indexes[INDEX_NAME]["unique"] == 1, path
        assert "event_id IS NOT NULL" in index_sql(path), path

        seed_minimal(Database(path))
        nulls, refused = null_keys_and_a_duplicate(path)
        assert nulls == 2, "many keyless events must coexist; a plain UNIQUE would refuse the second"
        assert refused is True, path

    # The general parity test covers every table; this names the one this change moved.
    assert schema_shape(upgraded)["events"] == schema_shape(fresh)["events"]


def test_the_upgraded_database_reaches_the_migration_that_adds_the_key(tmp_path):
    path = tmp_path / "upgraded.db"
    create_legacy(path)
    Database(path).initialize()
    with sqlite3.connect(path) as conn:
        versions = [row[0] for row in conn.execute("SELECT version FROM schema_migrations ORDER BY version")]
    assert EVENT_ID_MIGRATION in versions


@pytest.mark.parametrize("event_id", ["short", "x" * 121])
def test_an_event_id_outside_its_bounds_is_refused_at_the_edge(client, db_path, event_id):
    response = client.post("/api/v1/events", json=event_payload(event_id))
    assert response.status_code == 422
    assert stored_with(db_path, event_id) == []


def test_the_bounds_admit_every_real_key_format_and_read_a_blank_as_absent(client):
    for event_id in ("x" * 8, "x" * 120, "3f1a9c2e-9d4b-4f0a-8c1e-7b2d5a6f0e11"):
        assert client.post("/api/v1/events", json=event_payload(event_id)).status_code == 202
    # A client that always sends the field sends "" when it generated nothing. That is "no key",
    # not a malformed one, and refusing it would drop the event entirely.
    assert client.post("/api/v1/events", json=event_payload("   ")).status_code == 202


def test_a_duplicate_never_blocks_reading_or_publishing(client, db_path):
    payload = event_payload("evt-00000020", event_type="play", node_id="ask-stay")
    assert client.post("/api/v1/events", json=payload).status_code == 202
    assert client.post("/api/v1/events", json=payload).status_code == 202

    assert client.get("/api/v1/stories").status_code == 200
    assert client.get("/api/v1/nodes/ask-stay").status_code == 200

    register(client, "author")
    published = client.post(
        "/api/v1/stories/last-train/nodes",
        json={"parent_id": "station", "title": "雨停之后", "choice_label": "走出去", "body": "雨停了。", "kind": "community"},
    )
    assert published.status_code == 201, published.text
    # The server's own fact is recorded once for that node, whatever the client reported.
    with sqlite3.connect(db_path) as conn:
        assert conn.execute(
            "SELECT COUNT(*) FROM events WHERE event_type = 'branch_publish' AND node_id = ?",
            (published.json()["id"],),
        ).fetchone()[0] == 1
