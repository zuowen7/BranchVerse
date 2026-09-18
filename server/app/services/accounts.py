"""Deleting an account, and deciding what of it has to stay.

A person asking to be deleted is asking for the *person* to go. Their routes are part of a story
graph other people read and branch from, so the graph stays: the nodes keep their text, their
parents and their children, and lose the only thing that pointed at the account.

Deleting the nodes instead is not an option, and the reason is not sentiment. `nodes.parent_id`
is `ON DELETE RESTRICT` and is what navigation, lineage and the choice lists are built on, so
removing a node in the middle of a story either fails outright or leaves another author's route
hanging off a row that no longer exists. Anonymising is the only version of this that keeps every
other reader's routes working.

What is removed outright: the address, the password hash, every session, every confirmation
token, and every like. What stays, attached to a tombstone account with no way to sign in: the
text they published.
"""

from __future__ import annotations

from ..errors import NotFound
from ..repository import Repository

# The account published content is moved to. It has no auth_accounts row, so nothing can sign in
# as it, and `handle` is reserved in the sense that no person can register it: registration would
# collide with this row's unique handle.
TOMBSTONE_ID = "user-deleted"
TOMBSTONE_HANDLE = "deleted"
TOMBSTONE_DISPLAY_NAME = "已注销作者"


class AccountDeletionService:
    def __init__(self, repository: Repository):
        self.repository = repository

    def find(self, handle: str) -> dict | None:
        with self.repository.db.connect() as conn:
            return self.repository.accounts.get_account(conn, handle)

    def delete(self, user_id: str) -> dict:
        """Delete an account, returning what happened so the caller can report it honestly."""
        with self.repository.db.transaction() as conn:
            account = self.repository.accounts.get_user(conn, user_id)
            if account is None:
                raise NotFound("no such account", code="ACCOUNT_NOT_FOUND")
            if user_id == TOMBSTONE_ID:
                raise NotFound("that is the anonymised author, not an account", code="ACCOUNT_NOT_FOUND")

            published = conn.execute("SELECT COUNT(*) FROM nodes WHERE author_id = ?", (user_id,)).fetchone()[0]
            owned = conn.execute("SELECT COUNT(*) FROM stories WHERE owner_id = ?", (user_id,)).fetchone()[0]
            likes = conn.execute("SELECT COUNT(*) FROM reactions WHERE user_id = ?", (user_id,)).fetchone()[0]

            # Created on demand: a deployment that never deletes anyone should not carry an
            # empty author row in its catalog.
            conn.execute(
                """INSERT OR IGNORE INTO users(id, handle, display_name, bio, email, email_verified_at, created_at, updated_at)
                   VALUES(?,?,?,'',NULL,NULL,?,?)""",
                (TOMBSTONE_ID, TOMBSTONE_HANDLE, TOMBSTONE_DISPLAY_NAME, account["created_at"], account["updated_at"]),
            )
            # Reassign, never delete. See the module docstring for why this is not negotiable.
            conn.execute("UPDATE nodes SET author_id = ? WHERE author_id = ?", (TOMBSTONE_ID, user_id))
            conn.execute("UPDATE stories SET owner_id = ? WHERE owner_id = ?", (TOMBSTONE_ID, user_id))
            # The account row goes last, and takes the password hash, the sessions, the
            # confirmation tokens, the likes and the reading events with it - all of those cascade.
            conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
            if conn.execute("PRAGMA foreign_key_check").fetchone():
                raise ValueError("deleting this account would leave an invalid foreign key reference")

        return {
            "id": user_id,
            "handle": account["handle"],
            "anonymised_routes": published,
            "anonymised_stories": owned,
            "removed_likes": likes,
        }
