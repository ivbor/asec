from __future__ import annotations


class ApiError(Exception):
    status: int = 500
    code: str = "internal_error"


class InvalidRequest(ApiError, ValueError):
    status = 400
    code = "invalid_request"


class NotFound(ApiError):
    status = 404
    code = "not_found"


class Conflict(ApiError):
    status = 409
    code = "conflict"


class Unauthorized(ApiError):
    status = 401
    code = "unauthorized"


class Forbidden(ApiError):
    status = 403
    code = "forbidden"
