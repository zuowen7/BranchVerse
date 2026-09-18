"""The bot gate at the route boundary, for both providers.

The unit tests decide what each outcome means; these prove the router acts on that decision,
that the configured provider is the one that gets called, and that a refused registration
leaves no account behind.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.botcheck import BotCheckOutcome
from app.config import ConfigurationError
from app.main import create_app

REGISTRATION = {"handle": "writer", "display_name": "Writer", "bio": "", "password": "a-long-enough-password"}

GEETEST_FIELDS = {
    "lot_number": "a1b2c3d4e5",
    "captcha_output": "output-blob",
    "pass_token": "token-blob",
    "gen_time": "1726000000",
}


@pytest.fixture
def app_factory(tmp_path, monkeypatch):
    def factory(*, provider="turnstile", outcome=BotCheckOutcome.VERIFIED, **env):
        monkeypatch.setenv("BRANCHVERSE_COOKIE_SECURE", "0")
        monkeypatch.setenv("BRANCHVERSE_SESSION_SECRET", "bot-gate-test-secret")
        monkeypatch.setenv("BRANCHVERSE_BOT_CHECK", provider)
        monkeypatch.setenv("BRANCHVERSE_TURNSTILE_SECRET", "a-secret" if provider == "turnstile" else "")
        monkeypatch.setenv("BRANCHVERSE_GEETEST_CAPTCHA_ID", "an-id" if provider == "geetest" else "")
        monkeypatch.setenv("BRANCHVERSE_GEETEST_CAPTCHA_KEY", "a-key" if provider == "geetest" else "")
        for name, value in env.items():
            monkeypatch.setenv(name, value)
        app = create_app(tmp_path / "bot.db", seed=False)
        seen: list[dict] = []

        def fake_bot_check(payload, *, remote_ip=None):
            seen.append({"payload": payload, "remote_ip": remote_ip})
            return outcome

        app.state.bot_check = fake_bot_check
        return app, seen

    return factory


def body(**extra):
    return {**REGISTRATION, **extra}


def test_an_off_provider_asks_nothing(app_factory):
    """Local development and CI have no account anywhere and must still register."""
    app, seen = app_factory(provider="off")

    with TestClient(app) as client:
        created = client.post("/api/v1/auth/register", json=body())

    assert created.status_code == 201
    assert seen == []


def test_a_verified_turnstile_token_registers(app_factory):
    app, seen = app_factory(provider="turnstile")

    with TestClient(app) as client:
        created = client.post("/api/v1/auth/register", json=body(bot_check={"token": "a-token"}))

    assert created.status_code == 201
    assert seen[0]["payload"].token == "a-token"


def test_a_verified_geetest_answer_registers_and_forwards_all_four_fields(app_factory):
    app, seen = app_factory(provider="geetest")

    with TestClient(app) as client:
        created = client.post("/api/v1/auth/register", json=body(bot_check=GEETEST_FIELDS))

    assert created.status_code == 201
    forwarded = seen[0]["payload"]
    assert (forwarded.lot_number, forwarded.captcha_output) == ("a1b2c3d4e5", "output-blob")
    assert (forwarded.pass_token, forwarded.gen_time) == ("token-blob", "1726000000")


def test_the_visitor_address_reaches_the_verifier(app_factory):
    app, seen = app_factory(provider="turnstile")

    with TestClient(app) as client:
        client.post("/api/v1/auth/register", json=body(bot_check={"token": "a-token"}))

    assert seen[0]["remote_ip"] not in (None, "")


def test_a_refusal_is_a_400_with_its_own_code(app_factory):
    app, _ = app_factory(outcome=BotCheckOutcome.REJECTED)

    with TestClient(app) as client:
        refused = client.post("/api/v1/auth/register", json=body(bot_check={"token": "a-token"}))

    assert refused.status_code == 400
    assert refused.json()["code"] == "BOT_CHECK_FAILED"


def test_a_spent_token_is_a_400_that_says_retry(app_factory):
    """Distinguishable from a refusal, because a double-submit is not an attack."""
    app, _ = app_factory(outcome=BotCheckOutcome.DUPLICATE)

    with TestClient(app) as client:
        refused = client.post("/api/v1/auth/register", json=body(bot_check={"token": "a-token"}))

    assert refused.status_code == 400
    assert refused.json()["code"] == "BOT_CHECK_EXPIRED"


def test_a_provider_that_cannot_be_reached_allows_the_registration(app_factory):
    """The provider's outage is not the visitor's problem, so it does not become one. What
    bounds the damage is the email layer: the account still cannot publish unverified."""
    app, _ = app_factory(outcome=BotCheckOutcome.DEGRADED)

    with TestClient(app) as client:
        created = client.post("/api/v1/auth/register", json=body(bot_check={"token": "a-token"}))

    assert created.status_code == 201


@pytest.mark.parametrize("outcome", [BotCheckOutcome.REJECTED, BotCheckOutcome.DUPLICATE])
def test_a_refused_registration_leaves_no_account_behind(app_factory, outcome):
    """The gate has to run before the account exists, not after."""
    app, _ = app_factory(outcome=outcome)

    with TestClient(app) as client:
        client.post("/api/v1/auth/register", json=body(bot_check={"token": "a-token"}))
        login = client.post("/api/v1/auth/login", json={"identifier": "writer", "password": "a-long-enough-password"})

    assert login.status_code in (401, 400), login.text


# --- ordering between the two guards ------------------------------------------------------


def test_the_throttle_runs_before_the_bot_check(app_factory):
    """A request that is already refused must not spend a verification: they are metered by the
    provider, and burning one on a request we would never serve is waste an attacker controls."""
    app, seen = app_factory()

    with TestClient(app) as client:
        for _ in range(10):
            client.post("/api/v1/auth/register", json=body(bot_check={"token": "a-token"}))
        seen.clear()
        refused = client.post("/api/v1/auth/register", json=body(bot_check={"token": "a-token"}))

    assert refused.status_code == 429
    assert seen == []


def test_the_gate_runs_before_the_duplicate_check(app_factory):
    """A taken handle is not revealed until the bot check passes, so the endpoint cannot be used
    to enumerate handles. The cost is that a duplicate burns one verification, which is the
    trade this ordering buys on purpose."""
    app, seen = app_factory()

    with TestClient(app) as client:
        assert client.post("/api/v1/auth/register", json=body(bot_check={"token": "first"})).status_code == 201
        seen.clear()
        second = client.post("/api/v1/auth/register", json=body(bot_check={"token": "second"}))

    assert second.status_code == 409
    assert seen[0]["payload"].token == "second"


# --- request and response boundaries ------------------------------------------------------


def test_an_overlong_token_never_reaches_the_verifier(app_factory):
    app, seen = app_factory()

    with TestClient(app) as client:
        refused = client.post("/api/v1/auth/register", json=body(bot_check={"token": "x" * 4097}))

    assert refused.status_code == 422
    assert seen == []


def test_a_missing_bot_check_object_is_refused_when_the_gate_is_on(app_factory):
    app, seen = app_factory(outcome=BotCheckOutcome.REJECTED)

    with TestClient(app) as client:
        refused = client.post("/api/v1/auth/register", json=body())

    assert refused.status_code == 400
    # The verifier still ran: the outcome decides, not the shape of the request.
    assert seen[0]["payload"] is None


def test_a_token_is_ignored_when_the_provider_is_off(app_factory):
    """Otherwise an old client sending one would break on a deployment with no provider."""
    app, seen = app_factory(provider="off")

    with TestClient(app) as client:
        created = client.post("/api/v1/auth/register", json=body(bot_check={"token": "whatever"}))

    assert created.status_code == 201
    assert seen == []


def test_only_the_documented_errors_carry_a_code(app_factory):
    """`code` is additive: a client that ignores it must be unaffected by its arrival.

    The duplicate-handle refusal has one because the frontend branches on it rather than on
    displayed prose; an error with nothing to branch on still has none.
    """
    app, _ = app_factory(provider="off")

    with TestClient(app) as client:
        created = client.post("/api/v1/auth/register", json=body())
        conflict = client.post("/api/v1/auth/register", json=body())
        invalid = client.post("/api/v1/auth/register", json={**body(), "password": "short"})

    assert created.status_code == 201
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "REGISTER_HANDLE_TAKEN"
    assert conflict.json()["detail"]
    assert invalid.status_code == 422
    assert "code" not in invalid.json()


# --- the hidden field ------------------------------------------------------------------------


def test_a_registration_that_fills_the_hidden_field_is_refused(app_factory):
    """A field no person can see, filled in, is the cheapest bot signal there is."""
    app, _ = app_factory(provider="turnstile")

    with TestClient(app) as client:
        refused = client.post("/api/v1/auth/register", json=body(company_website="https://spam.example.com", bot_check={"token": "a-token"}))

    assert refused.status_code == 400
    assert refused.json()["code"] == "BOT_CHECK_FAILED"


def test_the_hidden_field_does_not_spend_a_verification(app_factory):
    """They are metered by the provider, and a request we would never serve must not burn one."""
    app, seen = app_factory(provider="turnstile")

    with TestClient(app) as client:
        client.post("/api/v1/auth/register", json=body(company_website="x", bot_check={"token": "a-token"}))

    assert seen == []


def test_an_empty_hidden_field_is_what_a_person_sends(app_factory):
    """The field is in the form, so an empty string and an absent key both have to be accepted."""
    app, _ = app_factory(provider="turnstile")

    with TestClient(app) as client:
        for index, empty in enumerate(["", "   ", None]):
            created = client.post("/api/v1/auth/register", json=body(handle=f"reader{index}", company_website=empty, bot_check={"token": "a-token"}))
            assert created.status_code == 201, created.text


def test_the_hidden_field_is_ignored_when_the_provider_is_off(app_factory):
    """Local development and CI post whatever the form holds, and must keep working."""
    app, _ = app_factory(provider="off")

    with TestClient(app) as client:
        created = client.post("/api/v1/auth/register", json=body(company_website="https://spam.example.com"))

    assert created.status_code == 201


def test_the_refusal_does_not_say_which_field_gave_it_away(app_factory):
    """A script must not be able to tell, or it tunes around the field in one retry."""
    app, _ = app_factory(provider="turnstile", outcome=BotCheckOutcome.REJECTED)

    with TestClient(app) as client:
        trapped = client.post("/api/v1/auth/register", json=body(company_website="x", bot_check={"token": "a-token"}))
        refused = client.post("/api/v1/auth/register", json=body(bot_check={"token": "a-token"}))

    assert trapped.json() == refused.json()


def test_a_trapped_registration_leaves_no_account_behind(app_factory):
    app, _ = app_factory(provider="turnstile")

    with TestClient(app) as client:
        client.post("/api/v1/auth/register", json=body(company_website="x", bot_check={"token": "a-token"}))
        login = client.post("/api/v1/auth/login", json={"identifier": "writer", "password": "a-long-enough-password"})

    assert login.status_code == 401


# --- configuration boundaries -------------------------------------------------------------


@pytest.mark.parametrize("blank", ["BRANCHVERSE_GEETEST_CAPTCHA_ID", "BRANCHVERSE_GEETEST_CAPTCHA_KEY"])
def test_half_a_geetest_credential_refuses_to_start(tmp_path, monkeypatch, blank):
    """A gate that cannot ask would accept everyone, and it would do so silently."""
    monkeypatch.setenv("BRANCHVERSE_BOT_CHECK", "geetest")
    monkeypatch.setenv("BRANCHVERSE_GEETEST_CAPTCHA_ID", "an-id")
    monkeypatch.setenv("BRANCHVERSE_GEETEST_CAPTCHA_KEY", "a-key")
    monkeypatch.setenv(blank, "")

    with pytest.raises(ConfigurationError):
        create_app(tmp_path / "config.db", seed=False)


def test_an_unknown_provider_refuses_to_start(tmp_path, monkeypatch):
    """A typo must not quietly become "off"."""
    monkeypatch.setenv("BRANCHVERSE_BOT_CHECK", "geetestt")

    with pytest.raises(ConfigurationError):
        create_app(tmp_path / "typo.db", seed=False)


def test_turnstile_without_its_secret_refuses_to_start(tmp_path, monkeypatch):
    monkeypatch.setenv("BRANCHVERSE_BOT_CHECK", "turnstile")
    monkeypatch.setenv("BRANCHVERSE_TURNSTILE_SECRET", "")

    with pytest.raises(ConfigurationError):
        create_app(tmp_path / "nosecret.db", seed=False)
