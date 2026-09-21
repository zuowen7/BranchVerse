"""Revoke Creator status from an account.

    cd server
    python -m app.scripts.revoke_creator --handle 槐序

Revoking closes the open grant; it does not delete the row, and it does not touch anything the
account already owns. That is the whole point of a grant rather than a role column: someone who was
a Creator and is not one any more cannot start a new Original Story, and can still maintain every
Story they own and every community route they can write as a member
(docs/creator-system-v0.11.md section 21).

Re-running the command after a revocation is not an error - there is simply nothing open to close -
so a script around it does not have to branch on what it already knows.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.config import load_settings  # noqa: E402
from app.database import Database  # noqa: E402
from app.errors import BusinessError  # noqa: E402
from app.repository import Repository  # noqa: E402
from app.services.creator import CreatorService  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Revoke BranchVerse Creator status from an account.")
    parser.add_argument("--handle", required=True, help="the handle of the account to demote")
    arguments = parser.parse_args(argv)

    settings = load_settings()
    database = Database(settings.database_path)
    database.initialize()
    service = CreatorService(Repository(database))

    try:
        account = service.require_account(arguments.handle)
        closed = service.revoke(account["id"])
    except BusinessError as refusal:
        print(f"refused: {refusal}")
        return 1

    print(f"database : {settings.database_path}")
    print(f"account  : @{account['handle']} ({account['id']})")
    if closed:
        print(f"revoked  : {closed} open grant(s) closed")
        print("This account can no longer create Original Stories. Stories it already owns are")
        print("untouched: ownership, not the grant, is what lets it manage them.")
    else:
        print("no open creator grant; nothing was changed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
