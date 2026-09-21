"""Who may start a new Original Story, and where that answer comes from.

Creator status is a grant, not a property of the account. That is the whole design: a grant can be
revoked, it records who issued it and why, and re-issuing one does not rewrite the account row or
invalidate anything the person already published. `creator_grants` therefore keeps history, and the
partial index `one_active_creator_grant_per_user` is what makes "at most one open grant" a fact the
database holds rather than a rule this module remembers to apply.

The scope of the grant is deliberately narrow. It allows exactly one thing - creating a new Original
Story from nothing (`can_create_original_story`, and `POST /api/v1/stories`). Everything else a
story owner does is governed by `stories.owner_id`, so revoking a grant does not take away the
ability to maintain a Story somebody already owns: the Creator/Variant audit calls out that
mistake by name (docs/architecture-audit-2026-09-18.md section 1.2). Suspending an account is a
different control again, and is not this table's job.
"""

from __future__ import annotations

import uuid

from ..clock import now_iso
from ..errors import NotFound
from ..repository import Repository


class CreatorService:
    def __init__(self, repository: Repository):
        self.repository = repository
        self.creators = repository.creators

    def is_creator(self, user_id: str) -> bool:
        """Does this account hold an open grant right now?

        Callers ask this where the answer decides something - the capability sent to the client, and
        the gate on creating a Story - so it reads the grant table rather than remembering a value
        from when the session was made. A revoked grant stops counting on the next request.
        """
        with self.repository.db.connect() as conn:
            return self.creators.has_active_grant(conn, user_id)

    def active_grant(self, user_id: str) -> dict | None:
        with self.repository.db.connect() as conn:
            return self.creators.active_grant(conn, user_id)

    def account_for_handle(self, handle: str) -> dict | None:
        with self.repository.db.connect() as conn:
            return self.repository.accounts.get_user_by_handle(conn, handle)

    def grant(
        self,
        user_id: str,
        *,
        granted_by: str | None = None,
        note: str = "",
    ) -> tuple[dict, bool]:
        """Grant Creator status, or return the grant that is already open.

        Idempotent on purpose: `one_active_creator_grant_per_user` would refuse a second open row,
        and an invitation script or an operator re-running a command should not have to check first
        or read a constraint error to learn the person already has one. The second element says
        whether a row was written, so a caller can report what happened rather than what it asked
        for.
        """
        with self.repository.db.transaction() as conn:
            existing = self.creators.active_grant(conn, user_id)
            if existing is not None:
                return existing, False
            grant = {
                "id": f"grant-{uuid.uuid4().hex}",
                "user_id": user_id,
                "granted_at": now_iso(),
                "granted_by": granted_by,
                "note": note,
            }
            self.creators.insert_grant(conn, grant)
        return {**grant, "revoked_at": None}, True

    def revoke(self, user_id: str) -> int:
        """Close the open grant, if there is one. Returns how many rows were closed.

        Zero is a success, not a failure: a revoke that finds nothing to do has the state the caller
        asked for. The row itself stays, with `revoked_at` set, so the history of who was a Creator
        and when survives the revocation.
        """
        with self.repository.db.transaction() as conn:
            return self.creators.revoke_active_grant(conn, user_id, now_iso())

    def require_account(self, handle: str) -> dict:
        """The account behind a handle, or `ACCOUNT_NOT_FOUND` - the CLI's only lookup."""
        account = self.account_for_handle(handle)
        if account is None:
            raise NotFound(f"no account with the handle {handle!r}", code="ACCOUNT_NOT_FOUND")
        return account
