from fastapi import APIRouter, Depends, Request, Response, status

from ..client_ip import resolve_client_ip
from ..errors import TooManyRequests
from ..schemas import LoginIn, RegisterIn, UserOut
from ..services.auth import SESSION_DAYS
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


def set_session_cookie(request: Request, response: Response, token: str) -> None:
    response.set_cookie(
        "branchverse_session", token, max_age=SESSION_DAYS * 24 * 60 * 60,
        httponly=True, samesite="lax", secure=request.app.state.settings.cookie_secure, path="/",
    )


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterIn, request: Request, response: Response) -> dict:
    _enforce_rate_limit(request, "register")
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
