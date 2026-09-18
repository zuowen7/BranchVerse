"""The bot gate at the route boundary.

The unit tests decide what each Turnstile outcome means; these prove the router acts on that
decision, and in particular that a refused registration leaves no account behind.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.turnstile import TurnstileOutcome

REGISTRATION = {"handle": "writer", "display_name": "Writer", "bio": "", "password": "a-long-enough-password"}


@pytest.fixture
def app_factory(tmp_path, monkeypatch):
    def factory(*, secret="", outcome=TurnstileOutcome.VERIFIED):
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
    app, _ = app_factory(secret="a-secret", outcome=TurnstileOutcome.REJECTED)

    with TestClient(app) as client:
        refused = client.post("/api/v1/auth/register", json=body(turnstile_token="a-token"))

    assert refused.status_code == 400
    assert refused.json()["code"] == "BOT_CHECK_FAILED"


def test_a_spent_token_is_a_400_that_says_retry(app_factory):
    """Distinguishable from a refusal, because a double-submit is not an attack."""
    app, _ = app_factory(secret="a-secret", outcome=TurnstileOutcome.DUPLICATE)

    with TestClient(app) as client:
        refused = client.post("/api/v1/auth/register", json=body(turnstile_token="a-token"))

    assert refused.status_code == 400
    assert refused.json()["code"] == "BOT_CHECK_EXPIRED"


def test_an_unreachable_verifier_refuses_with_503(app_factory):
    """Fail closed: an outage must not become silently disabled bot protection."""
    app, _ = app_factory(secret="a-secret", outcome=TurnstileOutcome.UNAVAILABLE)

    with TestClient(app) as client:
        refused = client.post("/api/v1/auth/register", json=body(turnstile_token="a-token"))

    assert refused.status_code == 503
    assert refused.json()["code"] == "BOT_CHECK_UNAVAILABLE"


@pytest.mark.parametrize(
    "outcome",
    [TurnstileOutcome.REJECTED, TurnstileOutcome.DUPLICATE, TurnstileOutcome.UNAVAILABLE],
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
    app, seen = app_factory(secret="a-secret", outcome=TurnstileOutcome.REJECTED)

    with TestClient(app) as client:
        refused = client.post("/api/v1/auth/register", json=body())

    assert refused.status_code == 400
    # The verifier still ran: the outcome, not the shape of the request, decides.
    assert seen[0]["token"] is None
