"""GeeTest v4 server-side validation.

The contract is the vendor's: post the four fields the widget produced plus an HMAC-SHA256
signature of the lot number under the captcha key, and read `result`. See
https://docs.geetest.com/BehaviorVerification/apirefer/api/server/

Two rules here come from the vendor's own sample rather than from this project's instincts, and
both are deliberate:

- a call that fails is allowed through (``DEGRADED``), because the provider's outage is not the
  visitor's problem;
- anything that is not the literal string ``success`` is a refusal, because that is how the
  vendor branches, so a value we have never seen cannot become an accidental bypass.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
from collections.abc import Callable
from typing import Any

import httpx

from .botcheck import BotCheckOutcome

logger = logging.getLogger(__name__)

VALIDATE_URL = "http://gcaptcha4.geetest.com/validate"
DEFAULT_TIMEOUT_SECONDS = 5.0


def verify_geetest(
    *,
    lot_number: str | None,
    captcha_output: str | None,
    pass_token: str | None,
    gen_time: str | None,
    captcha_id: str,
    captcha_key: str,
    post: Callable[..., Any] = httpx.post,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> BotCheckOutcome:
    """Ask GeeTest whether these widget fields are a real, unspent verification.

    ``post`` is injected so the decision table can be tested without a network, in the same way
    the rate limiter takes an injected clock.
    """
    fields = {
        "lot_number": lot_number,
        "captcha_output": captcha_output,
        "pass_token": pass_token,
        "gen_time": gen_time,
    }
    if any(not value or not value.strip() for value in fields.values()):
        # Nothing to ask about. This is not the fail-open rule: a bot that omits the fields
        # never reaches the provider, so there is no outage to excuse it.
        return BotCheckOutcome.REJECTED

    sign_token = hmac.new(
        captcha_key.encode(), fields["lot_number"].encode(), hashlib.sha256  # type: ignore[union-attr]
    ).hexdigest()
    data = {**fields, "sign_token": sign_token}  # type: ignore[dict-item]

    try:
        # captcha_id in the query string, as the vendor recommends, so an exception can be
        # located in their logs by id.
        response = post(f"{VALIDATE_URL}?captcha_id={captcha_id}", data=data, timeout=timeout)
    except Exception:
        # Deliberately broad, and deliberately not a refusal: DNS, reset, TLS and timeout all
        # mean the same thing, and the visitor did nothing wrong.
        logger.error("geetest could not be reached; allowing this registration through", exc_info=True)
        return BotCheckOutcome.DEGRADED

    if response.status_code != 200:
        logger.error("geetest returned %s; allowing this registration through", response.status_code)
        return BotCheckOutcome.DEGRADED

    try:
        payload = response.json()
    except Exception:
        logger.error("geetest returned a body that is not JSON; allowing this registration through", exc_info=True)
        return BotCheckOutcome.DEGRADED

    if not isinstance(payload, dict):
        # The call succeeded, so this is an answer we do not understand rather than an outage.
        # The vendor's sample would raise here; refusing is the safe reading.
        logger.warning("geetest returned a body that is not an object")
        return BotCheckOutcome.REJECTED

    if payload.get("result") == "success":
        return BotCheckOutcome.VERIFIED

    logger.info("geetest refused a verification: %s", payload.get("reason"))
    return BotCheckOutcome.REJECTED
