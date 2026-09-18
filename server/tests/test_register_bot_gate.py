"""The bot gate at the route boundary.

The unit tests decide what each Turnstile outcome means; these prove the router acts on that
decision, and in particular that a refused registration leaves no account behind.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.turnstile import BotCheckOutcome

REGISTRATION = {"handle": "writer", "display_name": "Writer", "bio": "", "password": "a-long-enough-password"}


@pytest.fixture
def app_factory(tmp_path, monkeypatch):
    def factory(*, secret="", outcome=BotCheckOutcome.VERIFIED):
        monkeypatch.setenv("BRANCHVERSE_COOKIE_SECURE", "0")
        monkeypatch.setenv("BRANCHVERSE_SESSION_SECRET", "bot-gate-test-secret")
        monkeypatch.setenv("BRANCHVERSE_TURNSTILE_SECRET", secret)
        app = create_app(tmp_path / "bot.db", seed=False)
        seen: list[dict] = []

        def fake_verifier(token, *, secret, remote_ip=None):
            seen.append({"token": token, "secret": secret, "remote_ip": remote_ip})
            return outcome

        app.state.verify_turnstile = fake_verifier
        return app, seen

    return factory


def body(**extra):
    return {**REGISTRATION, **extra}


def test_an_unconfigured_secret_skips_the_gate_entirely(app_factory):
    """Local development and CI have no Cloudflare account and must still register."""
    app, seen = app_factory(secret="")

    with TestClient(app) as client:
        created = client.post("/api/v1/auth/register", json=body())

    assert created.status_code == 201
    assert seen == []


def test_a_verified_token_registers(app_factory):
    app, seen = app_factory(secret="a-secret")

    with TestClient(app) as client:
        created = client.post("/api/v1/auth/register", json=body(turnstile_token="a-token"))

    assert created.status_code == 201
    assert seen[0]["token"] == "a-token"
    assert seen[0]["secret"] == "a-secret"


def test_the_visitor_address_reaches_the_verifier(app_factory):
    app, seen = app_factory(secret="a-secret")

    with TestClient(app) as client:
        client.post("/api/v1/auth/register", json=body(turnstile_token="a-token"))

    assert seen[0]["remote_ip"] not in (None, "")


def test_a_refusal_is_a_400_with_its_own_code(app_factory):
    app, _ = app_factory(secret="a-secret", outcome=BotCheckOutcome.REJECTED)

    with TestClient(app) as client:
        refused = client.post("/api/v1/auth/register", json=body(turnstile_token="a-token"))

    assert refused.status_code == 400
    assert refused.json()["code"] == "BOT_CHECK_FAILED"


def test_a_spent_token_is_a_400_that_says_retry(app_factory):
    """Distinguishable from a refusal, because a double-submit is not an attack."""
    app, _ = app_factory(secret="a-secret", outcome=BotCheckOutcome.DUPLICATE)

    with TestClient(app) as client:
        refused = client.post("/api/v1/auth/register", json=body(turnstile_token="a-token"))

    assert refused.status_code == 400
    assert refused.json()["code"] == "BOT_CHECK_EXPIRED"


def test_an_unreachable_verifier_allows_the_registration(app_factory):
    """The provider's outage is not the visitor's problem, so it does not become one. What
    bounds the damage is the email layer: the account still cannot publish unverified."""
    app, _ = app_factory(secret="a-secret", outcome=BotCheckOutcome.DEGRADED)

    with TestClient(app) as client:
        created = client.post("/api/v1/auth/register", json=body(turnstile_token="a-token"))

    assert created.status_code == 201


@pytest.mark.parametrize(
    "outcome",
    [BotCheckOutcome.REJECTED, BotCheckOutcome.DUPLICATE],
)
def test_a_refused_registration_leaves_no_account_behind(app_factory, outcome):
    """The gate has to run before the account exists, not after."""
    app, _ = app_factory(secret="a-secret", outcome=outcome)

    with TestClient(app) as client:
        client.post("/api/v1/auth/register", json=body(turnstile_token="a-token"))
        # The handle is still free, so the second attempt gets past a duplicate check rather
        # than being refused for a reason that hides the real one.
        login = client.post("/api/v1/auth/login", json={"handle": "writer", "password": "a-long-enough-password"})

    assert login.status_code in (401, 400), login.text


def test_a_missing_token_is_refused_when_the_gate_is_on(app_factory):
    app, seen = app_factory(secret="a-secret", outcome=BotCheckOutcome.REJECTED)

    with TestClient(app) as client:
        refused = client.post("/api/v1/auth/register", json=body())

    assert refused.status_code == 400
    # The verifier still ran: the outcome, not the shape of the request, decides.
    assert seen[0]["token"] is None


# --- ordering between the two guards ------------------------------------------------------


def test_the_throttle_runs_before_the_bot_check(app_factory):
    """A request that is already refused must not spend a Turnstile verification: they are
    metered by Cloudflare, and spending one on a request we were never going to serve is waste
    an attacker controls."""
    app, seen = app_factory(secret="a-secret")

    with TestClient(app) as client:
        for _ in range(10):
            client.post("/api/v1/auth/register", json=body(turnstile_token="a-token"))
        seen.clear()
        refused = client.post("/api/v1/auth/register", json=body(turnstile_token="a-token"))

    assert refused.status_code == 429
    assert seen == []


def test_the_gate_runs_before_the_duplicate_check(app_factory):
    """A taken handle is not revealed until the bot check passes, so the endpoint cannot be
    used to enumerate handles. The cost is that a duplicate burns one token, which is the
    trade this ordering buys on purpose."""
    app, seen = app_factory(secret="a-secret")

    with TestClient(app) as client:
        assert client.post("/api/v1/auth/register", json=body(turnstile_token="first")).status_code == 201
        seen.clear()
        second = client.post("/api/v1/auth/register", json=body(turnstile_token="second"))

    assert second.status_code == 409
    assert seen[0]["token"] == "second"


# --- request and response boundaries ------------------------------------------------------


def test_an_overlong_token_never_reaches_the_verifier(app_factory):
    app, seen = app_factory(secret="a-secret")

    with TestClient(app) as client:
        refused = client.post("/api/v1/auth/register", json=body(turnstile_token="x" * 4097))

    assert refused.status_code == 422
    assert seen == []


def test_a_token_at_the_length_limit_is_accepted_by_the_schema(app_factory):
    app, seen = app_factory(secret="a-secret")

    with TestClient(app) as client:
        created = client.post("/api/v1/auth/register", json=body(turnstile_token="x" * 4096))

    assert created.status_code == 201
    assert len(seen[0]["token"]) == 4096


def test_a_token_is_ignored_when_the_gate_is_off(app_factory):
    """Otherwise an old client sending one would break on a deployment that has no secret."""
    app, seen = app_factory(secret="")

    with TestClient(app) as client:
        created = client.post("/api/v1/auth/register", json=body(turnstile_token="whatever"))

    assert created.status_code == 201
    assert seen == []


def test_an_error_without_a_code_does_not_gain_one(app_factory):
    """`code` is additive: a client that ignores it must be unaffected by its arrival."""
    app, _ = app_factory(secret="")

    with TestClient(app) as client:
        created = client.post("/api/v1/auth/register", json=body())
        conflict = client.post("/api/v1/auth/register", json=body())

    assert created.status_code == 201
    assert conflict.status_code == 409
    assert "code" not in conflict.json()
    assert conflict.json()["detail"]
