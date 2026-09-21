"""The event vocabulary has one owner, and the database no longer keeps a copy of it.

Migration 4 dropped `CHECK (event_type IN (...))` from `events`. That is only a simplification if
two things hold, and each has a test here:

  * nothing else is a second copy of the list. The tuples in `app/event_types.py` are derived from
    its Literals, so these tests compare the derivations against each other rather than restating
    the values - a restated expectation would be the second copy we just removed.
  * the enforcement that moved into Python still refuses what the CHECK refused, and still lets
    through everything it allowed.

The reason the CHECK went is in `_event_type_check_removed`; the short version is that it sat
inside the publish transaction, so a stale one stopped publications rather than analytics.
"""

from __future__ import annotations

import sqlite3
from typing import get_args

import pytest
from test_migrations import create_legacy

from app.clock import now_iso
from app.database import Database
from app.event_types import (
    BRANCH_PUBLISH,
    CLIENT_EVENT_TYPES,
    EVENT_TYPES,
    SERVER_EVENT_TYPES,
    ClientEventType,
    EventType,
    ServerEventType,
)
from app.repository import Repository


def events_ddl(path):
    with sqlite3.connect(path) as conn:
        return conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'events'").fetchone()[0]


def count_events(path, event_type):
    with sqlite3.connect(path) as conn:
        return conn.execute("SELECT COUNT(*) FROM events WHERE event_type = ?", (event_type,)).fetchone()[0]


def test_the_client_and_server_vocabularies_are_disjoint_and_both_non_empty():
    """The split is the security mechanism: a type in both lists is a type a client may report.

    Empty lists are refused first, because two empty sets are disjoint and would pass by proving
    nothing at all.
    """
    assert CLIENT_EVENT_TYPES, "a reader must be able to report something"
    assert SERVER_EVENT_TYPES, "the server records at least its own publications"
    assert not set(CLIENT_EVENT_TYPES) & set(SERVER_EVENT_TYPES)


def test_the_vocabulary_is_derived_rather_than_restated():
    assert EVENT_TYPES == CLIENT_EVENT_TYPES + SERVER_EVENT_TYPES
    assert len(EVENT_TYPES) == len(set(EVENT_TYPES)), "a type declared twice would be silently accepted twice"
    # A union of two Literals is not flattened, so this reads the union's members: the point is
    # that the annotation and the runtime tuple are built from the same two sources.
    assert set(get_args(EventType)) == {ClientEventType, ServerEventType}


def test_the_server_constants_are_the_server_vocabulary():
    """The one place a spelling is genuinely written twice, so it is the one place that can drift.

    `Literal` cannot be built from a constant, so `BRANCH_PUBLISH` restates what `ServerEventType`
    declares. Call sites use the constant and the type uses the Literal; if those come apart, the
    constant stops being a member of the vocabulary and this fails.
    """
    assert {BRANCH_PUBLISH} == set(SERVER_EVENT_TYPES)


def test_the_database_accepts_every_event_type_python_allows(client, db_path):
    """What the CHECK used to decide, the vocabulary now decides - and they must not disagree.

    This is the failure that migration 4 exists to make impossible: a type Python accepts and the
    database refuses is an IntegrityError in production, and inside the publish transaction it
    takes the node with it.

    Counted rather than checked for presence, because the seeded database already holds
    `branch_publish` rows - `seed_demo` publishes through the same service an author uses - so
    mere presence would pass for that type without this test writing anything.
    """
    assert EVENT_TYPES, "this test proves nothing over an empty vocabulary"
    before = {event_type: count_events(db_path, event_type) for event_type in EVENT_TYPES}
    repository = Repository(Database(db_path))
    with repository.db.transaction() as conn:
        for event_type in EVENT_TYPES:
            repository.interactions.insert_event(conn, "last-train", "station", None, event_type, None, now_iso())

    assert {event_type: count_events(db_path, event_type) for event_type in EVENT_TYPES} == {
        event_type: count + 1 for event_type, count in before.items()
    }


def test_an_unknown_event_type_is_refused_before_it_reaches_the_database(client, db_path):
    """The guard that replaced the CHECK, and the proof it is a guard and not a wall.

    Refusing a typo is only half of it: a guard that refused everything would also pass, so a
    known type is written immediately afterwards through the same call.
    """
    repository = Repository(Database(db_path))
    with pytest.raises(ValueError, match="unknown event_type"):
        with repository.db.transaction() as conn:
            repository.interactions.insert_event(conn, "last-train", "station", None, "branch_publsh", None, now_iso())

    assert count_events(db_path, "branch_publsh") == 0
    before = count_events(db_path, BRANCH_PUBLISH)
    with repository.db.transaction() as conn:
        repository.interactions.insert_event(conn, "last-train", "station", None, BRANCH_PUBLISH, None, now_iso())
    assert count_events(db_path, BRANCH_PUBLISH) == before + 1


