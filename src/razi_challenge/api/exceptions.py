"""Exception hierarchy for the Razi API client."""

from __future__ import annotations

from typing import Any


class APIError(Exception):
    """Base for all API-level errors."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        body: Any = None,
        request_id: str | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.body = body
        self.request_id = request_id

    def __str__(self) -> str:
        parts = [self.message]
        if self.status_code is not None:
            parts.append(f"(HTTP {self.status_code})")
        if self.request_id:
            parts.append(f"[request_id={self.request_id}]")
        return " ".join(parts)


class AuthError(APIError):
    """401: bad credentials or expired/invalid token."""


class ValidationError(APIError):
    """400 or 422: request body failed server-side validation."""


class RateLimitError(APIError):
    """429: rate limit exceeded.

    Carries `retry_after_seconds` if the server supplied a Retry-After
    header; None otherwise (caller should fall back to exponential backoff).
    """

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 429,
        body: Any = None,
        request_id: str | None = None,
        retry_after_seconds: float | None = None,
    ) -> None:
        super().__init__(
            message,
            status_code=status_code,
            body=body,
            request_id=request_id,
        )
        self.retry_after_seconds = retry_after_seconds


class ServerError(APIError):
    """5xx: server-side failure. Generally retryable."""
