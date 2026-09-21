from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Request, Response, status

from ..botcheck import BotCheckOutcome
from ..client_ip import resolve_client_ip
from ..errors import InvalidOperation, TooManyRequests
from ..schemas import BotCheckIn, LoginIn, RegisterIn, RequestPasswordResetIn, RequestVerifyTokenIn, ResetPasswordIn, UserOut, VerifyTokenIn
from ..services.auth import SESSION_DAYS
from ..services.capabilities import account_state_for, capabilities_for
from ..services.creator import CreatorService
from .dependencies import current_user

router = APIRouter(prefix="/api/v1/auth", tags=["accounts"])


def _enforce_rate_limit(request: Request, action: str) -> None:
    """Spend one unit of the caller's budget for this action, or refuse.

    Runs before any password work, so a throttled request never reaches Argon2. See
    docs/security-hardening.md for why every attempt counts, not only failures.

    The verification flow calls this under its own action names, so neither a resend nor a
    verification attempt can be used to reset the login or register budget.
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


logger = logging.getLogger(__name__)


def _enforce_no_filling_of_the_hidden_field(request: Request, payload: RegisterIn) -> None:
    """Refuse a registration that filled in a field no person can see.

    The field is named and labelled like a plausible one so that a script filling every input
    in the form fills this too. The name matters: bots that target registration forms look for
    `website`, `url` and `company`, and a field called `honeypot` or `trap` is a field they
    have been told to skip.

    This runs before the provider check on purpose. A submission whose fields give it away
    should not spend a verification: they are metered by the provider, and burning one on a
    request we would never serve is waste an attacker controls.

    Silent to the caller: the refusal is worded and coded exactly like a failed provider check,
    so a script cannot tell which of its fields gave it away and tune around it. The log is
    where the difference lives, because a honeypot that nobody counts is a honeypot nobody
    knows is working.

    Inert while `BRANCHVERSE_BOT_CHECK=off`, which is how local development and CI register.
    """
    if request.app.state.settings.bot_check == "off":
        return
    if not (payload.company_website or "").strip():
        return
    logger.warning("refused a registration that filled the hidden field (%s)", request.url.path)
    raise InvalidOperation("the bot check failed", code="BOT_CHECK_FAILED")


def _enforce_not_a_bot(request: Request, payload: BotCheckIn | None) -> None:
    """Refuse a registration that cannot be shown to come from a person.

    With BRANCHVERSE_BOT_CHECK=off nothing is asked, which is how local development and CI work
    with no account anywhere. Each refusal gets its own code because the two cases need
    different copy: a spent token is a retry, a failed check is not.
    """
    settings = request.app.state.settings
    if settings.bot_check == "off":
        return

    client = resolve_client_ip(
        request, trust_proxy=settings.trust_proxy, behind_cloudflare=settings.behind_cloudflare
    )
    outcome = request.app.state.bot_check(payload, remote_ip=client)

    if outcome is BotCheckOutcome.VERIFIED:
        return
    if outcome is BotCheckOutcome.DEGRADED:
        # The provider could not be reached, so this is our problem rather than the visitor's,
        # and the registration proceeds. The verifier has already logged it at ERROR, which is
        # the difference between this and the vendor's sample: they allow it and say nothing.
        return
    if outcome is BotCheckOutcome.DUPLICATE:
        raise InvalidOperation("the bot check expired, please try again", code="BOT_CHECK_EXPIRED")
    raise InvalidOperation("the bot check failed", code="BOT_CHECK_FAILED")


def set_session_cookie(request: Request, response: Response, token: str) -> None:
    response.set_cookie(
        "branchverse_session", token, max_age=SESSION_DAYS * 24 * 60 * 60,
        httponly=True, samesite="lax", secure=request.app.state.settings.cookie_secure, path="/",
    )


def _user_out(request: Request, user: dict) -> dict:
    """One shape for every route that returns an account.

    `email_verified_at` is reduced to a boolean here rather than sent: it is an implementation
    detail, and a client that had to compare timestamps would be the one deciding what
    "confirmed" means.

    The state and the capabilities are added for the same reason from the other direction: what
    this account may do is policy, and a client that recomputed it from the two fields above would
    be the one holding the rule - and would be wrong the first time the rule grew a case. See
    app/services/capabilities.py.

    The creator grant is read here, on every response, rather than remembered on the session: it is
    the one capability that can be taken away while an account is signed in, and a session cookie
    that outlived a revocation would keep advertising a door that no longer opens.
    """
    settings = request.app.state.settings
    grant = CreatorService(request.app.state.repository).active_grant(user["id"])
    return {
        **user,
        "email_verified": user.get("email_verified_at") is not None,
        "account_state": account_state_for(user),
        "capabilities": capabilities_for(user, settings, is_creator=grant is not None),
    }


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterIn, request: Request, response: Response) -> dict:
    settings = request.app.state.settings
    _enforce_rate_limit(request, "register")
    # Free, and it runs first: a script that fills every field never reaches the provider, so it
    # never spends a verification the provider meters.
    _enforce_no_filling_of_the_hidden_field(request, payload)
    _enforce_not_a_bot(request, payload.bot_check)
    if settings.require_verified_email and not payload.email:
        # Refused before the account exists. An account that can never be confirmed can never
        # publish, so creating it would hand someone a dead end that looks like a working signup.
        raise InvalidOperation(
            "an email address is required: this deployment asks for a confirmed address before "
            "a route can be published",
            code="REGISTER_EMAIL_REQUIRED",
        )
    user, token = request.app.state.auth.register(payload)
    if user["email"]:
        # Outside the registration transaction on purpose: a mail outage must not roll back a
        # real account. A failed send is logged, and the resend endpoint covers the reader.
        with request.app.state.repository.db.transaction() as conn:
            issued = request.app.state.verification.issue(conn, user["id"], user["email"])
        request.app.state.verification.send(user["email"], issued, context="registration")
    set_session_cookie(request, response, token)
    return _user_out(request, user)


@router.post("/login", response_model=UserOut)
def login(payload: LoginIn, request: Request, response: Response) -> dict:
    _enforce_rate_limit(request, "login")
    user, token = request.app.state.auth.login(payload.identifier, payload.password)
    set_session_cookie(request, response, token)
    return _user_out(request, user)


@router.post("/request-verify-token", status_code=status.HTTP_202_ACCEPTED)
def request_verify_token(payload: RequestVerifyTokenIn, request: Request) -> Response:
    """Send another verification link, and say nothing about who exists here.

    Always 202: whether the address is unknown, already confirmed, or waiting makes no difference
    to the answer, because any difference turns this into a way to ask "does this person have an
    account on this platform?" - a question that should not be answerable by a stranger.

    Throttled under its own action name, because the endpoint makes the server send mail to an
    address a stranger chose; unthrottled it is an email-bombing tool aimed at whoever the
    attacker names.
    """
    _enforce_rate_limit(request, "request-verify-token")
    email = payload.email.strip().lower()
    verification = request.app.state.verification
    with request.app.state.repository.db.transaction() as conn:
        account = request.app.state.repository.accounts.user_for_email(conn, email)
        issued = None
        if account is not None and account["email_verified_at"] is None:
            issued = verification.issue(conn, account["id"], email)
    if issued is not None:
        verification.send(email, issued, context="resend")
    return Response(status_code=status.HTTP_202_ACCEPTED)


@router.post("/request-password-reset", status_code=status.HTTP_202_ACCEPTED)
def request_password_reset(payload: RequestPasswordResetIn, request: Request) -> Response:
    _enforce_rate_limit(request, "request-password-reset")
    email = payload.email.strip().lower()
    result = request.app.state.verification.request_reset(email, ttl_minutes=request.app.state.verification.reset_ttl_minutes)
    if result is not None:
        request.app.state.verification.send_reset(*result)
    return Response(status_code=status.HTTP_202_ACCEPTED)


@router.post("/reset-password", status_code=status.HTTP_204_NO_CONTENT)
def reset_password(payload: ResetPasswordIn, request: Request) -> Response:
    _enforce_rate_limit(request, "reset-password")
    request.app.state.verification.reset_password(payload.token, payload.password)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/verify", response_model=UserOut)
def verify(payload: VerifyTokenIn, request: Request) -> dict:
    _enforce_rate_limit(request, "verify")
    return _user_out(request, request.app.state.verification.verify(payload.token))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, response: Response) -> Response:
    request.app.state.auth.logout(request.cookies.get("branchverse_session"))
    response.delete_cookie("branchverse_session", path="/", httponly=True, samesite="lax", secure=request.app.state.settings.cookie_secure)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get("/me", response_model=UserOut)
def me(request: Request, user: dict = Depends(current_user)) -> dict:
    return _user_out(request, user)
