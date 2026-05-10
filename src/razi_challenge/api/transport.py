"""HTTP transport: a thin wrapper around httpx.Client.

Centralizes three concerns the higher-level client shouldn't care about:
1. Retry/backoff for transient failures (429, 5xx, network errors).
2. Mapping HTTP status codes to our exception hierarchy.
3. Extracting Supabase's request id and error message for logging.

Everything else (auth state, model shapes, business flow) lives in client.py.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import httpx
from tenacity import (
    RetryCallState,
    Retrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential_jitter,
)

from razi_challenge.api.exceptions import (
    APIError,
    AuthError,
    RateLimitError,
    ServerError,
    ValidationError,
)
from razi_challenge.logging_setup import get_logger

if TYPE_CHECKING:
    from collections.abc import Mapping

_log = get_logger(__name__)

_DEFAULT_TIMEOUT = httpx.Timeout(10.0, connect=5.0)


class Transport:
    """HTTP transport with retry, backoff, and error mapping.

    Use as a context manager so the underlying httpx.Client is closed:

        with Transport(base_url="https://...") as t:
            data = t.request("POST", "/auth/token", json={...})
    """

    def __init__(
        self,
        base_url: str,
        *,
        timeout: httpx.Timeout | float | None = None,
        max_attempts: int = 5,
        default_headers: Mapping[str, str] | None = None,
    ) -> None:
        merged_headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if default_headers:
            merged_headers.update(default_headers)
        self._client = httpx.Client(
            base_url=base_url,
            timeout=timeout or _DEFAULT_TIMEOUT,
            headers=merged_headers,
        )
        self._max_attempts = max_attempts

    # ---- Context manager ----

    def __enter__(self) -> Transport:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        self._client.close()

    # ---- Public API ----

    def request(
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        headers: Mapping[str, str] | None = None,
    ) -> dict[str, Any]:
        """Issue a request and return the parsed JSON body.

        Retries on 429, 5xx, and transient network errors using exponential
        backoff with jitter. Honors `Retry-After` on 429 when present.
        Raises a typed APIError subclass on non-success.
        """
        retrying = Retrying(
            stop=stop_after_attempt(self._max_attempts),
            wait=wait_exponential_jitter(initial=1, max=30, jitter=1),
            retry=retry_if_exception_type(
                (RateLimitError, ServerError, httpx.RequestError)
            ),
            before_sleep=_log_retry,
            reraise=True,
        )
        for attempt in retrying:
            with attempt:
                return self._do_request(method, path, json=json, headers=headers)
        raise RuntimeError("retry loop exited without result")  # pragma: no cover

    # ---- Internal ----

    def _do_request(
        self,
        method: str,
        path: str,
        *,
        json: Any,
        headers: Mapping[str, str] | None,
    ) -> dict[str, Any]:
        merged_headers = dict(headers) if headers else {}
        _log.debug("http_request", method=method, path=path)

        response = self._client.request(method, path, json=json, headers=merged_headers)
        request_id = response.headers.get("sb-request-id")

        if response.is_success:
            _log.debug(
                "http_response",
                method=method,
                path=path,
                status=response.status_code,
                request_id=request_id,
            )
            return _parse_json(response)

        body = _parse_json_safe(response)
        message = _extract_error_message(
            body, default=response.reason_phrase or "request failed"
        )
        status = response.status_code

        _log.warning(
            "http_error",
            method=method,
            path=path,
            status=status,
            request_id=request_id,
            error=message,
        )

        if status == 429:
            raise RateLimitError(
                message,
                body=body,
                request_id=request_id,
                retry_after_seconds=_parse_retry_after(response),
            )
        if status in (401, 403):
            raise AuthError(
                message, status_code=status, body=body, request_id=request_id
            )
        if status in (400, 422):
            raise ValidationError(
                message, status_code=status, body=body, request_id=request_id
            )
        if status >= 500:
            raise ServerError(
                message, status_code=status, body=body, request_id=request_id
            )
        raise APIError(message, status_code=status, body=body, request_id=request_id)


# ---- Helpers ----


def _parse_json(response: httpx.Response) -> dict[str, Any]:
    try:
        data = response.json()
    except ValueError as exc:
        raise APIError(
            f"Response was not valid JSON: {exc}",
            status_code=response.status_code,
            body=response.text,
        ) from exc
    if not isinstance(data, dict):
        raise APIError(
            "Response JSON was not an object",
            status_code=response.status_code,
            body=data,
        )
    return data


def _parse_json_safe(response: httpx.Response) -> Any:
    """Best-effort JSON parse. Returns the raw text on failure."""
    try:
        return response.json()
    except ValueError:
        return response.text


def _extract_error_message(body: Any, *, default: str) -> str:
    """Pull a human-readable message from a Supabase error body.

    Supabase edge functions return `{"error": "..."}`; we also handle
    `message` and `detail` to cover other formats defensively.
    """
    if isinstance(body, dict):
        for key in ("error", "message", "detail", "msg"):
            value = body.get(key)
            if isinstance(value, str) and value:
                return value
    return default


def _parse_retry_after(response: httpx.Response) -> float | None:
    """Parse Retry-After header (seconds form). HTTP-date form is ignored."""
    raw = response.headers.get("Retry-After")
    if not raw:
        return None
    try:
        return float(raw)
    except ValueError:
        return None


def _log_retry(retry_state: RetryCallState) -> None:
    """Tenacity hook: log each retry with its reason."""
    exc = retry_state.outcome.exception() if retry_state.outcome else None
    sleep = retry_state.next_action.sleep if retry_state.next_action else 0.0
    _log.warning(
        "retrying_request",
        attempt=retry_state.attempt_number,
        sleep_seconds=round(sleep, 2),
        reason=type(exc).__name__ if exc else "unknown",
        message=str(exc) if exc else "",
    )
