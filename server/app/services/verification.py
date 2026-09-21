"""Issuing and spending email verification tokens.

A token is a password with a short life, so it is treated like one: only a hash is stored, it is
single-use, it expires, and it carries the address it was issued for so that changing an address
invalidates a link sent to the old one.

The mail is sent by the caller, not here. Sending is the part that can fail for reasons that are
not the account's fault, and the account's fate should not depend on it.
"""

from __future__ import annotations

import hashlib
import logging
import secrets
from datetime import datetime, timedelta, timezone

from ..clock import now_iso
from ..errors import InvalidOperation
from ..mailer import MailDeliveryError, Mailer, password_reset_link, verification_link
from ..repository import Repository
from .auth import PASSWORD_HASHER

logger = logging.getLogger(__name__)

PURPOSE_VERIFY = "verify"
PURPOSE_RESET = "reset"


def token_hash(token: str) -> str:
    """SHA-256, and no secret in the mix.

    Session tokens are HMAC'd under the session secret because they are long-lived and a leaked
    database should not yield working sessions. A verification token is already short-lived and
    single-use, so a plain digest is enough, and it keeps the value verifiable from a log line
    during support without handing over the secret.
    """
    return hashlib.sha256(token.encode()).hexdigest()


class VerificationService:
    def __init__(self, repository: Repository, mailer: Mailer, *, public_url: str, ttl_minutes: int, reset_ttl_minutes: int = 30):
        self.repository = repository
        self.accounts = repository.accounts
        self.mailer = mailer
        self.public_url = public_url
        self.ttl_minutes = ttl_minutes
        self.reset_ttl_minutes = reset_ttl_minutes

    def issue(self, conn, user_id: str, email: str) -> str:
        """Replace any outstanding link for this address and return the new token.

        Replacement rather than accumulation: a reader who clicks "resend" three times should
        have one working link, and an old link leaking out of an inbox should not still work.
        """
        timestamp = now_iso()
        token = secrets.token_urlsafe(32)
        self.accounts.consume_pending_tokens(conn, email, PURPOSE_VERIFY, timestamp)
        self.accounts.insert_email_token(
            conn,
            token_hash=token_hash(token),
            user_id=user_id,
            purpose=PURPOSE_VERIFY,
            email=email,
            expires_at=(datetime.now(timezone.utc) + timedelta(minutes=self.ttl_minutes)).isoformat(),
            created_at=timestamp,
        )
        return token

    def send(self, email: str, token: str, *, context: str) -> None:
        """Deliver a link, and never let the delivery decide whether the account exists."""
        try:
            self.mailer.send_verification(email, verification_link(self.public_url, token))
        except MailDeliveryError:
            # Registration and resend both continue: the account is real, and the resend
            # endpoint is how a reader recovers. Logged at ERROR because a mail outage that
            # nobody notices looks exactly like a feature that works.
            logger.error("could not send a verification mail during %s for %s", context, email, exc_info=True)

    def request_reset(self, email: str, *, ttl_minutes: int) -> tuple[str, str] | None:
        timestamp = now_iso()
        token = secrets.token_urlsafe(32)
        with self.repository.db.transaction() as conn:
            account = self.accounts.get_account_by_email(conn, email)
            if account is None or not account.get("email"):
                return None
            self.accounts.consume_pending_tokens(conn, email, PURPOSE_RESET, timestamp)
            self.accounts.insert_email_token(
                conn, token_hash=token_hash(token), user_id=account["id"], purpose=PURPOSE_RESET,
                email=email, expires_at=(datetime.now(timezone.utc) + timedelta(minutes=ttl_minutes)).isoformat(),
                created_at=timestamp,
            )
        return email, token

    def send_reset(self, email: str, token: str) -> None:
        try:
            self.mailer.send_password_reset(email, password_reset_link(self.public_url, token))
        except MailDeliveryError:
            logger.error("could not send a password reset mail", exc_info=True)

    def reset_password(self, token: str, password: str) -> None:
        if not token or not token.strip():
            raise InvalidOperation("this password reset link is not valid", code="RESET_BAD_TOKEN")
        digest = token_hash(token.strip())
        timestamp = now_iso()
        with self.repository.db.transaction() as conn:
            row = self.accounts.email_token(conn, digest, PURPOSE_RESET)
            if row is None or row["used_at"] is not None or row["expires_at"] <= timestamp:
                raise InvalidOperation("this password reset link is not valid", code="RESET_BAD_TOKEN")
            account = self.accounts.get_user(conn, row["user_id"])
            if account is None or (account.get("email") or "") != row["email"]:
                raise InvalidOperation("this password reset link is not valid", code="RESET_BAD_TOKEN")
            self.accounts.consume_email_token(conn, digest, timestamp)
            self.accounts.update_password(conn, account["id"], PASSWORD_HASHER.hash(password))
            self.accounts.revoke_sessions(conn, account["id"])

    def verify(self, token: str) -> dict:
        """Spend a token, or explain why it cannot be spent.

        The two refusals carry different codes on purpose: "this link is used up" and "this link
        is wrong" need different words in front of a reader, and a double-submit is not an
        attack.
        """
        if not token or not token.strip():
            raise InvalidOperation("this verification link is not valid", code="VERIFY_BAD_TOKEN")

        timestamp = now_iso()
        digest = token_hash(token.strip())
        with self.repository.db.transaction() as conn:
            row = self.accounts.email_token(conn, digest, PURPOSE_VERIFY)
            if row is None:
                raise InvalidOperation("this verification link is not valid", code="VERIFY_BAD_TOKEN")
            if row["used_at"] is not None:
                raise InvalidOperation("this address is already confirmed", code="VERIFY_ALREADY_VERIFIED")
            if row["expires_at"] <= timestamp:
                raise InvalidOperation("this verification link has expired", code="VERIFY_BAD_TOKEN")
            account = self.accounts.get_user(conn, row["user_id"])
            if account is None:
                raise InvalidOperation("this verification link is not valid", code="VERIFY_BAD_TOKEN")
            # The token carries the address it was issued for, so a link mailed to an old address
            # cannot confirm a new one.
            if (account["email"] or "") != row["email"]:
                raise InvalidOperation("this verification link is not valid", code="VERIFY_BAD_TOKEN")
            if account["email_verified_at"] is not None:
                self.accounts.consume_email_token(conn, digest, timestamp)
                raise InvalidOperation("this address is already confirmed", code="VERIFY_ALREADY_VERIFIED")
            self.accounts.consume_email_token(conn, digest, timestamp)
            self.accounts.mark_email_verified(conn, account["id"], timestamp)
            return self.accounts.get_user(conn, account["id"])
