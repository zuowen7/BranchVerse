from fastapi import APIRouter, Depends, Request, Response, status

from ..schemas import LoginIn, RegisterIn, UserOut
from ..services.auth import SESSION_DAYS
from .dependencies import current_user

router = APIRouter(prefix="/api/v1/auth", tags=["accounts"])


def set_session_cookie(request: Request, response: Response, token: str) -> None:
    response.set_cookie(
        "branchverse_session", token, max_age=SESSION_DAYS * 24 * 60 * 60,
        httponly=True, samesite="lax", secure=request.app.state.settings.cookie_secure, path="/",
    )


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterIn, request: Request, response: Response) -> dict:
    user, token = request.app.state.auth.register(payload)
    set_session_cookie(request, response, token)
    return user


@router.post("/login", response_model=UserOut)
def login(payload: LoginIn, request: Request, response: Response) -> dict:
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
