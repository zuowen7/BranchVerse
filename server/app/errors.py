"""Application failures, mapped to HTTP once at the application boundary."""


class BusinessError(Exception):
    status_code = 400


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
