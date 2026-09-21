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
    events_rate_limit_attempts: int
    events_rate_limit_window_seconds: int
    trust_proxy: bool
    behind_cloudflare: bool
    # "off" | "turnstile" | "geetest". The switch is explicit rather than inferred from whether
    # a secret happens to be set, so "off" is a decision someone made rather than a credential
    # someone forgot. Local development and CI run "off" and need no account anywhere.
    bot_check: str
    turnstile_secret: str
    geetest_captcha_id: str
    geetest_captcha_key: str
    # Email verification. `require_verified_email` is derived rather than asked for: see
    # load_settings. The mail settings are inert while it is false.
    require_verified_email: bool
    resend_api_key: str
    mail_from: str
    public_url: str
    verify_token_ttl_minutes: int
    reset_token_ttl_minutes: int
    docs_enabled: bool


BOT_CHECK_PROVIDERS = ("off", "turnstile", "geetest")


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
    if settings.bot_check not in BOT_CHECK_PROVIDERS:
        raise ConfigurationError(
            f"BRANCHVERSE_BOT_CHECK must be one of {', '.join(BOT_CHECK_PROVIDERS)}, "
            f"got {settings.bot_check!r}."
        )
    if settings.bot_check == "turnstile" and not settings.turnstile_secret:
        raise ConfigurationError(
            "BRANCHVERSE_BOT_CHECK=turnstile requires BRANCHVERSE_TURNSTILE_SECRET. A gate that "
            "cannot ask the provider anything is not a gate."
        )
    if settings.bot_check == "geetest" and not (settings.geetest_captcha_id and settings.geetest_captcha_key):
        # Half a credential cannot validate anything, and the failure it would otherwise
        # produce - every registration accepted - is silent.
        raise ConfigurationError(
            "BRANCHVERSE_BOT_CHECK=geetest requires both BRANCHVERSE_GEETEST_CAPTCHA_ID and "
            "BRANCHVERSE_GEETEST_CAPTCHA_KEY, and one of them is missing."
        )
    if settings.require_verified_email:
        if settings.cookie_secure and not settings.resend_api_key:
            # The rule is about an HTTPS deployment, where a real audience arrives: with no key
            # the console mailer prints links to a log nobody is reading, so registration would
            # succeed, no mail would arrive, and every account would be permanently unable to
            # publish. A plain-HTTP deployment that asks for verification explicitly is a
            # deliberate local or reverse-proxied setup, and printing the link is what it wants.
            raise ConfigurationError(
                "email verification is required in this deployment (BRANCHVERSE_COOKIE_SECURE=1) "
                "but BRANCHVERSE_RESEND_API_KEY is unset, so no verification mail could ever "
                "arrive and no new account could ever publish a route. Set the key, or set "
                "BRANCHVERSE_REQUIRE_VERIFIED_EMAIL=0 to accept accounts before they are verified."
            )
        if settings.resend_api_key and not settings.mail_from:
            raise ConfigurationError(
                "BRANCHVERSE_MAIL_FROM must be the address verification mail is sent from; the "
                "provider rejects a message without one."
            )
        if not settings.public_url.startswith(("http://", "https://")):
            raise ConfigurationError(
                f"BRANCHVERSE_PUBLIC_URL must be an absolute http(s) origin for verification "
                f"links to work, got {settings.public_url!r}."
            )
        if settings.verify_token_ttl_minutes < 1:
            raise ConfigurationError(
                f"BRANCHVERSE_VERIFY_TOKEN_TTL_MINUTES must be at least 1, got "
                f"{settings.verify_token_ttl_minutes}."
            )
    if settings.reset_token_ttl_minutes < 1:
        raise ConfigurationError(
            f"BRANCHVERSE_RESET_TOKEN_TTL_MINUTES must be at least 1, got {settings.reset_token_ttl_minutes}."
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
        # Generous for a reader moving through nodes (each visit reports one event, an ending
        # two), immediate for a loop inflating plays or filling the events table. Anonymous
        # endpoint, so the key is the client address rather than an account.
        events_rate_limit_attempts=_env_int("BRANCHVERSE_EVENTS_RATE_LIMIT_ATTEMPTS", 60),
        events_rate_limit_window_seconds=_env_int("BRANCHVERSE_EVENTS_RATE_LIMIT_WINDOW_SECONDS", 60),
        trust_proxy=_env_flag("BRANCHVERSE_TRUST_PROXY", default=False),
        behind_cloudflare=_env_flag("BRANCHVERSE_BEHIND_CLOUDFLARE", default=False),
        bot_check=os.getenv("BRANCHVERSE_BOT_CHECK", "off").strip().lower(),
        turnstile_secret=os.getenv("BRANCHVERSE_TURNSTILE_SECRET", "").strip(),
        geetest_captcha_id=os.getenv("BRANCHVERSE_GEETEST_CAPTCHA_ID", "").strip(),
        geetest_captcha_key=os.getenv("BRANCHVERSE_GEETEST_CAPTCHA_KEY", "").strip(),
        require_verified_email=_require_verified_email(),
        resend_api_key=os.getenv("BRANCHVERSE_RESEND_API_KEY", "").strip(),
        mail_from=os.getenv("BRANCHVERSE_MAIL_FROM", "").strip(),
        public_url=os.getenv("BRANCHVERSE_PUBLIC_URL", "http://127.0.0.1:5173").strip(),
        verify_token_ttl_minutes=_env_int("BRANCHVERSE_VERIFY_TOKEN_TTL_MINUTES", 24 * 60),
        reset_token_ttl_minutes=_env_int("BRANCHVERSE_RESET_TOKEN_TTL_MINUTES", 30),
        docs_enabled=_env_flag("BRANCHVERSE_DOCS_ENABLED", default=True),
    )
    validate_settings(settings)
    return settings


def _require_verified_email() -> bool:
    """Whether publishing waits for a confirmed address.

    On by default wherever the deployment is already serious enough to have HTTPS, and off
    locally, so a fresh clone can register and publish with no mail account - which is the same
    rule BRANCHVERSE_BOT_CHECK=off follows. It can be overridden either way, because the honest
    answer to "is a confirmed address worth it yet" depends on how much the platform is being
    spammed, and that is not a fact this file can know.
    """
    secure = _env_flag("BRANCHVERSE_COOKIE_SECURE", default=False)
    return _env_flag("BRANCHVERSE_REQUIRE_VERIFIED_EMAIL", default=secure)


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
