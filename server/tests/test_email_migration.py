"""The email migration and the unique index it creates, proved on real databases.

The largest risk in this change is not the new column: it is that a database already carrying
readers, stories and live sessions comes out of the upgrade changed in a way nobody notices
until someone cannot log in. So these tests run the upgrade rather than the fresh-install path,
and they compare the two against each other.

Written before the migration exists, as the specification for it.
"""

from __future__ import annotations

import hashlib
import hmac
import sqlite3
from pathlib import Path

import pytest

from app.database import MIGRATIONS, Database, _has_core_tables

TIMESTAMP = "2026-09-07T00:00:00+00:00"
SECRET = "branchverse-test-session-secret"
EMAIL_MIGRATION = 3
# What a v0.5 file records: the baseline is skipped because its tables already exist, so version
# 1 never appears, and every later version does.
PRE_EMAIL_VERSIONS = sorted(version for version, _ in MIGRATIONS if 1 < version < EMAIL_MIGRATION)
# And what the same file holds once every migration has run. Derived for the same reason: a test
# about the email upgrade should not fail because a later, unrelated migration was registered.
UPGRADED_VERSIONS = sorted(version for version, _ in MIGRATIONS if version != 1)
# Every table that holds reader-visible or account-visible state.
CONTENT_TABLES = (
    "users", "auth_accounts", "sessions", "stories", "nodes", "reactions", "events", "publish_requests",
)
# The columns this upgrade is allowed to introduce, per table. Listed rather than tolerated: a
# migration that added an unexpected column fails. `users` gains the address and its verification
# state (migration 3), `events` the client's dedup key (migration 5), and `stories` / `nodes` the
# Creator lifecycle, derivation-provenance and governance columns (migration 6).
ADDED_COLUMNS = {
    "users": {"email", "email_verified_at"},
    "events": {"event_id"},
    "stories": {
        "status", "branch_policy", "derivation_policy", "moderation_state", "derivation_kind",
        "forked_from_story_id", "forked_from_node_id", "origin_story_id", "derivation_depth",
    },
    "nodes": {"moderation_state", "derivation_permission"},
}
# What an upgraded row must actually hold afterwards, for the columns the migration does not leave
# empty. Empty is right for an address and for a client dedup key - inventing either would be a lie
# - but the lifecycle columns are the opposite case: every Story that predates them was published,
# because there was nothing that could have held one back, and marking them draft would hide every
# existing Story from the catalog. `origin_story_id` is the row's own id, so it is given as a
# function of the row rather than as a constant.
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
    # Existing contributions keep `story_only`: the consent field did not exist when they were
    # published, and a migration is not the place to grant it retroactively.
    "nodes": {"moderation_state": "active", "derivation_permission": "story_only"},
}


def table_shape(conn, table):
    """Columns with the parts that change behaviour, plus that table's indexes.

    Deliberately not the stored `CREATE` text and deliberately not column order. `ALTER TABLE ADD
    COLUMN` appends, while a fresh install writes the column where SCHEMA lists it, and both
    produce the same schema: nothing in this application selects `*` by position. What has to
    match is what a query can observe.
    """
    columns = {
        (row["name"], (row["type"] or "").upper(), bool(row["notnull"]), row["dflt_value"], bool(row["pk"]))
        for row in conn.execute(f"PRAGMA table_info({table})")
    }
    indexes = []
    for index in conn.execute(f"PRAGMA index_list({table})"):
        if index["origin"] == "pk":
            continue  # an artefact of INTEGER PRIMARY KEY, not something we declared
        indexed = tuple(row["name"] for row in conn.execute(f"PRAGMA index_info({index['name']})"))
        # The partial-index predicate is part of the constraint and is not in PRAGMA index_info.
        sql = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'index' AND name = ?", (index["name"],)).fetchone()[0] or ""
        predicate = " ".join(sql.split()).partition(" WHERE ")[2]
        indexes.append((index["name"], bool(index["unique"]), indexed, predicate))
    return (frozenset(columns), tuple(sorted(indexes)))


def schema_shape(path):
    with sqlite3.connect(path) as conn:
        conn.row_factory = sqlite3.Row
        tables = [row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )]
        return {table: table_shape(conn, table) for table in tables}


def duplicate_email_is_refused(path) -> bool:
    with sqlite3.connect(path) as conn:
        conn.execute("INSERT INTO users(id,handle,display_name,email,created_at,updated_at) VALUES ('x','x','X','taken@example.com',?,?)", (TIMESTAMP, TIMESTAMP))
        try:
            conn.execute("INSERT INTO users(id,handle,display_name,email,created_at,updated_at) VALUES ('y','y','Y','taken@example.com',?,?)", (TIMESTAMP, TIMESTAMP))
        except sqlite3.IntegrityError:
            return True
    return False


