"""The first round's funnel: what it counts, what a conversion is a ratio of, and what it reads.

The numbers in the pure test are hand-checked, not snapshotted: three sessions, two of which
reach a choice, one of which comes back for a second, two of which open the editor, one of which
publishes. Every rate below is a division of session counts, never of event counts - a reader who
clicked three choices is one reader who chose - and "average choices" is the one place an event
count is the numerator, because an average per session is what the milestone asks for.

The integration test writes the same shape through `insert_event` into a real database and asks
SQL for the answer, so the aggregation and the arithmetic are checked against each other rather
than against themselves.
"""

from __future__ import annotations

import json
import sqlite3

import pytest
from test_migrations import create_legacy

from app.clock import now_iso
from app.database import Database
from app.event_types import BRANCH_PUBLISH, CLIENT_EVENT_TYPES, EVENT_TYPES, SERVER_EVENT_TYPES
from app.product_metrics import (
    BRANCH_OPEN,
    CHOICE_SELECT,
    COMPLETE,
    CREATION_STAGES,
    DRAFT_STARTED,
    FUNNEL_STAGES,
    PLAY,
    READING_STAGES,
    ROUTE_BACKTRACK,
    STORY_OPEN,
    build_report,
    format_markdown,
    main,
    measure,
)
from app.repository import Repository

TIMESTAMP = "2026-09-07T00:00:00+00:00"

# Three reading sessions, in the shape `_session_profiles` returns them. `c` publishes; `a`
# chooses twice and drafts once; `b` chooses once and backtracks. One session per line of the
# funnel outcome the first test round is trying to distinguish.
PROFILES = [
    {
        "session_id": "a", STORY_OPEN: 1, PLAY: 3, CHOICE_SELECT: 2, ROUTE_BACKTRACK: 0, COMPLETE: 1,
        BRANCH_OPEN: 2, DRAFT_STARTED: 1, BRANCH_PUBLISH: 0, "distinct_nodes": 4,
    },
    {
        "session_id": "b", STORY_OPEN: 1, PLAY: 1, CHOICE_SELECT: 1, ROUTE_BACKTRACK: 1, COMPLETE: 0,
        BRANCH_OPEN: 0, DRAFT_STARTED: 0, BRANCH_PUBLISH: 0, "distinct_nodes": 2,
    },
    {
        "session_id": "c", STORY_OPEN: 1, PLAY: 0, CHOICE_SELECT: 0, ROUTE_BACKTRACK: 0, COMPLETE: 0,
        BRANCH_OPEN: 1, DRAFT_STARTED: 1, BRANCH_PUBLISH: 1, "distinct_nodes": 1,
    },
]
# Two events arrived with no session at all - still stored, still counted in the totals, and not
# folded into a session bucket that would report readers who do not exist.
TOTALS = [
    {"event_type": STORY_OPEN, "events": 3, "sessionless": 0},
    {"event_type": PLAY, "events": 4, "sessionless": 2},
    {"event_type": CHOICE_SELECT, "events": 3, "sessionless": 0},
    {"event_type": ROUTE_BACKTRACK, "events": 1, "sessionless": 0},
    {"event_type": COMPLETE, "events": 1, "sessionless": 0},
    {"event_type": BRANCH_OPEN, "events": 3, "sessionless": 0},
    {"event_type": DRAFT_STARTED, "events": 2, "sessionless": 0},
    {"event_type": BRANCH_PUBLISH, "events": 1, "sessionless": 0},
]
TOP_NODES = [{"node_id": "s1-n2", "branch_opens": 2}, {"node_id": "s1-n1", "branch_opens": 1}]


def stages(report_stages):
    return {stage.event_type: (stage.events, stage.sessions) for stage in report_stages}


def count_events(path) -> int:
    with sqlite3.connect(path) as conn:
        return conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]


