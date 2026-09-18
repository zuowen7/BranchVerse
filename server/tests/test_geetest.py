"""GeeTest v4 server-side validation.

Written before the module exists. The contract is the vendor's
(https://docs.geetest.com/BehaviorVerification/apirefer/api/server/): POST the four fields the
widget produced plus an HMAC-SHA256 signature, and read `result`.

The outcome contract is shared with the other provider, and one rule in it comes from the
vendor's own sample rather than from this project's instincts: a call that fails is allowed
through, because the provider's outage is not the visitor's problem. See
docs/proposals/email-verification.md.
"""

from __future__ import annotations

import hashlib
import hmac

import httpx
import pytest

from app.botcheck import BotCheckOutcome
from app.geetest import verify_geetest

CAPTCHA_ID = "647f5ed2ed8acb4be36784e01556bb71"
CAPTCHA_KEY = "b09a7aafbfd83f73b35a9b530d0337bf"
LOT_NUMBER = "a1b2c3d4e5"

FIELDS = {
    "lot_number": LOT_NUMBER,
    "captcha_output": "output-blob",
    "pass_token": "token-blob",
    "gen_time": "1726000000",
}


class FakeResponse:
    def __init__(self, status_code: int = 200, payload: object = None) -> None:
        self.status_code = status_code
        self._payload = payload

    def json(self) -> object:
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


class FakePost:
    def __init__(self, response: FakeResponse | Exception) -> None:
        self.response = response
        self.calls: list[dict] = []

    def __call__(self, url: str, *, data: dict, timeout: float) -> FakeResponse:
        self.calls.append({"url": url, "data": data, "timeout": timeout})
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


def verify(response: FakeResponse | Exception, **overrides):
    post = FakePost(response)
    fields = {**FIELDS, **overrides}
    outcome = verify_geetest(
        captcha_id=CAPTCHA_ID, captcha_key=CAPTCHA_KEY, post=post, **fields
    )
    return outcome, post


# --- the signature ------------------------------------------------------------------------


def test_the_signature_is_hmac_sha256_of_the_lot_number_under_the_key():
    """This is the whole reason the call cannot be forged from the client side."""
    expected = hmac.new(CAPTCHA_KEY.encode(), LOT_NUMBER.encode(), hashlib.sha256).hexdigest()

    _, post = verify(FakeResponse(payload={"result": "success"}))

    assert post.calls[0]["data"]["sign_token"] == expected


def test_the_captcha_id_goes_in_the_query_string():
    _, post = verify(FakeResponse(payload={"result": "success"}))

    assert post.calls[0]["url"] == f"http://gcaptcha4.geetest.com/validate?captcha_id={CAPTCHA_ID}"


def test_the_four_widget_fields_are_forwarded_unchanged():
    _, post = verify(FakeResponse(payload={"result": "success"}))

    sent = post.calls[0]["data"]
    assert sent["lot_number"] == LOT_NUMBER
    assert sent["captcha_output"] == "output-blob"
    assert sent["pass_token"] == "token-blob"
    assert sent["gen_time"] == "1726000000"


def test_a_bounded_timeout_is_passed():
    _, post = verify(FakeResponse(payload={"result": "success"}))

    assert 0 < post.calls[0]["timeout"] <= 10


# --- the answer ---------------------------------------------------------------------------


def test_success_verifies():
    outcome, _ = verify(FakeResponse(payload={"result": "success"}))

    assert outcome is BotCheckOutcome.VERIFIED


def test_fail_is_a_refusal():
    outcome, _ = verify(FakeResponse(payload={"result": "fail", "reason": "pass_token expired"}))

    assert outcome is BotCheckOutcome.REJECTED


@pytest.mark.parametrize("payload", [{"result": "unknown"}, {"result": None}, {}, {"reason": "x"}])
def test_anything_that_is_not_the_word_success_is_a_refusal(payload):
    """The vendor branches on `== 'success'`, so everything else is a fail. Matching that means
    a value we have never seen cannot become an accidental bypass."""
    outcome, _ = verify(FakeResponse(payload=payload))

    assert outcome is BotCheckOutcome.REJECTED


# --- reaching the provider: fail open, as the vendor's own sample does ---------------------


@pytest.mark.parametrize(
    "failure",
    [
        httpx.ConnectError("no route to host"),
        httpx.TimeoutException("too slow"),
        httpx.ReadError("connection reset"),
    ],
)
def test_a_call_that_raises_is_allowed_through(failure):
    """The provider's outage is not the visitor's problem. The account still has to verify its
    address before it can publish, which is what bounds this."""
    outcome, _ = verify(failure)

    assert outcome is BotCheckOutcome.DEGRADED


@pytest.mark.parametrize("status", [429, 500, 502, 503, 504])
def test_a_non_200_answer_is_allowed_through(status):
    outcome, _ = verify(FakeResponse(status_code=status, payload={"result": "fail"}))

    assert outcome is BotCheckOutcome.DEGRADED


def test_a_body_that_is_not_json_is_allowed_through():
    outcome, _ = verify(FakeResponse(payload=ValueError("not json")))

    assert outcome is BotCheckOutcome.DEGRADED


# --- a request that never had a chance ----------------------------------------------------
# These reach no provider: there is nothing to ask about. Refusing them is not the fail-open
# rule, and it is what stops a bot that simply omits the fields.


@pytest.mark.parametrize("missing", ["lot_number", "captcha_output", "pass_token", "gen_time"])
def test_a_missing_widget_field_is_refused_without_a_call(missing):
    post = FakePost(FakeResponse(payload={"result": "success"}))
    fields = {**FIELDS, missing: ""}

    outcome = verify_geetest(captcha_id=CAPTCHA_ID, captcha_key=CAPTCHA_KEY, post=post, **fields)

    assert outcome is BotCheckOutcome.REJECTED
    assert post.calls == []


def test_a_whitespace_field_is_refused_without_a_call():
    post = FakePost(FakeResponse(payload={"result": "success"}))
    fields = {**FIELDS, "pass_token": "   "}

    outcome = verify_geetest(captcha_id=CAPTCHA_ID, captcha_key=CAPTCHA_KEY, post=post, **fields)

    assert outcome is BotCheckOutcome.REJECTED
    assert post.calls == []
