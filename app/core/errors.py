"""Typed application errors mapped to HTTP codes by the API layer."""

from __future__ import annotations


class AppError(Exception):
    status = 500
    code = "internal_error"

    def __init__(self, message: str = "Something went wrong.", *, code: str | None = None, status: int | None = None):
        super().__init__(message)
        self.message = message
        if code:
            self.code = code
        if status:
            self.status = status


class InvalidRequest(AppError):
    status = 400
    code = "invalid_request"


class PIIError(AppError):
    status = 422
    code = "pii_detected"


class IndexUnavailable(AppError):
    status = 503
    code = "index_unavailable"


class UpstreamError(AppError):
    status = 502
    code = "upstream_unavailable"


class RateLimited(AppError):
    status = 429
    code = "rate_limited"