def test_every_funnel_stage_is_an_event_type_the_vocabulary_owns():
    """The funnel names event types; it does not define them.

    A rename in `app/event_types.py` that this module did not follow would otherwise report zeroes
    - a silent, believable answer - instead of failing here. The reading stages are all
    client-observed; `branch_publish` is a server fact and is not something a browser may report.
    """
    assert set(FUNNEL_STAGES) <= set(EVENT_TYPES), sorted(set(FUNNEL_STAGES) - set(EVENT_TYPES))
    assert set(READING_STAGES) <= set(CLIENT_EVENT_TYPES)
    assert BRANCH_PUBLISH in CREATION_STAGES
    assert BRANCH_PUBLISH in SERVER_EVENT_TYPES
    assert BRANCH_PUBLISH not in CLIENT_EVENT_TYPES


def test_the_funnel_over_a_known_event_set_is_the_hand_computed_one():
    report = build_report(session_profiles=PROFILES, event_totals=TOTALS, top_branch_nodes=TOP_NODES, generated_at=TIMESTAMP)

    assert report.generated_at == TIMESTAMP
    assert report.unique_sessions == 3
    assert report.events_without_session == 2
    # `events` is what the stage was reported as; `sessions` is how many sessions reached it.
    assert stages(report.reading) == {
        STORY_OPEN: (3, 3),
        PLAY: (4, 2),
        CHOICE_SELECT: (3, 2),
        ROUTE_BACKTRACK: (1, 1),
        COMPLETE: (1, 1),
    }
    assert stages(report.creation) == {
        BRANCH_OPEN: (3, 2),
        DRAFT_STARTED: (2, 2),
        BRANCH_PUBLISH: (1, 1),
    }
    assert report.conversions == pytest.approx({
        "story_open_to_choice_select": 2 / 3,
        "story_open_to_branch_open": 2 / 3,
        "story_open_to_complete": 1 / 3,
        "branch_open_to_draft_started": 1.0,
        "draft_started_to_branch_publish": 0.5,
        "branch_open_to_branch_publish": 0.5,
    })
    assert report.completion_rate == pytest.approx(1 / 3)
    # Three choices over three sessions. One session chose more than once, which is the earliest
    # signal that a reader is exploring the graph rather than passing through it.
    assert report.average_choices_per_session == pytest.approx(1.0)
    assert report.average_nodes_per_session == pytest.approx(7 / 3)
    assert report.sessions_with_second_choice == 1
    assert [(node.node_id, node.branch_opens) for node in report.top_branch_triggering_nodes] == [("s1-n2", 2), ("s1-n1", 1)]


def test_a_stage_a_session_never_reached_counts_as_zero():
    """A row missing a stage is a session that did not reach it, not a missing measurement."""
    report = build_report(session_profiles=[{"session_id": "a", STORY_OPEN: 1}])
    assert report.unique_sessions == 1
    assert stages(report.reading) == {
        STORY_OPEN: (0, 1),
        PLAY: (0, 0),
        CHOICE_SELECT: (0, 0),
        ROUTE_BACKTRACK: (0, 0),
        COMPLETE: (0, 0),
    }
    assert report.completion_rate == 0.0


def test_an_empty_funnel_is_zeroes_and_not_a_division_error():
    report = build_report(session_profiles=[], event_totals=[])
    assert report.unique_sessions == 0
    assert report.events_without_session == 0
    assert all(rate == 0.0 for rate in report.conversions.values())
    assert report.completion_rate == 0.0
    assert report.average_choices_per_session == 0.0
    assert report.average_nodes_per_session == 0.0
    assert report.sessions_with_second_choice == 0
    assert report.top_branch_triggering_nodes == []