def snapshot(path, tables=CONTENT_TABLES):
    with sqlite3.connect(path) as conn:
        conn.row_factory = sqlite3.Row
        return {table: [dict(row) for row in conn.execute(f"SELECT * FROM {table} ORDER BY rowid")] for table in tables}


def versions(path) -> list[int]:
    with sqlite3.connect(path) as conn:
        return [row[0] for row in conn.execute("SELECT version FROM schema_migrations ORDER BY version")]


def create_pre_email(path):
    """A database at the schema revision immediately before the email migration.

    Built by writing the v0.5 fixture's own DDL and then running migrations 1 and 2 exactly as
    the application runs them, rather than by hand-writing a "v2" schema: a hand-written one
    would drift, and then the migration would be tested against a database that never existed.
    """
    schema = (Path(__file__).parent / "fixtures" / "v05.sql").read_text(encoding="utf-8")
    with sqlite3.connect(path) as conn:
        conn.executescript(schema)
        for user_id in ["legacy-owner", "legacy-author"]:
            conn.execute(
                "INSERT INTO users(id,handle,display_name,bio,created_at,updated_at) VALUES (?,?,?,?,?,?)",
                (user_id, user_id, user_id, "Existing biography", TIMESTAMP, TIMESTAMP),
            )
        conn.execute("INSERT INTO auth_accounts VALUES (?,?,?)", ("legacy-owner", "a-legacy-password-hash", TIMESTAMP))
        token_hash = hmac.new(SECRET.encode(), b"legacy-session-token", hashlib.sha256).hexdigest()
        conn.execute("INSERT INTO sessions VALUES (?,?,?,?)", (token_hash, "legacy-owner", "2050-01-01T00:00:00+00:00", TIMESTAMP))
        conn.execute("INSERT INTO stories(id,owner_id,title,subtitle,description,tags_json,root_node_id,visibility,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)", ("legacy-story", "legacy-owner", "Existing story", "Subtitle", "Description", '["legacy"]', "legacy-root", "public", TIMESTAMP, TIMESTAMP))
        conn.execute("INSERT INTO nodes(id,story_id,parent_id,title,choice_label,body,author_id,kind,ending,base_likes,branched_from_node_id,branch_root_node_id,branch_depth,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", ("legacy-root", "legacy-story", None, "Opening", "Start", "Original content must survive.", "legacy-author", "canon", 0, 3, None, None, 0, TIMESTAMP))
        conn.execute("INSERT INTO reactions VALUES (?,?,?,?)", ("legacy-owner", "legacy-root", "like", TIMESTAMP))
        conn.execute("INSERT INTO events(user_id,story_id,node_id,event_type,session_id,created_at) VALUES (?,?,?,?,?,?)", ("legacy-owner", "legacy-story", "legacy-root", "play", "old-reading-session", TIMESTAMP))

    # Stop one short of the email migration: everything before it, nothing after. The migration
    # bodies are the application's own, applied exactly the way Database.initialize applies them
    # to a v0.5 file: the baseline is *skipped*, because the tables already carry the v1 schema,
    # and a skipped baseline is not recorded - so version 1 never appears in the history.
    known = [version for version, _ in MIGRATIONS]
    assert EMAIL_MIGRATION in known, "the email migration must exist for this fixture to mean anything"
    stop_at = max(version for version in known if version < EMAIL_MIGRATION)
    with sqlite3.connect(path) as conn:
        conn.row_factory = sqlite3.Row  # migrations read rows by name, as Database.connect sets up
        conn.execute("CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)")
        assert _has_core_tables(conn), "the v0.5 fixture must supply the v1 tables"
        for version, migrate in MIGRATIONS:
            if version > stop_at:
                break
            if version != 1:
                migrate(conn)
                conn.execute("INSERT INTO schema_migrations(version, applied_at) VALUES (?, ?)", (version, TIMESTAMP))
    assert versions(path) == sorted(version for version in known if 1 < version <= stop_at)
    return Database(path)


def test_an_existing_database_keeps_every_row_and_gains_an_empty_email(tmp_path):
    """The upgrade is additive: nothing is dropped, rewritten or invented."""
    path = tmp_path / "existing.db"
    database = create_pre_email(path)
    before = snapshot(path)
    assert versions(path) == PRE_EMAIL_VERSIONS

    database.initialize()
    after = snapshot(path)

    assert versions(path) == UPGRADED_VERSIONS
    for table in CONTENT_TABLES:
        added = ADDED_COLUMNS.get(table, set())
        expected_novel = dict.fromkeys(added) | BACKFILLED.get(table, {})
        for previous, migrated in zip(before[table], after[table], strict=True):
            # Every column that existed before is unchanged, and a column the upgrade introduced is
            # asserted by value rather than skipped.
            assert {key: migrated[key] for key in previous} == previous, table
            novel = set(migrated) - set(previous)
            assert novel <= added, table
            for column in novel:
                want = expected_novel[column]
                assert migrated[column] == (want(migrated) if callable(want) else want), (table, column)


