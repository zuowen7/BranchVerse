"""Deleting an account, and deciding what of it has to stay.

A person asking to be deleted is asking for the *person* to go. Their published routes are part of a
story graph other people read and branch from, so the graph stays: the nodes keep their text, their
parents and their children, and lose the only thing that pointed at the account.

Deleting those nodes instead is not an option, and the reason is not sentiment. `nodes.parent_id`
is `ON DELETE RESTRICT` and is what navigation, lineage and the choice lists are built on, so
removing a node in the middle of a story either fails outright or leaves another author's route
hanging off a row that no longer exists. Anonymising is the only version of this that keeps every
other reader's routes working.

An unpublished draft is the case the published-content rule was never right for. Nobody else could
read it, nobody could branch from it, and a Story created but never published was a private draft -
so it is deleted rather than kept and anonymised, which is what docs/creator-system-v0.11.md
section 8 and the delete-account rule in docs/architecture-audit-2026-09-18.md section 2.6 ask for.
The exception is a draft something else already points at, which is kept and anonymised instead:
breaking a reference to keep a promise about a draft would trade one promise for a worse one.

What is removed outright: the address, the password hash, every session, every confirmation
token, every like, and every unpublished draft that nothing depends on. What stays, attached to a
tombstone account with no way to sign in: the text they published.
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

    def draft_dependants(self, conn, story_id: str, user_id: str) -> list[str]:
        """Why this draft has to be kept, as a list of reasons (empty means it can go).

        A draft is only deletable while nothing outside it refers to it. Three things can:

        * a node inside it written by somebody else. A draft does not accept community routes, so
          this is not reachable through the API today - but the answer must not depend on that
          staying true, and a node written into a draft by an earlier version of the product is
          exactly the row that would be silently destroyed.
        * another Story forked from it, or naming it as its origin.
        * another Story forked from one of its nodes.
        """
        reasons = []
        if conn.execute(
            "SELECT 1 FROM nodes WHERE story_id = ? AND author_id <> ? LIMIT 1",
            (story_id, user_id),
        ).fetchone():
            reasons.append("another author wrote inside it")
        if conn.execute(
            """SELECT 1 FROM stories
               WHERE id <> ? AND (forked_from_story_id = ? OR origin_story_id = ?)
               LIMIT 1""",
            (story_id, story_id, story_id),
        ).fetchone():
            reasons.append("another story derives from it")
        if conn.execute(
            """SELECT 1 FROM stories
               WHERE forked_from_node_id IN (SELECT id FROM nodes WHERE story_id = ?)
               LIMIT 1""",
            (story_id,),
        ).fetchone():
            reasons.append("another story derives from one of its nodes")
        return reasons

    def delete(self, user_id: str) -> dict:
        """Delete an account, returning what happened so the caller can report it honestly."""
        with self.repository.db.transaction() as conn:
            account = self.repository.accounts.get_user(conn, user_id)
            if account is None:
                raise NotFound("no such account", code="ACCOUNT_NOT_FOUND")
            if user_id == TOMBSTONE_ID:
                raise NotFound("that is the anonymised author, not an account", code="ACCOUNT_NOT_FOUND")

            published = conn.execute("SELECT COUNT(*) FROM nodes WHERE author_id = ?", (user_id,)).fetchone()[0]
            owned = [dict(row) for row in conn.execute("SELECT id, status FROM stories WHERE owner_id = ?", (user_id,))]
            likes = conn.execute("SELECT COUNT(*) FROM reactions WHERE user_id = ?", (user_id,)).fetchone()[0]

            # Created on demand: a deployment that never deletes anyone should not carry an
            # empty author row in its catalog.
            conn.execute(
                """INSERT OR IGNORE INTO users(id, handle, display_name, bio, email, email_verified_at, created_at, updated_at)
                   VALUES(?,?,?,'',NULL,NULL,?,?)""",
                (TOMBSTONE_ID, TOMBSTONE_HANDLE, TOMBSTONE_DISPLAY_NAME, account["created_at"], account["updated_at"]),
            )
            # Reassign, never delete. See the module docstring for why this is not negotiable.
            # The drafts are decided first, and before the node authors are reassigned: the check
            # for "somebody else wrote inside it" is about who wrote what, and it stops being able
            # to tell once this account's own nodes have been moved to the tombstone.
            anonymised = 0
            deleted_drafts = 0
            for story in owned:
                if story["status"] != "draft" or self.draft_dependants(conn, story["id"], user_id):
                    conn.execute("UPDATE stories SET owner_id = ? WHERE id = ?", (TOMBSTONE_ID, story["id"]))
                    anonymised += 1
                else:
                    # Nodes, reactions and events belong to the Story and cascade with it. Nothing
                    # else referenced it - `draft_dependants` just checked - so this cannot break
                    # another reader's route.
                    conn.execute("DELETE FROM stories WHERE id = ?", (story["id"],))
                    deleted_drafts += 1
            conn.execute("UPDATE nodes SET author_id = ? WHERE author_id = ?", (TOMBSTONE_ID, user_id))
            # The account row goes last, and takes the password hash, the sessions, the
            # confirmation tokens, the likes, the creator grants and the reading events with it -
            # all of those cascade.
            conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
            if conn.execute("PRAGMA foreign_key_check").fetchone():
                raise ValueError("deleting this account would leave an invalid foreign key reference")

        return {
            "id": user_id,
            "handle": account["handle"],
            "anonymised_routes": published,
            "anonymised_stories": anonymised,
            "deleted_draft_stories": deleted_drafts,
            "removed_likes": likes,
        }
