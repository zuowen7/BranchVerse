from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from .route_rules import normalize_graph

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    handle TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    bio TEXT NOT NULL DEFAULT '',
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
"""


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
            if applied and applied != set(range(1, max(applied) + 1)):
                raise RuntimeError("database migration history is incomplete")
            pending = [(version, migrate) for version, migrate in MIGRATIONS if version not in applied]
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


MIGRATIONS = ((1, _baseline), (2, _independent_routes))


def decode_story(row: sqlite3.Row) -> dict:
    item = dict(row)
    item["tags"] = json.loads(item.pop("tags_json") or "[]")
    return item
