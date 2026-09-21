from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .route_rules import normalize_graph

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    handle TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    bio TEXT NOT NULL DEFAULT '',
    email TEXT,
    email_verified_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS auth_accounts (
    user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);

-- Verification links, and later password resets.
CREATE TABLE IF NOT EXISTS email_tokens (
    token_hash TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    purpose TEXT NOT NULL,
    email TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used_at TEXT,
    created_at TEXT NOT NULL
);

-- Creator status is a grant rather than a column on `users`: it can be revoked, traced to whoever
-- issued it, and re-issued without rewriting the account. The partial index below is what makes
-- "at most one active grant" true, and revoked rows stay as history. Migration 6 adds this to
-- databases that predate it.
CREATE TABLE IF NOT EXISTS creator_grants (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    granted_at TEXT NOT NULL,
    granted_by TEXT REFERENCES users(id) ON DELETE SET NULL,
    revoked_at TEXT,
    note TEXT NOT NULL DEFAULT ''
);

-- Three answers that must not substitute for each other: `status` is the author's lifecycle,
-- `visibility` is the audience, `moderation_state` is the platform's gate. `derivation_kind` and
-- the forked/origin columns are Story-level provenance: Original -> Variant -> Variant. Migration 6
-- adds all of them to databases that predate them and backfills existing Stories as published.
CREATE TABLE IF NOT EXISTS stories (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES users(id),
    title TEXT NOT NULL,
    subtitle TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    tags_json TEXT NOT NULL DEFAULT '[]',
    root_node_id TEXT,
    visibility TEXT NOT NULL DEFAULT 'public' CHECK (visibility IN ('public', 'unlisted', 'private')),
    status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'published', 'archived')),
    branch_policy TEXT NOT NULL DEFAULT 'open' CHECK (branch_policy IN ('open', 'closed')),
    derivation_policy TEXT NOT NULL DEFAULT 'open' CHECK (derivation_policy IN ('open', 'closed')),
    moderation_state TEXT NOT NULL DEFAULT 'active' CHECK (moderation_state IN ('active', 'hidden', 'redacted')),
    derivation_kind TEXT NOT NULL DEFAULT 'original' CHECK (derivation_kind IN ('original', 'variant')),
    -- Nullable in storage even though every normal Story has an origin: a NOT NULL would mean
    -- rebuilding `stories`, which `nodes` references. The service and the migration integrity test
    -- are what hold the invariant.
    forked_from_story_id TEXT REFERENCES stories(id) ON DELETE RESTRICT,
    forked_from_node_id TEXT REFERENCES nodes(id) ON DELETE RESTRICT,
    origin_story_id TEXT REFERENCES stories(id) ON DELETE RESTRICT,
    derivation_depth INTEGER NOT NULL DEFAULT 0 CHECK (derivation_depth >= 0),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS nodes (
    id TEXT PRIMARY KEY,
    story_id TEXT NOT NULL REFERENCES stories(id) ON DELETE CASCADE,
    parent_id TEXT REFERENCES nodes(id) ON DELETE RESTRICT,
    title TEXT NOT NULL,
    choice_label TEXT NOT NULL,
    body TEXT NOT NULL,
    author_id TEXT NOT NULL REFERENCES users(id),
    kind TEXT NOT NULL CHECK (kind IN ('canon', 'community', 'personal')),
    ending INTEGER NOT NULL DEFAULT 0 CHECK (ending IN (0, 1)),
    base_likes INTEGER NOT NULL DEFAULT 0,
    branched_from_node_id TEXT REFERENCES nodes(id) ON DELETE RESTRICT,
    branch_root_node_id TEXT REFERENCES nodes(id) ON DELETE RESTRICT,
    branch_depth INTEGER NOT NULL DEFAULT 0 CHECK (branch_depth >= 0),
    -- Whether the platform lets this node be shown at all, and whether its author opened it up as
    -- the source of an independent Variant Story. Two different questions: the first is platform
    -- governance, the second is the contributor's own consent. Canon nodes stay 'story_only'
    -- because the Story owner's derivation_policy is what governs them. Migration 6 adds both.
    moderation_state TEXT NOT NULL DEFAULT 'active' CHECK (moderation_state IN ('active', 'hidden', 'redacted')),
    derivation_permission TEXT NOT NULL DEFAULT 'story_only' CHECK (derivation_permission IN ('story_only', 'in_platform')),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS reactions (
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    node_id TEXT NOT NULL REFERENCES nodes(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('like')),
    created_at TEXT NOT NULL,
    PRIMARY KEY (user_id, node_id, kind)
);

-- event_type carries no CHECK on purpose. app/event_types.py owns the vocabulary and
-- InteractionsRepository.insert_event - the only INSERT into this table - enforces it. A CHECK
-- here would be a second copy that SQLite cannot extend without rebuilding the table, and it sat
-- inside the publish transaction, so a stale one stopped publications rather than analytics.
-- Migration 4 removes it from databases that already have it.
--
-- event_id is the client's own dedup key, and it is optional: an older client, or one that does
-- not generate keys, sends nothing and stores NULL. Uniqueness is a partial index for exactly
-- that reason - a plain UNIQUE would refuse the second NULL, which would make every event
-- without a key collide with every other. Migration 5 adds both to databases that predate them.
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT REFERENCES users(id) ON DELETE SET NULL,
    story_id TEXT NOT NULL REFERENCES stories(id) ON DELETE CASCADE,
    node_id TEXT REFERENCES nodes(id) ON DELETE SET NULL,
    event_type TEXT NOT NULL,
    session_id TEXT,
    event_id TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_nodes_story_parent ON nodes(story_id, parent_id);
CREATE INDEX IF NOT EXISTS idx_nodes_story_created ON nodes(story_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_nodes_branch_root ON nodes(branch_root_node_id);
CREATE INDEX IF NOT EXISTS idx_reactions_node ON reactions(node_id);
CREATE INDEX IF NOT EXISTS idx_events_node_type ON events(node_id, event_type);
CREATE INDEX IF NOT EXISTS idx_events_story_type ON events(story_id, event_type);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_email_tokens_user ON email_tokens(user_id, purpose);

-- Partial on purpose: accounts that predate email registration have no address, and a plain
-- UNIQUE would refuse the second one.
CREATE UNIQUE INDEX IF NOT EXISTS users_email_unique ON users(email) WHERE email IS NOT NULL;

-- One outstanding link per address. Consumed rows keep their history, so the same index does
-- not grow without bound.
CREATE UNIQUE INDEX IF NOT EXISTS email_tokens_pending_unique
    ON email_tokens(email, purpose) WHERE used_at IS NULL;

-- The idempotency of a client-reported event, enforced where it cannot be lost. Partial for the
-- same reason as the two above: most rows have no client key, and only rows that have one can
-- collide. See `_event_id_dedup` for why this is an index rather than a check in Python.
CREATE UNIQUE INDEX IF NOT EXISTS events_event_id_unique ON events(event_id) WHERE event_id IS NOT NULL;

-- One active creator grant per account. Partial so a revoked grant does not block re-granting the
-- same person: the history stays, and only the open row is unique. A second active row is refused
-- by the database rather than by the CLI that wrote it.
CREATE UNIQUE INDEX IF NOT EXISTS one_active_creator_grant_per_user
    ON creator_grants(user_id) WHERE revoked_at IS NULL;
"""


def _create_index(
    conn: sqlite3.Connection,
    name: str,
    table: str,
    columns: str,
    *,
    unique: bool,
    where: str | None = None,
) -> None:
    """Create an index, refusing to be silently satisfied by an unrelated one.

    `CREATE INDEX IF NOT EXISTS` matches on the name alone, so a database where that name is
    already taken by an index on other columns gets no error and no index: the migration is
    recorded as applied while the constraint it exists to provide is absent. That failure is
    invisible until duplicate rows appear, which is months later.
    """
    exists = conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'index' AND name = ?", (name,)).fetchone()
    if exists:
        on_table = conn.execute("SELECT tbl_name FROM sqlite_master WHERE type = 'index' AND name = ?", (name,)).fetchone()[0]
        is_unique = any(row["name"] == name and row["unique"] for row in conn.execute(f"PRAGMA index_list({table})"))
        if on_table != table or is_unique != unique:
            raise ValueError(f"index {name} already exists on {on_table} with a different definition")
        return
    statement = f"CREATE{' UNIQUE' if unique else ''} INDEX IF NOT EXISTS {name} ON {table}({columns})"
    if where:
        statement += f" WHERE {where}"
    conn.execute(statement)


# The tables the v1 baseline exists to create. A database carrying them is not empty and does
# not need (and must not receive) the baseline.
CORE_TABLES = ("users", "auth_accounts", "sessions", "stories", "nodes", "reactions", "events")


def _has_core_tables(conn: sqlite3.Connection) -> bool:
    present = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    return set(CORE_TABLES) <= present


class Database:
    def __init__(self, path: Path | str):
        self.path = Path(path)

    def initialize(self) -> None:
        """Back up existing data and apply all pending migrations atomically."""
        existed = self.path.exists() and self.path.stat().st_size > 0
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            # Serialize startup before deciding which migrations remain pending.
            conn.execute("BEGIN IMMEDIATE")
            has_versions = conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'schema_migrations'").fetchone()
            applied = {row[0] for row in conn.execute("SELECT version FROM schema_migrations")} if has_versions else set()
            known = {version for version, _ in MIGRATIONS}
            if applied - known:
                raise RuntimeError("database was created by a newer application version")
            pending = [(version, migrate) for version, migrate in MIGRATIONS if version not in applied]
            # The baseline creates the v1 schema, so it is for an empty database. A database that
            # already has the tables arrives from v0.5 carrying its own schema, and running the
            # current SCHEMA over it would not be a no-op: SCHEMA moves forward with each release,
            # so it would build today's indexes on yesterday's columns and refuse to start.
            # Migrations, not the baseline, are what upgrade existing data.
            baseline_ran = bool(pending) and not _has_core_tables(conn)
            if pending and not baseline_ran:
                pending = [(version, migrate) for version, migrate in pending if version != 1]
            # Every pending version is recorded at the end of this run, so the history it will
            # leave behind is known now. A whole history is 1, 2, 3 ... and a pre-baseline upgrade
            # legitimately starts at 2, because its tables arrived with the v0.5 file and the
            # baseline never ran. A start anywhere else, or a hole in the middle, means a migration
            # this database needs was never applied and never will be: nothing goes back for it.
            scheduled = applied | {version for version, _ in pending}
            contiguous = scheduled == set(range(min(scheduled), max(scheduled) + 1))
            if not (contiguous and min(scheduled) in (1, 2)):
                raise RuntimeError("database migration history is incomplete")
            if pending:
                if existed:
                    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
                    backup_path = self.path.with_name(f"{self.path.name}.backup-{stamp}.sqlite3")
                    # Backup from another reader: backing up the connection holding
                    # an active write transaction would wait for itself indefinitely.
                    source = sqlite3.connect(self.path, timeout=10)
                    backup = sqlite3.connect(backup_path, timeout=10)
                    try:
                        source.backup(backup)
                    finally:
                        backup.close()
                        source.close()
                conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)")
                for version, migrate in pending:
                    migrate(conn)
                    conn.execute("INSERT INTO schema_migrations(version, applied_at) VALUES (?, ?)", (version, datetime.now(timezone.utc).isoformat()))
                if conn.execute("PRAGMA foreign_key_check").fetchone():
                    raise ValueError("database contains invalid foreign key references")
            conn.commit()
            conn.execute("PRAGMA journal_mode = WAL")
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def backup_to(self, target: Path) -> None:
        """Write a consistent copy of the database to `target`.

        SQLite's online backup API is used rather than a file copy: the application may be
        writing while this runs, and copying the file underneath an open write would produce
        a torn database. The source is a separate connection on purpose - backing up the
        connection that holds an active write transaction would wait for itself.
        """
        target.parent.mkdir(parents=True, exist_ok=True)
        source = sqlite3.connect(self.path, timeout=10)
        backup = sqlite3.connect(target, timeout=10)
        try:
            source.backup(backup)
        finally:
            backup.close()
            source.close()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise


def _baseline(conn: sqlite3.Connection) -> None:
    # executescript commits implicitly; execute each statement inside our transaction.
    for statement in SCHEMA.split(";"):
        if statement.strip():
            conn.execute(statement)


def _independent_routes(conn: sqlite3.Connection) -> None:
    nodes = [dict(row) for row in conn.execute("SELECT * FROM nodes")]
    stories = [dict(row) for row in conn.execute("SELECT * FROM stories")]
    for node in normalize_graph(nodes, stories):
        conn.execute(
            "UPDATE nodes SET branched_from_node_id = ?, branch_root_node_id = ?, branch_depth = ? WHERE id = ?",
            (node["branched_from_node_id"], node["branch_root_node_id"], node["branch_depth"], node["id"]),
        )
    conn.execute("""
        CREATE TABLE publish_requests (
            actor_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            key TEXT NOT NULL,
            payload_hash TEXT NOT NULL,
            node_id TEXT NOT NULL REFERENCES nodes(id) ON DELETE CASCADE,
            PRIMARY KEY (actor_id, key)
        )
    """)


def _email_verification(conn: sqlite3.Connection) -> None:
    """Add an address and its verification state without touching a single existing row.

    Every statement here is also in SCHEMA, which is what a fresh install runs. The two paths are
    held together by `test_a_fresh_database_and_an_upgraded_one_end_up_identical`: a migration
    that drifts from SCHEMA passes every fresh-database test and breaks only real deployments.

    SQLite has no `ALTER TABLE ... ADD COLUMN IF NOT EXISTS`, so the columns are checked first.
    Without that guard this would fail on any database whose baseline already created them.
    """
    existing = {row["name"] for row in conn.execute("PRAGMA table_info(users)")}
    if "email" not in existing:
        conn.execute("ALTER TABLE users ADD COLUMN email TEXT")
    if "email_verified_at" not in existing:
        conn.execute("ALTER TABLE users ADD COLUMN email_verified_at TEXT")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS email_tokens (
            token_hash TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            purpose TEXT NOT NULL,
            email TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            used_at TEXT,
            created_at TEXT NOT NULL
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_email_tokens_user ON email_tokens(user_id, purpose)")
    _create_index(conn, "users_email_unique", "users", "email", unique=True, where="email IS NOT NULL")
    _create_index(
        conn, "email_tokens_pending_unique", "email_tokens", "email, purpose",
        unique=True, where="used_at IS NULL",
    )


def _event_type_check_removed(conn: sqlite3.Connection) -> None:
    """Rebuild `events` once to drop `CHECK (event_type IN (...))`.

    The CHECK was a second copy of a list that `app/event_types.py` now owns, and SQLite cannot
    alter one - only rebuild the table around it. v0.11 Phase 5 and v0.12 together add roughly
    twenty event types, so keeping it meant a twelve-step rebuild per milestone, and a milestone
    that forgot its rebuild failed in production rather than in review.

    What failed was not analytics. `create_node` writes its `branch_publish` event inside the
    publish transaction, and `test_publish_event_failure_rolls_back_node_and_retry_key` proves a
    refused events insert takes the node with it: a stale CHECK turned "someone added an event
    type" into "nobody can publish". The vocabulary is enforced in
    `InteractionsRepository.insert_event` instead - the only INSERT into this table - which
    raises on an unknown type in the run that made the typo.

    Three details of the rebuild are deliberate:

    * `sqlite_sequence` is restored afterwards. AUTOINCREMENT exists to promise an id is never
      reused, and a plain rebuild quietly downgrades that promise to max(surviving id), which is
      lower once rows have been deleted.
    * `PRAGMA foreign_keys` is left ON. The twelve-step procedure says to turn it off, but no
      table holds a foreign key on `events` - it is only ever a child - so there is nothing to
      cascade, and turning it off is not available here anyway: `initialize` enables the pragma
      before `BEGIN IMMEDIATE`, and it is a no-op inside a transaction.
    * A database whose `events` already carries no CHECK is left alone, so a fresh install - whose
      baseline reads SCHEMA, which no longer has one - does not rebuild a table it just made.
    """
    row = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'events'").fetchone()
    if row is None or "check" not in (row[0] or "").lower():
        return
    high_water = conn.execute("SELECT seq FROM sqlite_sequence WHERE name = 'events'").fetchone()
    conn.execute("""
        CREATE TABLE events_rebuilt (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT REFERENCES users(id) ON DELETE SET NULL,
            story_id TEXT NOT NULL REFERENCES stories(id) ON DELETE CASCADE,
            node_id TEXT REFERENCES nodes(id) ON DELETE SET NULL,
            event_type TEXT NOT NULL,
            session_id TEXT,
            created_at TEXT NOT NULL
        )
    """)
    conn.execute("""
        INSERT INTO events_rebuilt(id, user_id, story_id, node_id, event_type, session_id, created_at)
        SELECT id, user_id, story_id, node_id, event_type, session_id, created_at FROM events
    """)
    conn.execute("DROP TABLE events")
    conn.execute("ALTER TABLE events_rebuilt RENAME TO events")
    if high_water is not None:
        # MAX rather than an assignment: the rebuild has already set seq to max(surviving id),
        # which is the higher of the two for a table nothing was ever deleted from.
        conn.execute("UPDATE sqlite_sequence SET seq = MAX(seq, ?) WHERE name = 'events'", (high_water[0],))
    # Indexes belong to the table they are on, so both go with it and both come back.
    conn.execute("CREATE INDEX idx_events_node_type ON events(node_id, event_type)")
    conn.execute("CREATE INDEX idx_events_story_type ON events(story_id, event_type)")


def _event_id_dedup(conn: sqlite3.Connection) -> None:
    """Add the client's dedup key, and an index that makes a replay store nothing second.

    Telemetry is retried. A page posts an event, the response is lost, the page posts it again -
    and without an identity for the event itself the second copy is indistinguishable from a
    reader who really did open the story twice. v0.12 §18 therefore lets the client generate an
    `event_id`, and this is the column and the constraint that make it mean something.

    The check is an index and not a set in Python on purpose. A process-local `seen` set is
    neither authoritative nor durable: it forgets on restart, it disagrees between workers, and
    it would have to be consulted before the INSERT, which is a check-then-act race rather than a
    constraint. `InteractionsRepository.insert_event` writes with `INSERT OR IGNORE` against this
    index, so the database decides - in the same transaction as everything else, under the same
    lock, on every worker.

    `ALTER TABLE ADD COLUMN` rather than a rebuild: the column is nullable with no default, which
    is the one shape SQLite can add in place, and migration 4 already proved a rebuild of this
    table is only worth paying for when a constraint forces it. The `PRAGMA table_info` guard is
    what `_email_verification` uses, for the same reason - a database whose baseline already
    created the column must not fail here.

    The index is partial. Every row that predates this migration, and every row from a client
    that sends no key, has `event_id IS NULL`; a plain UNIQUE would let the first one in and
    refuse the second, turning "no key" into a constraint violation.
    """
    existing = {row["name"] for row in conn.execute("PRAGMA table_info(events)")}
    if "event_id" not in existing:
        conn.execute("ALTER TABLE events ADD COLUMN event_id TEXT")
    _create_index(conn, "events_event_id_unique", "events", "event_id", unique=True, where="event_id IS NOT NULL")


# What the Creator / Story-lifecycle migration adds to each table. The value is the column
# definition as it also appears in SCHEMA, so a fresh install and an upgrade cannot end up with two
# spellings of the same column; `test_a_fresh_database_and_an_upgraded_one_end_up_identical` is what
# holds the two paths together.
_STORIES_CREATOR_COLUMNS = {
    "status": "TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'published', 'archived'))",
    "branch_policy": "TEXT NOT NULL DEFAULT 'open' CHECK (branch_policy IN ('open', 'closed'))",
    "derivation_policy": "TEXT NOT NULL DEFAULT 'open' CHECK (derivation_policy IN ('open', 'closed'))",
    "moderation_state": "TEXT NOT NULL DEFAULT 'active' CHECK (moderation_state IN ('active', 'hidden', 'redacted'))",
    "derivation_kind": "TEXT NOT NULL DEFAULT 'original' CHECK (derivation_kind IN ('original', 'variant'))",
    # References are added with a NULL default on purpose: SQLite refuses `ADD COLUMN ... REFERENCES`
    # with a non-NULL default, and the report in docs/architecture-audit-2026-09-18.md section 2.4 is
    # why `origin_story_id` is not made NOT NULL by rebuilding the table `nodes` points at.
    "forked_from_story_id": "TEXT REFERENCES stories(id) ON DELETE RESTRICT",
    "forked_from_node_id": "TEXT REFERENCES nodes(id) ON DELETE RESTRICT",
    "origin_story_id": "TEXT REFERENCES stories(id) ON DELETE RESTRICT",
    "derivation_depth": "INTEGER NOT NULL DEFAULT 0 CHECK (derivation_depth >= 0)",
}

_NODE_GOVERNANCE_COLUMNS = {
    "moderation_state": "TEXT NOT NULL DEFAULT 'active' CHECK (moderation_state IN ('active', 'hidden', 'redacted'))",
    "derivation_permission": "TEXT NOT NULL DEFAULT 'story_only' CHECK (derivation_permission IN ('story_only', 'in_platform'))",
}


def _add_missing_columns(conn: sqlite3.Connection, table: str, columns: dict[str, str]) -> set[str]:
    """Add the columns of `columns` this database does not have yet, and report which were added.

    SQLite has no `ALTER TABLE ... ADD COLUMN IF NOT EXISTS`, so a database whose baseline already
    created a column - every fresh install - has to be checked first, the way `_email_verification`
    does it. The returned set is what the caller backfills: a column that was already there belongs
    to rows somebody already decided about.
    """
    existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
    added = set()
    for name, definition in columns.items():
        if name in existing:
            continue
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")
        added.add(name)
    return added


def _creator_and_story_lifecycle(conn: sqlite3.Connection) -> None:
    """Introduce creator grants, Story lifecycle and Story-level derivation provenance.

    Three things happen here, and each is separately the reason a database that already holds
    readers has to be told about them:

    * `creator_grants` - an account becomes a Creator by holding a grant, not by carrying a role
      column, so the status can be revoked and traced. `one_active_creator_grant_per_user` is what
      makes "at most one open grant" a fact rather than a convention.
    * The Story lifecycle columns (`status`, `branch_policy`, `derivation_policy`,
      `moderation_state`) plus the derivation columns (`derivation_kind`, the two forked columns,
      `origin_story_id`, `derivation_depth`).
    * Node `moderation_state` and `derivation_permission`, so hiding content and opening a
      community contribution to independent derivation are both expressible without a second table.

    The backfill is deliberately per column and only for columns this run added. Every Story that
    existed before the lifecycle did was published by definition - there was nothing that could hold
    one back, and marking them draft would hide every existing Story from the catalog - so they
    become `published`, `active`, `original`, with `origin_story_id` pointing at themselves and
    depth 0. A database whose baseline already created the columns is left alone: on that path the
    rows are created afterwards by the service, which sets these fields itself.

    Existing nodes keep `derivation_permission = 'story_only'`, which is the ADD COLUMN default.
    That is the point of the default: contributions written before the consent existed are not
    retroactively licensed for derivation.

    Every statement is also in SCHEMA, which is what a fresh install runs, and the parity test in
    `test_email_migration.py` compares the two paths column by column.
    """
    conn.execute("""
        CREATE TABLE IF NOT EXISTS creator_grants (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            granted_by TEXT REFERENCES users(id) ON DELETE SET NULL,
            granted_at TEXT NOT NULL,
            revoked_at TEXT,
            note TEXT NOT NULL DEFAULT ''
        )
    """)
    _create_index(
        conn, "one_active_creator_grant_per_user", "creator_grants", "user_id",
        unique=True, where="revoked_at IS NULL",
    )
    story_added = _add_missing_columns(conn, "stories", _STORIES_CREATOR_COLUMNS)
    _add_missing_columns(conn, "nodes", _NODE_GOVERNANCE_COLUMNS)
    if "status" in story_added:
        conn.execute("UPDATE stories SET status = 'published'")
    if "moderation_state" in story_added:
        conn.execute("UPDATE stories SET moderation_state = 'active'")
    if "derivation_kind" in story_added:
        conn.execute("UPDATE stories SET derivation_kind = 'original'")
    if "derivation_depth" in story_added:
        conn.execute("UPDATE stories SET derivation_depth = 0")
    if "origin_story_id" in story_added:
        # Self-referential on purpose: an Original Story is its own origin, which is what makes
        # "walk forked_from until it stops" terminate at the Story the line began in.
        conn.execute("UPDATE stories SET origin_story_id = id")


MIGRATIONS = (
    (1, _baseline),
    (2, _independent_routes),
    (3, _email_verification),
    (4, _event_type_check_removed),
    (5, _event_id_dedup),
    (6, _creator_and_story_lifecycle),
)


def decode_story(row: sqlite3.Row) -> dict:
    item = dict(row)
    item["tags"] = json.loads(item.pop("tags_json") or "[]")
    return item