def seed_reading_world(database: Database, story_id: str = "s1") -> None:
    """One account, one story, four nodes - the least the events below can reference.

    Every id is story-scoped so a second story can be seeded into the same database.
    """
    owner = f"{story_id}-u1"
    with database.transaction() as conn:
        conn.execute(
            "INSERT INTO users(id, handle, display_name, created_at, updated_at) VALUES (?, ?, 'U1', ?, ?)",
            (owner, owner, TIMESTAMP, TIMESTAMP),
        )
        conn.execute(
            "INSERT INTO stories(id, owner_id, title, created_at, updated_at) VALUES (?, ?, 'S1', ?, ?)",
            (story_id, owner, TIMESTAMP, TIMESTAMP),
        )
        for node_id in [f"{story_id}-n{index}" for index in (1, 2, 3, 4)]:
            conn.execute(
                """INSERT INTO nodes(id, story_id, title, choice_label, body, author_id, kind, created_at)
                   VALUES (?, ?, 'N', 'go', 'body', ?, 'canon', ?)""",
                (node_id, story_id, owner, TIMESTAMP),
            )


def record(database: Database, story_id: str, session_id: str | None, event_type: str, node_id: str) -> None:
    with database.transaction() as conn:
        Repository(database).interactions.insert_event(
            conn, story_id, node_id, None, event_type, session_id, now_iso(),
        )


def write_the_known_event_set(database: Database, story_id: str = "s1") -> None:
    """The same three sessions as `PROFILES`, in the order a reader would produce them."""
    node = {index: f"{story_id}-n{index}" for index in (1, 2, 3, 4)}
    for event_type, suffix in [
        (STORY_OPEN, 1), (PLAY, 1), (PLAY, 2), (PLAY, 3),
        (CHOICE_SELECT, 2), (CHOICE_SELECT, 3), (COMPLETE, 4),
        (BRANCH_OPEN, 2), (BRANCH_OPEN, 2), (DRAFT_STARTED, 2),
    ]:
        record(database, story_id, "a", event_type, node[suffix])
    for event_type, suffix in [(STORY_OPEN, 1), (PLAY, 1), (CHOICE_SELECT, 2), (ROUTE_BACKTRACK, 1)]:
        record(database, story_id, "b", event_type, node[suffix])
    for event_type, suffix in [(STORY_OPEN, 1), (BRANCH_OPEN, 1), (DRAFT_STARTED, 1), (BRANCH_PUBLISH, 1)]:
        record(database, story_id, "c", event_type, node[suffix])


def test_the_funnel_is_read_from_sql_aggregates_over_the_events_table(tmp_path):
    """The same shape as the pure test, through the whole read path: INSERT, SQL, arithmetic."""
    database = Database(tmp_path / "metrics.db")
    database.initialize()
    seed_reading_world(database)
    write_the_known_event_set(database)

    report = measure(database, generated_at=TIMESTAMP)

    assert report.generated_at == TIMESTAMP
    assert report.unique_sessions == 3
    assert report.events_without_session == 0
    assert stages(report.reading) == {
        STORY_OPEN: (3, 3),
        PLAY: (4, 2),
        CHOICE_SELECT: (3, 2),
        ROUTE_BACKTRACK: (1, 1),
        COMPLETE: (1, 1),
    }
    assert stages(report.creation) == {
        BRANCH_OPEN: (3, 2),
        DRAFT_STARTED: (2, 2),
        BRANCH_PUBLISH: (1, 1),
    }
    assert report.conversions["story_open_to_choice_select"] == pytest.approx(2 / 3)
    assert report.conversions["branch_open_to_branch_publish"] == pytest.approx(0.5)
    assert report.average_choices_per_session == pytest.approx(1.0)
    assert report.average_nodes_per_session == pytest.approx(7 / 3)
    assert report.sessions_with_second_choice == 1
    assert [(node.node_id, node.branch_opens) for node in report.top_branch_triggering_nodes] == [("s1-n2", 2), ("s1-n1", 1)]


def test_a_keyless_event_is_counted_in_the_totals_and_in_no_session(tmp_path):
    database = Database(tmp_path / "metrics.db")
    database.initialize()
    seed_reading_world(database)
    write_the_known_event_set(database)
    record(database, "s1", None, PLAY, "s1-n1")

    report = measure(database)

    assert report.unique_sessions == 3
    assert report.events_without_session == 1
    assert stages(report.reading)[PLAY] == (5, 2), "the event counts, the session does not"


