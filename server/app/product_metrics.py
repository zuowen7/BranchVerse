"""The first round's product funnel, read out of the events table and nothing else.

`docs/text-platform-v0.11.md` §16.5 names the two funnels the first real-user test has to answer
for, and `docs/reader-experience-v0.12.md` §19 names the behaviour around them:

    reading    story_open -> play -> choice_select -> complete   (+ route_backtrack)
    creation   branch_open -> draft_started -> branch_publish

and the questions underneath them: how many readers who open a story choose anything, how many
choices a session makes, whether a session comes back for a second route, where continuation
interest starts and where it dies.

Three properties are deliberate, and each is what makes this module testable rather than merely
present:

* **One source of truth for the numbers.** The reading happens in SQL against `events` - the same
  table the product already writes - and the arithmetic happens in `build_report`, which takes
  plain rows and touches no database. A test can therefore assert exact funnel numbers over a
  hand-written event set, not just "the query did not crash".
* **Sessions, not events, decide a conversion.** `sessions` counts the reading sessions that
  reached a stage at least once. A reader who clicked three choices is one reader who chose;
  dividing event counts would let one enthusiastic reader outweigh three others.
* **Nothing here is wired to anything.** No scheduler, no background thread, no request path and
  no dependency: `python -m app.product_metrics --db ...` runs one query set and prints. v0.11 §17.2
  says a real-time dashboard is not what this stage needs, and a report that can only be produced
  by a running process would be exactly that.

Analytics is not training data (AGENTS.md §9). Nothing in this module exports story bodies or
anything else a reader typed - it counts events that are already stored.
"""

from __future__ import annotations

import argparse
import os
import sqlite3
from collections.abc import Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from typing import Any

from .clock import now_iso
from .database import Database
from .event_types import BRANCH_PUBLISH
from .schemas import BranchTriggerOut, FunnelStageOut, ProductMetricsOut

# The stage names, in the order the docs read them. These are spellings of event types and not a
# second vocabulary: `app/event_types.py` still owns which names exist, and
# `test_product_metrics.py` asserts every stage here is a member of `EVENT_TYPES`, so a rename
# there fails here instead of silently reporting zeroes.
STORY_OPEN = "story_open"
PLAY = "play"
CHOICE_SELECT = "choice_select"
ROUTE_BACKTRACK = "route_backtrack"
COMPLETE = "complete"
BRANCH_OPEN = "branch_open"
DRAFT_STARTED = "draft_started"

READING_STAGES: tuple[str, ...] = (STORY_OPEN, PLAY, CHOICE_SELECT, ROUTE_BACKTRACK, COMPLETE)
# `branch_publish` is imported rather than spelled again: it is a server-established fact, and the
# vocabulary module already answers to that name.
CREATION_STAGES: tuple[str, ...] = (BRANCH_OPEN, DRAFT_STARTED, BRANCH_PUBLISH)
FUNNEL_STAGES: tuple[str, ...] = READING_STAGES + CREATION_STAGES

TOP_NODES_DEFAULT = 10
# The funnel's transitions as (reported name, the stage reached first, the stage reached after).
# Written out rather than generated so the output is a stable contract: a script that reads
# `conversions` should not have to know how the keys are built.
CONVERSION_NAMES: tuple[tuple[str, str, str], ...] = (
    ("story_open_to_choice_select", STORY_OPEN, CHOICE_SELECT),
    ("story_open_to_branch_open", STORY_OPEN, BRANCH_OPEN),
    ("story_open_to_complete", STORY_OPEN, COMPLETE),
    ("branch_open_to_draft_started", BRANCH_OPEN, DRAFT_STARTED),
    ("draft_started_to_branch_publish", DRAFT_STARTED, BRANCH_PUBLISH),
    ("branch_open_to_branch_publish", BRANCH_OPEN, BRANCH_PUBLISH),
)


def _rows(cursor: sqlite3.Cursor) -> list[dict[str, Any]]:
    """Rows as dictionaries, whatever `row_factory` the caller's connection happens to have.

    `Database.connect` sets `sqlite3.Row`, a test may hand in a bare connection, and this module
    should not care which - nor mutate a connection it was lent.
    """
    columns = [description[0] for description in cursor.description or ()]
    return [dict(zip(columns, row, strict=True)) for row in cursor.fetchall()]


def _stage_columns(stages: Sequence[str]) -> str:
    """The per-session sums, one column per stage.

    The event names travel as bind parameters; only the alias - which is a stage name from this
    module's own tuple and never a client value - is written into the statement.
    """
    return ", ".join(f'SUM(CASE WHEN event_type = ? THEN 1 ELSE 0 END) AS "{stage}"' for stage in stages)


