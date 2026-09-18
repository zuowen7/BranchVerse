from __future__ import annotations

import asyncio
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from app.database import Database
from app.main import create_app
from app.services.backups import backup_loop, backup_now, scheduled_backups, target_for
from app.version import __version__


def live_database(tmp_path: Path) -> Database:
    database = Database(tmp_path / "branchverse.db")
    database.initialize()
    with database.transaction() as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS restore_probe (id INTEGER PRIMARY KEY, note TEXT)")
        conn.execute("INSERT INTO restore_probe (note) VALUES ('before the backup')")
    return database


def read_notes(path: Path) -> list[str]:
    connection = sqlite3.connect(path)
    try:
        return [row[0] for row in connection.execute("SELECT note FROM restore_probe ORDER BY id")]
    finally:
        connection.close()


def test_a_backup_restores_the_state_it_was_taken_from(tmp_path: Path) -> None:
    """A backup's only claim is that it can be restored, so restore one and look."""
    database = live_database(tmp_path)
    written = backup_now(database)

    with database.transaction() as conn:
        conn.execute("INSERT INTO restore_probe (note) VALUES ('after the backup')")

    # Put the copy back where the application would read it, the way an operator would.
    restored = tmp_path / "restored.db"
    restored.write_bytes(written.read_bytes())

    assert read_notes(restored) == ["before the backup"]
    assert read_notes(database.path) == ["before the backup", "after the backup"]


def test_a_backup_can_be_taken_while_a_writer_holds_a_transaction(tmp_path: Path) -> None:
    """The online backup API exists so a live write cannot produce a torn copy.

    A transaction that has not committed is correctly *absent*: the copy captures committed
    state, not a writer's private view. What matters is that taking it does not deadlock and
    that the commit afterwards lands intact.
    """
    database = live_database(tmp_path)
    with database.transaction() as conn:
        conn.execute("INSERT INTO restore_probe (note) VALUES ('uncommitted')")
        written = backup_now(database)
    assert read_notes(written) == ["before the backup"]
    assert read_notes(database.path) == ["before the backup", "uncommitted"]


def test_retention_keeps_the_newest_and_deletes_the_rest(tmp_path: Path) -> None:
    database = live_database(tmp_path)
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    for hour in range(5):
        backup_now(database, keep=3, when=start + timedelta(hours=hour))

    remaining = scheduled_backups(database.path)
    assert len(remaining) == 3
    assert [path.name for path in remaining] == [
        target_for(database.path, start + timedelta(hours=offset)).name for offset in (2, 3, 4)
    ]


def test_keep_of_one_still_leaves_a_backup(tmp_path: Path) -> None:
    """Retention must never prune the copy it just wrote."""
    database = live_database(tmp_path)
    backup_now(database, keep=1)
    backup_now(database, keep=1)
    assert len(scheduled_backups(database.path)) == 1


def test_mounting_the_app_writes_no_backup(tmp_path: Path) -> None:
    """A container that restarts in a loop must not fill its disk with identical copies."""
    path = tmp_path / "mounted.db"
    with TestClient(create_app(database_path=path, seed=False)):
        pass
    assert scheduled_backups(path) == []


def test_a_zero_interval_disables_the_loop(tmp_path: Path) -> None:
    """Returns instead of sleeping forever, so the loop can be switched off."""
    asyncio.run(backup_loop(live_database(tmp_path), interval_seconds=0))


def test_health_reports_the_version_the_release_is_tagged_with(tmp_path: Path) -> None:
    """One constant, so a deployment cannot report a version nobody can match to a commit."""
    with TestClient(create_app(database_path=tmp_path / "health.db", seed=False)) as client:
        payload = client.get("/health").json()
    assert payload["version"] == __version__
    assert payload["version"] != "0.6.0"
