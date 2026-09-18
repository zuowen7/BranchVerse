from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHash, VerificationError

from ..clock import now_iso
from ..errors import Conflict, Unauthorized
from ..repository import Repository
from ..schemas import RegisterIn

PASSWORD_HASHER = PasswordHasher()
SESSION_DAYS = 30

# Verified against when no account matches the identifier, so a login for an account that does not
# exist costs the same Argon2 work as one for an account that does. Without it the miss returns
# before any hashing and answers measurably faster, which turns response time into an oracle for
# "does this person have an account here". Computed once at import, with the same hasher settings as
# a real account, so the work is comparable.
_DUMMY_HASH = PASSWORD_HASHER.hash("a-password-that-is-never-anyones")


class AuthService:
    def __init__(self, repository: Repository, session_secret: str):
        self.repository = repository
        self.accounts = repository.accounts
        self.session_secret = session_secret

    def register(self, payload: RegisterIn) -> tuple[dict, str]:
        timestamp = now_iso()
        user = {
            "id": f"user-{uuid.uuid4().hex}", "handle": payload.handle,
            "display_name": payload.display_name, "bio": payload.bio,
            "email": payload.email, "email_verified_at": None,
            "created_at": timestamp, "updated_at": timestamp,
        }
        password_hash = PASSWORD_HASHER.hash(payload.password)
        with self.repository.db.transaction() as conn:
            if self.accounts.handle_exists(conn, payload.handle):
                raise Conflict("handle already exists", code="REGISTER_HANDLE_TAKEN")
            # Checked inside the transaction, so the unique index is the backstop rather than the
            # thing the message depends on.
            if payload.email and self.accounts.email_exists(conn, payload.email):
                raise Conflict("that address already has an account", code="REGISTER_EMAIL_TAKEN")
            self.accounts.insert_user(conn, user)
            self.accounts.insert_account(conn, user["id"], password_hash, timestamp)
            token = self._create_session(conn, user["id"])
        return user, token

    def login(self, identifier: str, password: str) -> tuple[dict, str]:
        """Sign in by address or by handle.

        The address is tried first and the handle second, both times, rather than deciding from the
        "@" which one this is: a guess is a rule that can be wrong, while the lookup it saves is one
        indexed query. A handle may not contain an "@", so the two can never name different
        accounts and the order cannot change who is signed in.

        Whichever way it misses, the answer is the same one and the same amount of work, because
        both are answers to "does this person have an account here". See _DUMMY_HASH.
        """
        with self.repository.db.connect() as conn:
            account = (
                self.accounts.get_account_by_email(conn, identifier)
                or self.accounts.get_account(conn, identifier)
            )
        if account is None:
            # Spend the same work a real account would, then answer identically. See _DUMMY_HASH.
            try:
                PASSWORD_HASHER.verify(_DUMMY_HASH, password)
            except (InvalidHash, VerificationError):
                pass
            raise Unauthorized("invalid identifier or password")
        try:
            PASSWORD_HASHER.verify(account["password_hash"], password)
        except (InvalidHash, VerificationError) as exc:
            raise Unauthorized("invalid identifier or password") from exc
        new_hash = PASSWORD_HASHER.hash(password) if PASSWORD_HASHER.check_needs_rehash(account["password_hash"]) else None
        with self.repository.db.transaction() as conn:
            if new_hash:
                self.accounts.update_password(conn, account["id"], new_hash)
            token = self._create_session(conn, account["id"])
        account.pop("password_hash")
        return account, token

    def _token_hash(self, token: str) -> str:
        return hmac.new(self.session_secret.encode(), token.encode(), hashlib.sha256).hexdigest()

    def _create_session(self, conn, user_id: str) -> str:
        token = secrets.token_urlsafe(32)
        timestamp = now_iso()
        expires_at = (datetime.now(timezone.utc) + timedelta(days=SESSION_DAYS)).isoformat()
        self.accounts.insert_session(conn, user_id, self._token_hash(token), expires_at, timestamp)
        return token

    def user_for_session(self, token: str | None) -> dict | None:
        if not token or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", token):
            return None
        with self.repository.db.connect() as conn:
            return self.accounts.user_for_session(conn, self._token_hash(token), now_iso())

    def logout(self, token: str | None) -> None:
        if token and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", token):
            with self.repository.db.transaction() as conn:
                self.accounts.delete_session(conn, self._token_hash(token))
