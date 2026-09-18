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

CREATE TABLE IF NOT EXISTS stories (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES users(id),
    title TEXT NOT NULL,
    subtitle TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    tags_json TEXT NOT NULL DEFAULT '[]',
    root_node_id TEXT,
    visibility TEXT NOT NULL DEFAULT 'public' CHECK (visibility IN ('public', 'unlisted', 'private')),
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
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS reactions (
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    node_id TEXT NOT NULL REFERENCES nodes(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('like')),
    created_at TEXT NOT NULL,
    PRIMARY KEY (user_id, node_id, kind)
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT REFERENCES users(id) ON DELETE SET NULL,
    story_id TEXT NOT NULL REFERENCES stories(id) ON DELETE CASCADE,
    node_id TEXT REFERENCES nodes(id) ON DELETE SET NULL,
    event_type TEXT NOT NULL CHECK (event_type IN ('play', 'complete', 'branch_open', 'branch_publish')),
    session_id TEXT,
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


MIGRATIONS = ((1, _baseline), (2, _independent_routes), (3, _email_verification))


def decode_story(row: sqlite3.Row) -> dict:
    item = dict(row)
    item["tags"] = json.loads(item.pop("tags_json") or "[]")
    return item
