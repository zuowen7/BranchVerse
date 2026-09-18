"""Application failures, mapped to HTTP once at the application boundary."""


class BusinessError(Exception):
    status_code = 400

    def __init__(self, message: str = "", *, headers: dict[str, str] | None = None, code: str | None = None) -> None:
        super().__init__(message)
        self.headers = headers or {}
        # Optional and additive: the frontend branches on this rather than on displayed prose,
        # which is how translations break behaviour.
        self.code = code


class NotFound(BusinessError):
    status_code = 404


class Unauthorized(BusinessError):
    status_code = 401


class Forbidden(BusinessError):
    status_code = 403


class Conflict(BusinessError):
    status_code = 409


class InvalidOperation(BusinessError):
    status_code = 400


class TooManyRequests(BusinessError):
    status_code = 429


class Unavailable(BusinessError):
    """A dependency we refuse to proceed without, not the caller's fault."""

    status_code = 503