@pytest.mark.parametrize("event_type", sorted(CLIENT_EVENT_TYPES))
def test_every_client_event_type_is_accepted_at_the_edge(client, db_path, event_type):
    """The other half of the split: widening the vocabulary must not narrow what gets through.

    The server-only test below proves the boundary refuses; this proves it admits. v0.11 Phase 5
    added `story_open`, `draft_started` and `route_backtrack` to `ClientEventType`, and a reader's
    page reporting one must not meet a 422 - a refused event is a metric that silently stays zero.

    Both tests read the same tuples, so a new event type is covered by adding one entry and by no
    test at all.
    """
    before = count_events(db_path, event_type)

    response = client.post("/api/v1/events", json={"story_id": "last-train", "node_id": "station", "event_type": event_type})

    assert response.status_code == 202, response.text
    assert count_events(db_path, event_type) == before + 1


@pytest.mark.parametrize("event_type", sorted(SERVER_EVENT_TYPES))
def test_a_client_cannot_report_any_server_only_event_type(client, db_path, event_type):
    """Every server-only type is refused at the edge, not just the one that exists today.

    `test_clients_cannot_report_publication_or_cross_story_events` pins `branch_publish` by name.
    This pins the list, so the second server-only type added is covered by the same assertion
    without anyone remembering to write it.

    The count, not the presence: the seed already publishes through `StoryService`, so a
    server-only type is legitimately in this database before the request is made.
    """
    before = count_events(db_path, event_type)

    response = client.post("/api/v1/events", json={"story_id": "last-train", "node_id": "station", "event_type": event_type})

    assert response.status_code == 422
    assert count_events(db_path, event_type) == before


def test_neither_install_path_leaves_a_copy_of_the_vocabulary_in_the_database(tmp_path):
    """A fresh install and an upgrade both end with no CHECK, and the upgrade really removed one.

    The parity test in `test_email_migration.py` compares columns and indexes, neither of which
    mentions a CHECK - so it cannot see this constraint at all. The counter-proof is the fixture's
    own DDL before the migration: if that ever stops carrying a CHECK, the assertion below would
    be passing over a database the migration never touched.
    """
    fresh = tmp_path / "fresh.db"
    Database(fresh).initialize()

    legacy = tmp_path / "legacy.db"
    create_legacy(legacy)
    assert "CHECK" in events_ddl(legacy).upper(), "the fixture must start with the constraint migration 4 removes"
    Database(legacy).initialize()

    for path in (fresh, legacy):
        assert "CHECK" not in events_ddl(path).upper(), path


def test_the_rebuild_keeps_every_row_and_the_autoincrement_promise(tmp_path):
    """Rows survive by value, and an id that was already spent is not offered again.

    AUTOINCREMENT exists to promise that; a plain rebuild downgrades it to max(surviving id),
    which is lower once anything has been deleted. The fixture deletes the newest row so the two
    values differ - without that gap, restoring the high-water mark and losing it look identical.
    """
    path = tmp_path / "legacy.db"
    create_legacy(path)
    with sqlite3.connect(path) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("DELETE FROM events WHERE id = (SELECT MAX(id) FROM events)")
        kept = [dict(row) for row in conn.execute("SELECT * FROM events ORDER BY id")]
        high_water = conn.execute("SELECT seq FROM sqlite_sequence WHERE name = 'events'").fetchone()[0]
    assert high_water > len(kept), "the fixture must leave a gap for the promise to mean anything"

    Database(path).initialize()
    # Without this the rest of the test also passes when the migration never ran: an unrebuilt
    # table keeps its rows and its sequence by doing nothing at all.
    assert "CHECK" not in events_ddl(path).upper()

    with sqlite3.connect(path) as conn:
        conn.row_factory = sqlite3.Row
        after = [dict(row) for row in conn.execute("SELECT * FROM events ORDER BY id")]
        assert conn.execute("SELECT seq FROM sqlite_sequence WHERE name = 'events'").fetchone()[0] == high_water
        conn.execute("INSERT INTO events(story_id, event_type, created_at) VALUES ('legacy-story', 'play', ?)", (now_iso(),))
        next_id = conn.execute("SELECT MAX(id) FROM events").fetchone()[0]

    # Projected onto the columns the fixture had: migration 5 adds `event_id` afterwards, and
    # "the row survived the rebuild" is a claim about the values that existed, not about the
    # schema the rebuild happened under.
    assert [{key: row[key] for key in kept[0]} for row in after] == kept
    assert next_id == high_water + 1
