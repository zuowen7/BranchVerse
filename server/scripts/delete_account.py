"""Delete an account on request.

The privacy notice promises this is possible; this is the thing that makes it true. It is a
command rather than an HTTP endpoint on purpose: an endpoint would need its own authentication,
its own rate limiting and its own threat model, to be used perhaps a few times a year. A shell on
the server is already the strongest credential in the system.

    cd server
    python -m scripts.delete_account writer

What it does is in `app/services/accounts.py`, and why it anonymises instead of deleting routes
is in that module's docstring. The one-line version: other people's routes hang off this author's
nodes, so the routes stay and the person goes. An unpublished draft nobody depends on is the
exception - it is deleted, because it was never public in the first place.

Migrations do not run here, so stop the API first, or accept that both processes are writing the
same SQLite file.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Importable as `python -m scripts.delete_account` from the server directory, and as a plain
# script from anywhere.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import load_settings  # noqa: E402
from app.database import Database  # noqa: E402
from app.errors import BusinessError  # noqa: E402
from app.repository import Repository  # noqa: E402
from app.services.accounts import AccountDeletionService  # noqa: E402


def account_scope(path: Path, user_id: str) -> tuple[int, int, int]:
    """What the deletion will keep or remove, so the operator sees it before confirming."""
    with Database(path).connect() as conn:
        routes = conn.execute("SELECT COUNT(*) FROM nodes WHERE author_id = ?", (user_id,)).fetchone()[0]
        stories = conn.execute("SELECT COUNT(*) FROM stories WHERE owner_id = ?", (user_id,)).fetchone()[0]
        drafts = conn.execute(
            "SELECT COUNT(*) FROM stories WHERE owner_id = ? AND status = 'draft'",
            (user_id,),
        ).fetchone()[0]
    return routes, stories, drafts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Delete a BranchVerse account on request.")
    parser.add_argument("handle", help="the handle of the account to delete")
    parser.add_argument("--yes", action="store_true", help="skip the confirmation prompt")
    arguments = parser.parse_args(argv)

    settings = load_settings()
    database = Database(settings.database_path)
    service = AccountDeletionService(Repository(database))

    account = service.find(arguments.handle)
    if account is None:
        print(f"no account with the handle {arguments.handle!r} in {settings.database_path}")
        return 1

    routes, stories, drafts = account_scope(settings.database_path, account["id"])
    print(f"account  : @{account['handle']} ({account['display_name']})")
    print(f"address  : {account['email'] or 'none'}")
    print(f"database : {settings.database_path}")
    print()
    print("This permanently removes the address, the password, every session, every")
    print("confirmation link, every like and every creator grant. It cannot be undone.")
    print(f"It KEEPS {routes} published route(s) and {stories} story/stories, with the author")
    print("replaced by an anonymised one, because other people's routes branch from them.")
    if drafts:
        print(f"Of those stories, up to {drafts} unpublished draft(s) are deleted outright unless")
        print("something else already depends on them.")
    if not arguments.yes:
        answer = input("\ntype the handle again to confirm: ").strip()
        if answer != account["handle"]:
            print("cancelled; nothing was changed")
            return 1

    try:
        report = service.delete(account["id"])
    except BusinessError as refusal:
        print(f"refused: {refusal}")
        return 1

    print()
    print(f"deleted @{report['handle']}")
    print(f"  routes kept and anonymised  : {report['anonymised_routes']}")
    print(f"  stories kept and reassigned : {report['anonymised_stories']}")
    print(f"  unpublished drafts deleted  : {report['deleted_draft_stories']}")
    print(f"  likes removed               : {report['removed_likes']}")
    print()
    print("Backups still hold the pre-deletion copy until they roll over; see docs/deployment.md")
    print("for how many are kept.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
