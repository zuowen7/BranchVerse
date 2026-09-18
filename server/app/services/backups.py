"""Scheduled backups of the live database.

The migration path already backs up before it touches a schema. This covers the other way
data is lost: a bad write, a corrupt page, or a mistake made through the API while the
application is running.

Two limits, stated here because a backup nobody has thought about is worse than none:

  - the copy lands on the same volume, so it survives corruption and mistakes but not the
    loss of that volume. Off-site copies are a separate decision, recorded in
    docs/deployment.md;
  - the first backup happens one interval after startup, not at startup. A container that
    restarts in a loop should not fill its disk with identical copies, and tests that mount
    the app never write one at all.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from pathlib import Path

from ..database import Database

logger = logging.getLogger(__name__)

DEFAULT_INTERVAL_SECONDS = 6 * 60 * 60
DEFAULT_KEEP = 8
MARKER = ".scheduled-"
STAMP_FORMAT = "%Y%m%dT%H%M%S%fZ"


def scheduled_backups(database_path: Path) -> list[Path]:
    """Every scheduled backup of this database, oldest first.

    Sorted by name, which sorts by timestamp: the stamp is fixed width and UTC.
    """
    return sorted(database_path.parent.glob(f"{database_path.name}{MARKER}*.sqlite3"))


def target_for(database_path: Path, when: datetime) -> Path:
    stamp = when.astimezone(timezone.utc).strftime(STAMP_FORMAT)
    return database_path.with_name(f"{database_path.name}{MARKER}{stamp}.sqlite3")


def backup_now(database: Database, keep: int = DEFAULT_KEEP, when: datetime | None = None) -> Path:
    """Take one backup and prune the oldest, keeping `keep` in total."""
    target = target_for(database.path, when or datetime.now(timezone.utc))
    database.backup_to(target)
    existing = scheduled_backups(database.path)
    for stale in existing[: max(0, len(existing) - max(1, keep))]:
        try:
            stale.unlink()
        except OSError:
            # A backup we could not delete is not a reason to stop backing up.
            logger.warning("could not remove old backup %s", stale)
    return target


async def backup_loop(database: Database, interval_seconds: int = DEFAULT_INTERVAL_SECONDS, keep: int = DEFAULT_KEEP) -> None:
    """Back up on a fixed interval until cancelled.

    Sleeps first: see the note at the top of the module.
    """
    if interval_seconds <= 0:
        return
    while True:
        await asyncio.sleep(interval_seconds)
        try:
            # to_thread: sqlite3 blocks, and this must not stall the event loop serving reads.
            written = await asyncio.to_thread(backup_now, database, keep)
            logger.info("scheduled backup written to %s", written)
        except asyncio.CancelledError:
            raise
        except Exception:
            # A failed backup must not kill the service that is still serving readers.
            logger.exception("scheduled backup failed")
