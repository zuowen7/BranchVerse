"""Sending the one kind of mail this product sends: a verification link.

The protocol exists so the rest of the application never learns which transport is in use - the
same reason the bot check has one outcome contract with two verifiers behind it. Local
development needs no account anywhere, so the console backend is the default and a real one is
chosen only when a credential is present.

A send failure is raised, and the caller decides. Registration does not fail because mail did
not arrive: the account is real and the resend endpoint exists, so turning a mail outage into a
lost sign-up would be the worse trade.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any, Protocol

import httpx

logger = logging.getLogger(__name__)

RESEND_URL = "https://api.resend.com/emails"
DEFAULT_TIMEOUT_SECONDS = 10.0


class MailDeliveryError(RuntimeError):
    """The provider refused the message or could not be reached."""


class Mailer(Protocol):
    def send_verification(self, to: str, link: str) -> None: ...
    def send_password_reset(self, to: str, link: str) -> None: ...


def password_reset_link(public_url: str, token: str) -> str:
    base = public_url.rstrip("/")
    return f"{base}/?mode=community&reset-password={token}"


def verification_link(public_url: str, token: str) -> str:
    """The link a verification mail carries.

    A query parameter rather than a path segment: the frontend is a single page served at `/`,
    so `/?mode=community&verify=...` is reachable on any static host, including one that 404s
    unknown paths before the app can load. The token is never part of the path, so it stays out
    of the API's own request logs and out of any referrer derived from the URL's path.
    """
    base = public_url.rstrip("/")
    return f"{base}/?mode=community&verify={token}"


class ConsoleMailer:
    """Prints links instead of sending them, so development works offline."""

    def send_verification(self, to: str, link: str) -> None:
        logger.info("verification link for %s: %s", to, link)

    def send_password_reset(self, to: str, link: str) -> None:
        logger.info("password reset link for %s: %s", to, link)


class ResendMailer:
    def __init__(
        self,
        *,
        api_key: str,
        sender: str,
        post: Callable[..., Any] = httpx.post,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        self.api_key = api_key
        self.sender = sender
        self.post = post
        self.timeout = timeout

    def send_password_reset(self, to: str, link: str) -> None:
        self._send(to, link, "重置你的 BranchVerse 密码", "如果这不是你本人操作，忽略这封邮件即可。")

    def send_verification(self, to: str, link: str) -> None:
        self._send(to, link, "确认你的 BranchVerse 邮箱", "如果这不是你本人操作，忽略这封邮件即可，账号不会被创建或更改。")

    def _send(self, to: str, link: str, subject: str, footer: str) -> None:
        try:
            response = self.post(
                RESEND_URL,
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={
                    "from": self.sender,
                    "to": [to],
                    "subject": subject,
                    "text": f"打开下面的链接：\n{link}\n\n{footer}",
                },
                timeout=self.timeout,
            )
        except Exception as exc:
            # Broad on purpose: DNS, TLS, timeout and reset all mean the same thing here, which
            # is that the provider was not reachable.
            raise MailDeliveryError("the mail provider could not be reached") from exc

        if response.status_code >= 300:
            # The body carries the reason (an unverified sending domain is the usual one), and
            # without it a misconfigured deployment looks exactly like a working one.
            raise MailDeliveryError(
                f"the mail provider refused the message ({response.status_code}): {response.text[:300]}"
            )


def build_mailer(settings) -> Mailer:
    """Choose the transport once, at startup, so no caller dispatches on a credential."""
    if settings.resend_api_key:
        return ResendMailer(api_key=settings.resend_api_key, sender=settings.mail_from)
    return ConsoleMailer()
