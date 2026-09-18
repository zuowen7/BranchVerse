from __future__ import annotations

import pytest

from app.config import DEV_SESSION_SECRET, ConfigurationError, load_settings

_MANAGED = (
    "BRANCHVERSE_SESSION_SECRET",
    "BRANCHVERSE_COOKIE_SECURE",
    "BRANCHVERSE_CORS_ORIGINS",
    "BRANCHVERSE_AUTH_RATE_LIMIT_ATTEMPTS",
    "BRANCHVERSE_AUTH_RATE_LIMIT_WINDOW_SECONDS",
    "BRANCHVERSE_TRUST_PROXY",
    "BRANCHVERSE_DOCS_ENABLED",
    "BRANCHVERSE_REQUIRE_VERIFIED_EMAIL",
    "BRANCHVERSE_RESEND_API_KEY",
    "BRANCHVERSE_MAIL_FROM",
    "BRANCHVERSE_PUBLIC_URL",
)


def _unset(monkeypatch) -> None:
    for name in _MANAGED:
        monkeypatch.delenv(name, raising=False)


def _https(monkeypatch) -> None:
    monkeypatch.setenv("BRANCHVERSE_COOKIE_SECURE", "1")
    monkeypatch.setenv("BRANCHVERSE_SESSION_SECRET", "a-long-random-production-secret")
    # An HTTPS deployment must also give up the public API documentation.
    monkeypatch.setenv("BRANCHVERSE_DOCS_ENABLED", "0")
    # And it has to be able to send the verification mail, because publishing waits for it.
    monkeypatch.setenv("BRANCHVERSE_RESEND_API_KEY", "re-a-key")
    monkeypatch.setenv("BRANCHVERSE_MAIL_FROM", "BranchVerse <hello@stories.example.com>")
    monkeypatch.setenv("BRANCHVERSE_PUBLIC_URL", "https://stories.example.com")


def test_https_with_the_placeholder_secret_is_rejected(monkeypatch):
    _unset(monkeypatch)
    monkeypatch.setenv("BRANCHVERSE_COOKIE_SECURE", "1")

    with pytest.raises(ConfigurationError, match="SESSION_SECRET"):
        load_settings()


def test_http_with_the_placeholder_secret_stays_usable_locally(monkeypatch):
    _unset(monkeypatch)
    monkeypatch.setenv("BRANCHVERSE_COOKIE_SECURE", "0")

    assert load_settings().session_secret == DEV_SESSION_SECRET


def test_a_fully_configured_https_deployment_is_accepted(monkeypatch):
    _unset(monkeypatch)
    _https(monkeypatch)

    settings = load_settings()

    assert settings.session_secret == "a-long-random-production-secret"
    assert settings.cookie_secure is True
    assert settings.docs_enabled is False
    # HTTPS means a real audience, so publishing waits for a confirmed address unless someone
    # deliberately turns that off.
    assert settings.require_verified_email is True


def test_https_with_public_documentation_is_rejected(monkeypatch):
    _unset(monkeypatch)
    _https(monkeypatch)
    monkeypatch.setenv("BRANCHVERSE_DOCS_ENABLED", "1")

    with pytest.raises(ConfigurationError, match="DOCS_ENABLED"):
        load_settings()


def test_wildcard_cors_origin_is_rejected(monkeypatch):
    _unset(monkeypatch)
    monkeypatch.setenv("BRANCHVERSE_CORS_ORIGINS", "*")

    with pytest.raises(ConfigurationError, match="CORS"):
        load_settings()


def test_explicit_cors_origins_are_accepted(monkeypatch):
    _unset(monkeypatch)
    monkeypatch.setenv("BRANCHVERSE_CORS_ORIGINS", "https://stories.example.com")

    assert load_settings().cors_origins == ("https://stories.example.com",)


def test_a_negative_attempt_budget_is_rejected(monkeypatch):
    _unset(monkeypatch)
    monkeypatch.setenv("BRANCHVERSE_AUTH_RATE_LIMIT_ATTEMPTS", "-1")

    with pytest.raises(ConfigurationError, match="ATTEMPTS"):
        load_settings()


def test_a_non_numeric_budget_is_rejected(monkeypatch):
    _unset(monkeypatch)
    monkeypatch.setenv("BRANCHVERSE_AUTH_RATE_LIMIT_ATTEMPTS", "ten")

    with pytest.raises(ConfigurationError, match="ATTEMPTS"):
        load_settings()


def test_a_zero_length_window_is_rejected_while_throttling_is_on(monkeypatch):
    _unset(monkeypatch)
    monkeypatch.setenv("BRANCHVERSE_AUTH_RATE_LIMIT_WINDOW_SECONDS", "0")

    with pytest.raises(ConfigurationError, match="WINDOW_SECONDS"):
        load_settings()


def test_throttling_can_be_disabled_entirely_for_local_work(monkeypatch):
    _unset(monkeypatch)
    monkeypatch.setenv("BRANCHVERSE_AUTH_RATE_LIMIT_ATTEMPTS", "0")
    monkeypatch.setenv("BRANCHVERSE_AUTH_RATE_LIMIT_WINDOW_SECONDS", "0")

    settings = load_settings()

    assert settings.auth_rate_limit_attempts == 0
    assert settings.auth_rate_limit_window_seconds == 0


def test_defaults_match_the_documented_contract(monkeypatch):
    _unset(monkeypatch)

    settings = load_settings()

    assert settings.auth_rate_limit_attempts == 10
    assert settings.auth_rate_limit_window_seconds == 60
    assert settings.trust_proxy is False
    assert settings.docs_enabled is True


@pytest.mark.parametrize("value", ["1", "true", "TRUE", "yes", "Yes"])
def test_affirmative_boolean_spellings_are_accepted(monkeypatch, value):
    _unset(monkeypatch)
    monkeypatch.setenv("BRANCHVERSE_TRUST_PROXY", value)

    assert load_settings().trust_proxy is True


@pytest.mark.parametrize("value", ["0", "false", "no", "off", ""])
def test_anything_else_means_false(monkeypatch, value):
    _unset(monkeypatch)
    monkeypatch.setenv("BRANCHVERSE_TRUST_PROXY", value)
    monkeypatch.setenv("BRANCHVERSE_DOCS_ENABLED", value)

    settings = load_settings()

    assert settings.trust_proxy is False
    assert settings.docs_enabled is False
