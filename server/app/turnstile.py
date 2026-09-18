"""Cloudflare Turnstile verification.

The widget is decoration. Only this call, with the secret, turns a token into a decision.

Failure semantics match the GeeTest verifier, and therefore match the shape of GeeTest's own
sample: a request that could not be completed is ``DEGRADED`` and the caller allows it, while an
answer we received and did not understand is a refusal. The dividing line is the one the vendor
draws - their `try` wraps the request *and* the JSON parse, and everything caught there becomes
a success. See docs/proposals/email-verification.md.

Turnstile is no longer the default provider: Cloudflare's challenge pages fail for mainland
China traffic, which is the audience this product serves. It is kept for overseas visitors.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

import httpx

from .botcheck import BotCheckOutcome

logger = logging.getLogger(__name__)

SITEVERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
DEFAULT_TIMEOUT_SECONDS = 5.0

# Cloudflare's own failure, not a statement about the visitor, so it takes the same route as an
# unreachable provider rather than telling someone they look like a bot.
_INFRASTRUCTURE_CODES = {"internal-error"}
# The token was already spent or aged out. A double-submit lands here, and it is a retry.
_RETRYABLE_CODES = {"timeout-or-duplicate"}


def verify_turnstile(
    token: str | None,
    *,
    secret: str,
    remote_ip: str | None = None,
    post: Callable[..., Any] = httpx.post,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> BotCheckOutcome:
    """Ask Cloudflare whether this token is a real, unspent one.

    ``post`` is injected so the decision table can be tested without a network.
    """
    if not token or not token.strip():
        # A malformed client, not a provider outage. Nothing to ask about, so nothing to excuse.
        return BotCheckOutcome.REJECTED

    data: dict[str, str] = {"secret": secret, "response": token}
    if remote_ip:
        data["remoteip"] = remote_ip

    try:
        response = post(SITEVERIFY_URL, data=data, timeout=timeout)
    except Exception:
        # Deliberately broad: DNS, reset, TLS and timeout all mean the same thing here.
        logger.error("turnstile could not be reached; allowing this registration through", exc_info=True)
        return BotCheckOutcome.DEGRADED

    if response.status_code != 200:
        logger.error("turnstile returned %s; allowing this registration through", response.status_code)
        return BotCheckOutcome.DEGRADED

    try:
        payload = response.json()
    except Exception:
        logger.error("turnstile returned a body that is not JSON; allowing this registration through", exc_info=True)
        return BotCheckOutcome.DEGRADED

    if not isinstance(payload, dict) or not isinstance(payload.get("success"), bool):
        # The call succeeded, so this is an answer we do not understand rather than an outage.
        logger.warning("turnstile returned an unexpected body")
        return BotCheckOutcome.REJECTED

    if payload["success"]:
        return BotCheckOutcome.VERIFIED

    codes = payload.get("error-codes")
    reported = {code for code in codes if isinstance(code, str)} if isinstance(codes, list) else set()

    if reported & _INFRASTRUCTURE_CODES:
        logger.error("turnstile reported its own failure; allowing this registration through")
        return BotCheckOutcome.DEGRADED
    if reported & _RETRYABLE_CODES:
        return BotCheckOutcome.DUPLICATE
    # Unknown codes are refusals: a new code should not become an accidental bypass.
    return BotCheckOutcome.REJECTED
