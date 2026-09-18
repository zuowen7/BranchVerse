from fastapi import APIRouter, Depends, Request, Response, status

from ..client_ip import resolve_client_ip
from ..errors import InvalidOperation, TooManyRequests, Unavailable
from ..schemas import LoginIn, RegisterIn, UserOut
from ..services.auth import SESSION_DAYS
from ..turnstile import TurnstileOutcome
from .dependencies import current_user

router = APIRouter(prefix="/api/v1/auth", tags=["accounts"])


def _enforce_rate_limit(request: Request, action: str) -> None:
    """Spend one unit of the caller's budget for this action, or refuse.

    Runs before any password work, so a throttled request never reaches Argon2. See
    docs/security-hardening.md for why every attempt counts, not only failures.
    """
    settings = request.app.state.settings
    client = resolve_client_ip(
        request, trust_proxy=settings.trust_proxy, behind_cloudflare=settings.behind_cloudflare
    )
    decision = request.app.state.auth_limiter.check(f"{action}:{client}")
    if not decision.allowed:
        raise TooManyRequests(
            "too many attempts, try again later",
            headers={"Retry-After": str(decision.retry_after_seconds)},
        )


def _enforce_not_a_bot(request: Request, token: str | None) -> None:
    """Refuse a registration that cannot be shown to come from a person.

    Skipped when no secret is configured, so local development and CI need no Cloudflare
    account. Each outcome gets its own code because the three cases need different copy: a
    spent token is a retry, an unreachable verifier is our fault, and a refusal is the
    visitor's. See docs/proposals/email-verification.md.
    """
    settings = request.app.state.settings
    if not settings.turnstile_secret:
        return

    client = resolve_client_ip(
        request, trust_proxy=settings.trust_proxy, behind_cloudflare=settings.behind_cloudflare
    )
    outcome = request.app.state.verify_turnstile(token, secret=settings.turnstile_secret, remote_ip=client)

    if outcome is TurnstileOutcome.VERIFIED:
        return
    if outcome is TurnstileOutcome.UNAVAILABLE:
        # Fail closed. Allowing this through would turn a Cloudflare outage into silently
        # disabled bot protection, precisely when someone might be exploiting it.
        raise Unavailable("the bot check could not be completed, try again shortly", code="BOT_CHECK_UNAVAILABLE")
    if outcome is TurnstileOutcome.DUPLICATE:
        raise InvalidOperation("the bot check expired, please try again", code="BOT_CHECK_EXPIRED")
    raise InvalidOperation("the bot check failed", code="BOT_CHECK_FAILED")


def set_session_cookie(request: Request, response: Response, token: str) -> None:
    response.set_cookie(
        "branchverse_session", token, max_age=SESSION_DAYS * 24 * 60 * 60,
        httponly=True, samesite="lax", secure=request.app.state.settings.cookie_secure, path="/",
    )


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterIn, request: Request, response: Response) -> dict:
    _enforce_rate_limit(request, "register")
    _enforce_not_a_bot(request, payload.turnstile_token)
    user, token = request.app.state.auth.register(payload)
    set_session_cookie(request, response, token)
    return user


@router.post("/login", response_model=UserOut)
def login(payload: LoginIn, request: Request, response: Response) -> dict:
    _enforce_rate_limit(request, "login")
    user, token = request.app.state.auth.login(payload.handle, payload.password)
    set_session_cookie(request, response, token)
    return user


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, response: Response) -> Response:
    request.app.state.auth.logout(request.cookies.get("branchverse_session"))
    response.delete_cookie("branchverse_session", path="/", httponly=True, samesite="lax", secure=request.app.state.settings.cookie_secure)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get("/me", response_model=UserOut)
def me(user: dict = Depends(current_user)) -> dict:
    return user