def test_the_funnel_can_be_scoped_to_one_story(tmp_path):
    database = Database(tmp_path / "metrics.db")
    database.initialize()
    seed_reading_world(database, story_id="s1")
    seed_reading_world(database, story_id="s2")
    write_the_known_event_set(database, story_id="s1")
    record(database, "s2", "z", STORY_OPEN, "s2-n1")

    everything = measure(database)
    one_story = measure(database, story_id="s1")

    assert everything.unique_sessions == 4
    assert one_story.unique_sessions == 3
    assert stages(one_story.reading)[STORY_OPEN] == (3, 3)
    assert one_story.story_id == "s1"
    assert everything.story_id is None


def test_an_upgraded_database_accepts_every_stage_the_funnel_reads(tmp_path):
    """The CHECK migration 4 removed used to refuse every type after `choice_select`.

    So the upgrade path is where a new stage is most likely to be unreportable - and a stage the
    schema cannot store reports zero forever, which looks exactly like nobody doing it.
    """
    path = tmp_path / "upgraded.db"
    create_legacy(path)
    Database(path).initialize()
    with sqlite3.connect(path) as conn:
        for stage in FUNNEL_STAGES:
            conn.execute(
                "INSERT INTO events(story_id, event_type, created_at) VALUES ('legacy-story', ?, ?)",
                (stage, TIMESTAMP),
            )

    report = measure(Database(path))

    assert all(stage.events >= 1 for stage in report.reading + report.creation)


def test_the_report_renders_as_markdown_and_as_json(tmp_path, capsys):
    database = Database(tmp_path / "metrics.db")
    database.initialize()
    seed_reading_world(database)
    write_the_known_event_set(database)

    markdown = format_markdown(measure(database, generated_at=TIMESTAMP))
    assert "| story_open | 3 | 3 |" in markdown
    assert "story_open_to_choice_select: 66.7%" in markdown
    assert "| s1-n2 | 2 |" in markdown

    # The command the milestone runs: one invocation, one report, no server and no scheduler.
    assert main(["--db", str(database.path), "--json"]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["unique_sessions"] == 3
    assert printed["conversions"]["branch_open_to_branch_publish"] == pytest.approx(0.5)


def test_the_command_refuses_a_database_that_is_not_there(tmp_path):
    with pytest.raises(SystemExit) as exit_info:
        main(["--db", str(tmp_path / "missing.db")])
    assert exit_info.value.code == 2


def test_measure_accepts_a_connection_a_database_or_the_repository(tmp_path):
    """Three things a caller might already hold, one report - and none of them is copied."""
    database = Database(tmp_path / "metrics.db")
    database.initialize()
    seed_reading_world(database)
    write_the_known_event_set(database)
    expected = measure(database, generated_at=TIMESTAMP)

    with database.connect() as conn:
        assert measure(conn, generated_at=TIMESTAMP) == expected
    assert measure(Repository(database), generated_at=TIMESTAMP) == expected
    # A connection the caller owns is left open: closing something lent to us would break it.
    with database.connect() as conn:
        measure(conn)
        assert conn.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 18
    with pytest.raises(TypeError, match="sqlite3.Connection"):
        measure(object())


def test_the_metrics_module_asks_the_database_for_nothing_but_selects(tmp_path):
    """Analytics reads the events table. It does not write to it, and it has no side effects."""
    database = Database(tmp_path / "metrics.db")
    database.initialize()
    seed_reading_world(database)
    write_the_known_event_set(database)
    before = count_events(database.path)
    statements: list[str] = []

    with database.connect() as conn:
        conn.set_trace_callback(statements.append)
        measure(conn)

    assert statements, "the trace must have seen the queries, or this proves nothing"
    assert all(statement.lstrip().upper().startswith("SELECT") for statement in statements)
    assert count_events(database.path) == before
