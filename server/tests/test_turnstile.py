"""Turnstile verification, at the boundary where the decision is actually made.

Written before the module exists: the widget proves nothing on its own, and the only thing
that turns a token into a decision is this call. See docs/proposals/email-verification.md for
why a failure to reach Cloudflare must refuse rather than allow.
"""

from __future__ import annotations

import httpx
import pytest

from app.botcheck import BotCheckOutcome
from app.turnstile import verify_turnstile

SECRET = "test-secret"


class FakeResponse:
    def __init__(self, status_code: int = 200, payload: object = None, raises: bool = False) -> None:
        self.status_code = status_code
        self._payload = payload
        self._raises = raises

    def json(self) -> object:
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


class FakePost:
    """Records the request and returns whatever the test told it to."""

    def __init__(self, response: FakeResponse | Exception) -> None:
        self.response = response
        self.calls: list[dict] = []

    def __call__(self, url: str, *, data: dict, timeout: float) -> FakeResponse:
        self.calls.append({"url": url, "data": data, "timeout": timeout})
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


def verify(response: FakeResponse | Exception, **kwargs) -> tuple[BotCheckOutcome, FakePost]:
    post = FakePost(response)
    return verify_turnstile("a-token", secret=SECRET, post=post, **kwargs), post


def test_a_successful_answer_verifies():
    outcome, _ = verify(FakeResponse(payload={"success": True}))

    assert outcome is BotCheckOutcome.VERIFIED


def test_the_secret_and_the_token_are_what_get_sent():
    _, post = verify(FakeResponse(payload={"success": True}))

    assert post.calls[0]["data"]["secret"] == SECRET
    assert post.calls[0]["data"]["response"] == "a-token"
    assert post.calls[0]["url"].startswith("https://challenges.cloudflare.com/turnstile/")


def test_the_visitor_address_is_forwarded_when_known():
    _, post = verify(FakeResponse(payload={"success": True}), remote_ip="203.0.113.7")

    assert post.calls[0]["data"]["remoteip"] == "203.0.113.7"


def test_an_address_is_not_invented_when_unknown():
    _, post = verify(FakeResponse(payload={"success": True}))

    assert "remoteip" not in post.calls[0]["data"]


@pytest.mark.parametrize(
    "codes",
    [
        ["invalid-input-response"],
        ["invalid-input-secret"],
        ["bad-request"],
        ["missing-input-response"],
    ],
)
def test_a_refusal_is_reported_as_rejected(codes):
    outcome, _ = verify(FakeResponse(payload={"success": False, "error-codes": codes}))

    assert outcome is BotCheckOutcome.REJECTED


def test_an_already_used_token_is_distinguishable_from_a_wrong_one():
    """A double-submit is a retry, not an attack, and the two need different copy."""
    outcome, _ = verify(FakeResponse(payload={"success": False, "error-codes": ["timeout-or-duplicate"]}))

    assert outcome is BotCheckOutcome.DUPLICATE


def test_cloudflares_own_failure_is_not_held_against_the_visitor():
    """`internal-error` says nothing about the visitor, so it must not read as 'you are a bot'."""
    outcome, _ = verify(FakeResponse(payload={"success": False, "error-codes": ["internal-error"]}))

    assert outcome is BotCheckOutcome.DEGRADED


def test_an_unknown_error_code_is_a_refusal():
    outcome, _ = verify(FakeResponse(payload={"success": False, "error-codes": ["something-new"]}))

    assert outcome is BotCheckOutcome.REJECTED


def test_a_network_failure_is_allowed_through():
    outcome, _ = verify(httpx.ConnectError("no route to host"))

    assert outcome is BotCheckOutcome.DEGRADED


def test_a_timeout_is_allowed_through():
    outcome, _ = verify(httpx.TimeoutException("too slow"))

    assert outcome is BotCheckOutcome.DEGRADED


@pytest.mark.parametrize("status", [429, 500, 502, 503])
def test_a_non_200_answer_is_allowed_through(status):
    outcome, _ = verify(FakeResponse(status_code=status, payload={"success": True}))

    assert outcome is BotCheckOutcome.DEGRADED


def test_a_body_that_is_not_json_is_allowed_through():
    outcome, _ = verify(FakeResponse(payload=ValueError("not json")))

    assert outcome is BotCheckOutcome.DEGRADED


@pytest.mark.parametrize("payload", [None, [], "success", {"unexpected": True}, {"success": "yes"}])
def test_a_body_that_is_not_the_expected_shape_is_a_refusal(payload):
    """The call succeeded, so this is an answer we do not understand rather than an outage."""
    outcome, _ = verify(FakeResponse(payload=payload))

    assert outcome is BotCheckOutcome.REJECTED


def test_a_missing_token_is_refused_before_any_request_is_made():
    """An empty submission is a malformed client, not a Cloudflare problem."""
    post = FakePost(FakeResponse(payload={"success": True}))

    assert verify_turnstile(None, secret=SECRET, post=post) is BotCheckOutcome.REJECTED
    assert verify_turnstile("", secret=SECRET, post=post) is BotCheckOutcome.REJECTED
    assert post.calls == []


def test_a_whitespace_token_is_refused_without_a_request():
    post = FakePost(FakeResponse(payload={"success": True}))

    assert verify_turnstile("   \t\n ", secret=SECRET, post=post) is BotCheckOutcome.REJECTED
    assert post.calls == []


def test_a_bounded_timeout_is_passed():
    """An unbounded call would hold the request open as long as Cloudflare felt like it."""
    _, post = verify(FakeResponse(payload={"success": True}))

    assert 0 < post.calls[0]["timeout"] <= 10


# --- precedence between codes -------------------------------------------------------------
# Cloudflare can report more than one, and the order below is the whole reason the outcomes are
# separate: a visitor must never be told they look like a bot because our dependency broke.


def test_internal_error_outranks_a_specific_code():
    outcome, _ = verify(
        FakeResponse(payload={"success": False, "error-codes": ["invalid-input-response", "internal-error"]})
    )

    assert outcome is BotCheckOutcome.DEGRADED


def test_a_spent_token_outranks_an_invalid_one():
    outcome, _ = verify(
        FakeResponse(payload={"success": False, "error-codes": ["invalid-input-response", "timeout-or-duplicate"]})
    )

    assert outcome is BotCheckOutcome.DUPLICATE


def test_success_wins_even_when_codes_are_also_present():
    outcome, _ = verify(FakeResponse(payload={"success": True, "error-codes": ["invalid-input-response"]}))

    assert outcome is BotCheckOutcome.VERIFIED


# --- malformed bodies ---------------------------------------------------------------------
# Everything here means "we did not understand the answer", which is never a yes.


@pytest.mark.parametrize(
    "codes",
    [
        "timeout-or-duplicate",
        {"timeout-or-duplicate"},
        [123],
        [None],
        [],
    ],
)
def test_error_codes_that_are_not_a_list_of_strings_are_a_refusal(codes):
    outcome, _ = verify(FakeResponse(payload={"success": False, "error-codes": codes}))

    assert outcome is BotCheckOutcome.REJECTED


def test_no_error_codes_at_all_is_a_refusal():
    outcome, _ = verify(FakeResponse(payload={"success": False}))

    assert outcome is BotCheckOutcome.REJECTED


@pytest.mark.parametrize("status", [200, 201, 204])
def test_a_success_status_without_a_usable_body_is_allowed_through(status):
    outcome, _ = verify(FakeResponse(status_code=status, payload=ValueError("empty body")))

    assert outcome is BotCheckOutcome.DEGRADED