def _session_profiles(conn: sqlite3.Connection, story_id: str | None) -> list[dict[str, Any]]:
    """One row per reading session: how often each stage happened in it, and how wide it read.

    `session_id IS NOT NULL` is the definition of a session here. An event that arrived without
    one is still stored and still counted in the totals - it just cannot be placed in a session,
    and inventing a bucket for it would report readers who do not exist.
    """
    sql = (
        "SELECT session_id, "
        + _stage_columns(FUNNEL_STAGES)
        + ", COUNT(DISTINCT node_id) AS distinct_nodes"
        + " FROM events WHERE session_id IS NOT NULL"
    )
    params: list[Any] = list(FUNNEL_STAGES)
    if story_id is not None:
        sql += " AND story_id = ?"
        params.append(story_id)
    sql += " GROUP BY session_id ORDER BY session_id"
    return _rows(conn.execute(sql, params))


def _event_totals(conn: sqlite3.Connection, story_id: str | None) -> list[dict[str, Any]]:
    """Every event type's count over all events, session or not, plus how many had no session."""
    sql = (
        "SELECT event_type, COUNT(*) AS events"
        ", SUM(CASE WHEN session_id IS NULL THEN 1 ELSE 0 END) AS sessionless FROM events"
    )
    params: list[Any] = []
    if story_id is not None:
        sql += " WHERE story_id = ?"
        params.append(story_id)
    sql += " GROUP BY event_type"
    return _rows(conn.execute(sql, params))


def _top_branch_nodes(conn: sqlite3.Connection, story_id: str | None, limit: int) -> list[dict[str, Any]]:
    """Which nodes make readers want to write, which is where the creation funnel is won or lost."""
    sql = "SELECT node_id, COUNT(*) AS branch_opens FROM events WHERE event_type = ? AND node_id IS NOT NULL"
    params: list[Any] = [BRANCH_OPEN]
    if story_id is not None:
        sql += " AND story_id = ?"
        params.append(story_id)
    sql += " GROUP BY node_id ORDER BY branch_opens DESC, node_id ASC LIMIT ?"
    params.append(max(limit, 0))
    return _rows(conn.execute(sql, params))


def _count(row: Mapping[str, Any], key: str) -> int:
    return int(row.get(key) or 0)


def _ratio(numerator: int, denominator: int) -> float:
    """A rate with a defined answer for an empty funnel: 0.0, never a ZeroDivisionError."""
    return numerator / denominator if denominator else 0.0


def build_report(
    *,
    session_profiles: Iterable[Mapping[str, Any]],
    event_totals: Iterable[Mapping[str, Any]] = (),
    top_branch_nodes: Iterable[Mapping[str, Any]] = (),
    story_id: str | None = None,
    generated_at: str = "",
) -> ProductMetricsOut:
    """Turn already-aggregated rows into the funnel. Pure: no connection, no clock, no globals.

    `session_profiles` is one row per session with a count per stage (the shape
    `_session_profiles` returns); a missing stage counts as zero, so a hand-written row in a test
    needs only the stages it is about. `event_totals` is one row per event type with an `events`
    count and a `sessionless` count.
    """
    profiles = [dict(profile) for profile in session_profiles]
    totals_rows = [dict(row) for row in event_totals]
    totals = {row["event_type"]: _count(row, "events") for row in totals_rows}
    stage_sessions = {stage: sum(1 for profile in profiles if _count(profile, stage)) for stage in FUNNEL_STAGES}
    sessions = len(profiles)

    conversions = {
        name: _ratio(stage_sessions[reached], stage_sessions[from_stage])
        for name, from_stage, reached in CONVERSION_NAMES
    }
    return ProductMetricsOut(
        generated_at=generated_at,
        story_id=story_id,
        unique_sessions=sessions,
        events_without_session=sum(_count(row, "sessionless") for row in totals_rows),
        reading=[
            FunnelStageOut(event_type=stage, events=totals.get(stage, 0), sessions=stage_sessions[stage])
            for stage in READING_STAGES
        ],
        creation=[
            FunnelStageOut(event_type=stage, events=totals.get(stage, 0), sessions=stage_sessions[stage])
            for stage in CREATION_STAGES
        ],
        completion_rate=conversions["story_open_to_complete"],
        average_choices_per_session=_ratio(totals.get(CHOICE_SELECT, 0), sessions),
        average_nodes_per_session=_ratio(sum(_count(profile, "distinct_nodes") for profile in profiles), sessions),
        sessions_with_second_choice=sum(1 for profile in profiles if _count(profile, CHOICE_SELECT) >= 2),
        conversions=conversions,
        top_branch_triggering_nodes=[
            BranchTriggerOut(node_id=row["node_id"], branch_opens=_count(row, "branch_opens"))
            for row in top_branch_nodes
        ],
    )


