"""Server-side Turnstile verification.

The widget is decoration. Only this call, with the secret, turns a token into a decision, and
the difference between its outcomes is the difference between telling a visitor "you look like
a bot" and telling them "something on our side is broken, try again".

See docs/proposals/email-verification.md for the design and docs/security-hardening.md for why
an unreachable Cloudflare refuses rather than allows.
"""

from __future__ import annotations

import logging
from enum import Enum
from typing import Any, Callable

import httpx

logger = logging.getLogger(__name__)

SITEVERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
DEFAULT_TIMEOUT_SECONDS = 5.0

# Cloudflare's own failure, not a statement about the visitor.
_INFRASTRUCTURE_CODES = {"internal-error"}
# The token was already spent or aged out. A double-submit lands here, and it is a retry.
_RETRYABLE_CODES = {"timeout-or-duplicate"}


class TurnstileOutcome(Enum):
    VERIFIED = "verified"
    #: Cloudflare answered, and the answer was no.
    REJECTED = "rejected"
    #: The token was spent or expired; a fresh widget run fixes it.
    DUPLICATE = "duplicate"
    #: No answer we can trust. The caller must refuse: allowing a registration here would turn
    #: a Cloudflare outage into silently disabled bot protection.
    UNAVAILABLE = "unavailable"


def verify_turnstile(
    token: str | None,
    *,
    secret: str,
    remote_ip: str | None = None,
    post: Callable[..., Any] = httpx.post,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> TurnstileOutcome:
    """Ask Cloudflare whether this token is a real, unspent one.

    ``post`` is injected so the decision table above can be tested without a network, in the
    same way the rate limiter takes an injected clock.
    """
    if not token or not token.strip():
        # A malformed client, not a Cloudflare problem, and not worth a round trip.
        return TurnstileOutcome.REJECTED

    data: dict[str, str] = {"secret": secret, "response": token}
    if remote_ip:
        data["remoteip"] = remote_ip

    try:
        response = post(SITEVERIFY_URL, data=data, timeout=timeout)
    except Exception:
        # Deliberately broad: DNS failure, connection reset, TLS error and timeout all mean the
        # same thing here, and none of them are the visitor's fault.
        logger.warning("turnstile verification could not be reached", exc_info=True)
        return TurnstileOutcome.UNAVAILABLE

    if response.status_code != 200:
        logger.warning("turnstile verification returned %s", response.status_code)
        return TurnstileOutcome.UNAVAILABLE

    try:
        payload = response.json()
    except Exception:
        logger.warning("turnstile verification returned a body that is not JSON", exc_info=True)
        return TurnstileOutcome.UNAVAILABLE

    if not isinstance(payload, dict) or not isinstance(payload.get("success"), bool):
        # A shape we do not understand is not a yes.
        logger.warning("turnstile verification returned an unexpected body")
        return TurnstileOutcome.UNAVAILABLE

    if payload["success"]:
        return TurnstileOutcome.VERIFIED

    codes = payload.get("error-codes")
    reported = {code for code in codes if isinstance(code, str)} if isinstance(codes, list) else set()

    if reported & _INFRASTRUCTURE_CODES:
        # Cloudflare is telling us about itself, not about the visitor.
        return TurnstileOutcome.UNAVAILABLE
    if reported & _RETRYABLE_CODES:
        return TurnstileOutcome.DUPLICATE
    # Unknown codes are refusals: a new code should not become an accidental bypass.
    return TurnstileOutcome.REJECTED
