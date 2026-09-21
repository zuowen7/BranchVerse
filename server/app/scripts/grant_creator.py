"""Grant Creator status to an account.

    cd server
    python -m app.scripts.grant_creator --handle 槐序 --note invite

The grant table, the uniqueness of an open grant and why `granted_by` may be empty are in
`app/services/creator.py`. What this module owns is the operator's side: resolve a handle, do the
one thing asked, say what happened, and exit non-zero when nothing did.

Idempotent by construction. A person who already holds an open grant keeps the one they have - the
command reports it rather than writing a second row, which the partial unique index would refuse
anyway - so an invite script may be re-run without checking first.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Importable as `python -m app.scripts.grant_creator` from the server directory, and as a plain
# script from anywhere.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.config import load_settings  # noqa: E402
from app.database import Database  # noqa: E402
from app.errors import BusinessError  # noqa: E402
from app.repository import Repository  # noqa: E402
from app.services.creator import CreatorService  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Grant BranchVerse Creator status to an account.")
    parser.add_argument("--handle", required=True, help="the handle of the account to make a creator")
    parser.add_argument(
        "--by",
        default=None,
        help="handle of the operator issuing the grant, recorded on the row (CLI grants have none by default)",
    )
    parser.add_argument("--note", default="", help="why this grant exists, e.g. 'invite'")
    arguments = parser.parse_args(argv)

    settings = load_settings()
    database = Database(settings.database_path)
    # Migrations are not the operator's job to remember: against a database the application has
    # never opened, the grant table would not exist yet.
    database.initialize()
    service = CreatorService(Repository(database))

    try:
        account = service.require_account(arguments.handle)
        granted_by = None
        if arguments.by is not None:
            granted_by = service.require_account(arguments.by)["id"]
        grant, created = service.grant(account["id"], granted_by=granted_by, note=arguments.note)
    except BusinessError as refusal:
        print(f"refused: {refusal}")
        return 1

    print(f"database : {settings.database_path}")
    print(f"account  : @{account['handle']} ({account['id']})")
    if created:
        print(f"granted  : {grant['id']} at {grant['granted_at']}")
        print(f"note     : {grant['note'] or '(none)'}")
        print("This account can now create Original Stories. It can still do nothing it could not")
        print("do before inside Stories, and revoking the grant later will not touch what it owns.")
    else:
        print(f"already a creator: {grant['id']} granted at {grant['granted_at']}")
        print("Nothing was written.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
