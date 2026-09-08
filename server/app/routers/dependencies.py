from fastapi import Depends, Request

from ..errors import Unauthorized


def optional_user(request: Request) -> dict | None:
    return request.app.state.auth.user_for_session(request.cookies.get("branchverse_session"))


def current_user(user: dict | None = Depends(optional_user)) -> dict:
    if user is None:
        raise Unauthorized("login required")
    return user


def viewer_id(user: dict | None) -> str | None:
    return user["id"] if user else None