def test_a_fresh_database_and_an_upgraded_one_end_up_identical(tmp_path):
    """Two paths produce the schema, and a divergence between them is silent.

    A fresh install reads SCHEMA; an existing one runs migrations. If the migration forgets an
    index, or spells a column differently, every test that uses a fresh database still passes and
    only real deployments break.
    """
    fresh = tmp_path / "fresh.db"
    Database(fresh).initialize()

    upgraded = tmp_path / "upgraded.db"
    create_pre_email(upgraded).initialize()

    assert schema_shape(upgraded) == schema_shape(fresh)
    # Text equality alone could pass over two equally broken databases, so the upgrade is also
    # asked to do the one thing the index is for.
    assert duplicate_email_is_refused(fresh) is True
    assert duplicate_email_is_refused(upgraded) is True


def test_two_accounts_cannot_claim_one_address_but_many_may_have_none(tmp_path):
    """The index is partial on purpose: a plain UNIQUE would refuse the second NULL."""
    path = tmp_path / "unique.db"
    database = Database(path)
    database.initialize()

    with database.connect() as conn:
        for handle in ["reader-a", "reader-b"]:
            conn.execute(
                "INSERT INTO users(id,handle,display_name,created_at,updated_at) VALUES (?,?,?,?,?)",
                (handle, handle, handle, TIMESTAMP, TIMESTAMP),
            )
        conn.commit()
        # Two legacy accounts without an address coexist, which a naive UNIQUE(email) breaks.
        assert conn.execute("SELECT COUNT(*) FROM users WHERE email IS NULL").fetchone()[0] == 2

        conn.execute("UPDATE users SET email = 'shared@example.com' WHERE handle = 'reader-a'")
        conn.commit()
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("UPDATE users SET email = 'shared@example.com' WHERE handle = 'reader-b'")


def test_a_legacy_database_can_still_be_claimed_by_a_real_address(tmp_path):
    """The upgrade must leave room for the person who already had an account to add one."""
    path = tmp_path / "claim.db"
    database = create_pre_email(path)
    database.initialize()

    with database.connect() as conn:
        conn.execute("UPDATE users SET email = 'legacy@example.com' WHERE id = 'legacy-owner'")
        conn.commit()
        assert conn.execute("SELECT email FROM users WHERE id = 'legacy-owner'").fetchone()[0] == "legacy@example.com"


@pytest.mark.parametrize("fault", ["table-name-taken", "index-name-taken"])
def test_a_failing_email_migration_rolls_back_entirely(tmp_path, fault):
    """A half-applied upgrade is the one outcome with no recovery story.

    Both faults are the shape a hand-patched database has: a name the migration needs is
    already occupied by something else. The upgrade has to stop, and stop without leaving a
    partly-changed schema, a version marker, or a lost row behind.
    """
    path = tmp_path / "fault.db"
    create_pre_email(path)
    with sqlite3.connect(path) as conn:
        if fault == "table-name-taken":
            conn.execute("CREATE TABLE email_tokens (something_else TEXT)")
        else:
            conn.execute("CREATE INDEX email_tokens_pending_unique ON users(handle)")
    before_schema, before_data = schema_shape(path), snapshot(path)

    # sqlite3.Error for an obstruction SQLite itself refuses; ValueError for one it would have
    # accepted silently, which the migration has to reject on its own.
    with pytest.raises((sqlite3.Error, ValueError)):
        Database(path).initialize()

    assert versions(path) == [2]
    assert schema_shape(path) == before_schema
    assert snapshot(path) == before_data
    backups = list(tmp_path.glob("fault.db.backup-*.sqlite3"))
    assert len(backups) == 1
    assert snapshot(backups[0]) == before_data


def test_the_email_migration_can_be_retried_after_a_failure(tmp_path):
    """Rollback is only worth anything if the next start succeeds."""
    path = tmp_path / "retry.db"
    create_pre_email(path)
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE email_tokens (something_else TEXT)")

    with pytest.raises((sqlite3.Error, ValueError)):
        Database(path).initialize()

    # The obstruction is removed; the same database must upgrade cleanly on the next start.
    with sqlite3.connect(path) as conn:
        conn.execute("DROP TABLE email_tokens")

    Database(path).initialize()
    assert versions(path) == UPGRADED_VERSIONS
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM users WHERE email IS NULL").fetchone()[0] == 2
        assert conn.execute("SELECT handle FROM users ORDER BY handle").fetchall() == [("legacy-author",), ("legacy-owner",)]