@contextmanager
def _connection(source: Any) -> Iterator[sqlite3.Connection]:
    """Borrow a connection from a live connection, a `Database` or a `Repository`.

    A connection the caller owns is used as it is and not closed here - closing something that was
    lent to us would break the caller. The other two own their connections, so this closes what it
    opened.
    """
    if isinstance(source, sqlite3.Connection):
        yield source
        return
    database = source if isinstance(source, Database) else getattr(source, "db", None)
    if not isinstance(database, Database):
        raise TypeError("measure() needs a sqlite3.Connection, a Database or a Repository")
    with database.connect() as conn:
        yield conn


def measure(
    source: Any,
    *,
    story_id: str | None = None,
    top_nodes: int = TOP_NODES_DEFAULT,
    generated_at: str | None = None,
) -> ProductMetricsOut:
    """Read the events table and return the funnel.

    `source` is whatever the caller already has: a `sqlite3.Connection`, a `Database`, or the
    `Repository` the application keeps on `app.state` - which is what makes this callable from a
    test, from the CLI below, and from a future one-off script without any of them building the
    others first.
    """
    with _connection(source) as conn:
        return build_report(
            session_profiles=_session_profiles(conn, story_id),
            event_totals=_event_totals(conn, story_id),
            top_branch_nodes=_top_branch_nodes(conn, story_id, top_nodes),
            story_id=story_id,
            generated_at=generated_at or now_iso(),
        )


def format_markdown(report: ProductMetricsOut) -> str:
    """The human-readable form, for a milestone report rather than a parser."""
    lines = [
        "# BranchVerse product funnel",
        "",
        f"- generated_at: {report.generated_at}",
        f"- scope: {report.story_id or 'all stories'}",
        f"- unique sessions: {report.unique_sessions}",
        f"- events without a session: {report.events_without_session}",
        "",
        "## Reading",
        "",
        "| stage | events | sessions |",
        "| --- | ---: | ---: |",
    ]
    lines += [f"| {stage.event_type} | {stage.events} | {stage.sessions} |" for stage in report.reading]
    lines += [
        "",
        "## Creation",
        "",
        "| stage | events | sessions |",
        "| --- | ---: | ---: |",
    ]
    lines += [f"| {stage.event_type} | {stage.events} | {stage.sessions} |" for stage in report.creation]
    lines += ["", "## Conversion", ""]
    lines += [f"- {name}: {rate * 100:.1f}%" for name, rate in report.conversions.items()]
    lines += [
        "",
        "## Sessions",
        "",
        f"- average choices per session: {report.average_choices_per_session:.2f}",
        f"- average distinct nodes per session: {report.average_nodes_per_session:.2f}",
        f"- sessions that chose more than once: {report.sessions_with_second_choice}",
        f"- route completion rate: {report.completion_rate * 100:.1f}%",
    ]
    if report.top_branch_triggering_nodes:
        lines += ["", "## Top branch-triggering nodes", "", "| node | branch_open |", "| --- | ---: |"]
        lines += [f"| {node.node_id} | {node.branch_opens} |" for node in report.top_branch_triggering_nodes]
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    """`python -m app.product_metrics` - one command, one report, no server required."""
    parser = argparse.ArgumentParser(
        prog="python -m app.product_metrics",
        description="Print the first-round BranchVerse product funnel from the events table.",
    )
    parser.add_argument(
        "--db",
        default=os.getenv("BRANCHVERSE_DB_PATH", "data/branchverse.db"),
        help="SQLite database to read; only SELECTs are issued",
    )
    parser.add_argument("--story-id", default=None, help="restrict the funnel to one story")
    parser.add_argument("--top-nodes", type=int, default=TOP_NODES_DEFAULT, help="how many branch-triggering nodes to list")
    parser.add_argument("--json", action="store_true", help="print JSON instead of Markdown")
    args = parser.parse_args(argv)

    database = Database(args.db)
    if not database.path.exists():
        parser.error(f"no database at {database.path}")
    report = measure(database, story_id=args.story_id, top_nodes=args.top_nodes)
    print(report.model_dump_json(indent=2) if args.json else format_markdown(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
