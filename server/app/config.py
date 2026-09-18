from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

DEV_SESSION_SECRET = "branchverse-dev-session-secret-change-me"


class ConfigurationError(RuntimeError):
    """Raised at startup when the environment would produce an unsafe deployment."""


@dataclass(frozen=True)
class Settings:
    database_path: Path
    cors_origins: tuple[str, ...]
    seed_demo: bool
    session_secret: str
    cookie_secure: bool
    auth_rate_limit_attempts: int
    auth_rate_limit_window_seconds: int
    publish_rate_limit_attempts: int
    publish_rate_limit_window_seconds: int
    trust_proxy: bool
    behind_cloudflare: bool
    # Empty means bot verification is skipped, so local development and CI need no Cloudflare
    # account. Unlike the mailer there is deliberately no startup refusal when it is missing on
    # an HTTPS deployment: the shipped image sets COOKIE_SECURE=1, so refusing would make the
    # image undeployable without extra configuration and would fail CI's container smoke test.
    # The cost of forgetting it is an unprotected site, not a broken one; the deploy checklist
    # carries it instead.
    turnstile_secret: str
    docs_enabled: bool


def _check_throttle(attempts_var: str, window_var: str, attempts: int, window_seconds: int) -> None:
    """Both throttles share one rule, so a new one cannot arrive half-validated."""
    if attempts < 0:
        raise ConfigurationError(
            f"{attempts_var} must be 0 (throttling disabled) or a positive number of attempts, "
            f"got {attempts}."
        )
    if attempts > 0 and window_seconds < 1:
        raise ConfigurationError(
            f"{window_var} must be at least 1 while throttling is enabled, "
            f"got {window_seconds}."
        )


def validate_settings(settings: Settings) -> None:
    """Refuse to start on configurations that are unsafe but easy to reach.

    Every rule below is documented elsewhere, and documentation alone stops nobody.
    Failing at startup turns "remember to change this" into a guarantee.
    """
    if settings.cookie_secure and settings.session_secret == DEV_SESSION_SECRET:
        raise ConfigurationError(
            "BRANCHVERSE_SESSION_SECRET is still the built-in development placeholder while "
            "BRANCHVERSE_COOKIE_SECURE=1. Serving over HTTPS with a publicly known signing "
            "key lets anyone forge a session. Generate one with: "
            "python -c \"import secrets; print(secrets.token_urlsafe(48))\""
        )
    if settings.cookie_secure and settings.docs_enabled:
        raise ConfigurationError(
            "BRANCHVERSE_DOCS_ENABLED must be 0 on an HTTPS deployment "
            "(BRANCHVERSE_COOKIE_SECURE=1). Public Swagger, ReDoc and OpenAPI hand the "
            "complete API surface to scanners. Set BRANCHVERSE_DOCS_ENABLED=0."
        )
    if "*" in settings.cors_origins:
        raise ConfigurationError(
            "BRANCHVERSE_CORS_ORIGINS must not contain '*' because credentialed requests are "
            "enabled. A wildcard with credentials lets any site issue authenticated requests. "
            "List the exact origins instead."
        )
    _check_throttle(
        "BRANCHVERSE_AUTH_RATE_LIMIT_ATTEMPTS",
        "BRANCHVERSE_AUTH_RATE_LIMIT_WINDOW_SECONDS",
        settings.auth_rate_limit_attempts,
        settings.auth_rate_limit_window_seconds,
    )
    _check_throttle(
        "BRANCHVERSE_PUBLISH_RATE_LIMIT_ATTEMPTS",
        "BRANCHVERSE_PUBLISH_RATE_LIMIT_WINDOW_SECONDS",
        settings.publish_rate_limit_attempts,
        settings.publish_rate_limit_window_seconds,
    )
    if settings.behind_cloudflare and not settings.trust_proxy:
        raise ConfigurationError(
            "BRANCHVERSE_BEHIND_CLOUDFLARE=1 requires BRANCHVERSE_TRUST_PROXY=1. Cloudflare is "
            "a proxy: with trust_proxy off, a request that arrives without CF-Connecting-IP "
            "falls back to the socket peer, which is the platform's edge rather than the "
            "visitor, and every visitor then shares one throttle budget."
        )


def load_settings() -> Settings:
    default_db = Path(__file__).resolve().parents[1] / "data" / "branchverse.db"
    database_path = Path(os.getenv("BRANCHVERSE_DB_PATH", str(default_db))).expanduser().resolve()
    settings = Settings(
        database_path=database_path,
        cors_origins=_env_origins(),
        seed_demo=_env_flag("BRANCHVERSE_SEED_DEMO", default=True),
        session_secret=os.getenv("BRANCHVERSE_SESSION_SECRET", DEV_SESSION_SECRET),
        cookie_secure=_env_flag("BRANCHVERSE_COOKIE_SECURE", default=False),
        auth_rate_limit_attempts=_env_int("BRANCHVERSE_AUTH_RATE_LIMIT_ATTEMPTS", 10),
        auth_rate_limit_window_seconds=_env_int("BRANCHVERSE_AUTH_RATE_LIMIT_WINDOW_SECONDS", 60),
        # Generous for a person writing (4 a minute sustained), immediate for a loop.
        publish_rate_limit_attempts=_env_int("BRANCHVERSE_PUBLISH_RATE_LIMIT_ATTEMPTS", 20),
        publish_rate_limit_window_seconds=_env_int("BRANCHVERSE_PUBLISH_RATE_LIMIT_WINDOW_SECONDS", 300),
        trust_proxy=_env_flag("BRANCHVERSE_TRUST_PROXY", default=False),
        behind_cloudflare=_env_flag("BRANCHVERSE_BEHIND_CLOUDFLARE", default=False),
        turnstile_secret=os.getenv("BRANCHVERSE_TURNSTILE_SECRET", "").strip(),
        docs_enabled=_env_flag("BRANCHVERSE_DOCS_ENABLED", default=True),
    )
    validate_settings(settings)
    return settings


def _env_origins() -> tuple[str, ...]:
    raw = os.getenv("BRANCHVERSE_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
    return tuple(item.strip() for item in raw.split(",") if item.strip())


def _env_flag(name: str, *, default: bool) -> bool:
    return os.getenv(name, "1" if default else "0").lower() in {"1", "true", "yes"}


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw.strip())
    except ValueError as exc:
        raise ConfigurationError(f"{name} must be an integer, got {raw!r}.") from exc
