"""Unit tests for the HTTP transport layer.

Uses respx to stub httpx responses, so we can verify the status-code →
exception mapping, header extraction, and retry logic without a real server.
"""

from __future__ import annotations

import httpx
import pytest
import respx

from razi_challenge.api.exceptions import (
    APIError,
    AuthError,
    RateLimitError,
    ServerError,
    ValidationError,
)
from razi_challenge.api.transport import Transport

_BASE = "https://api.test.local"


@pytest.fixture
def transport() -> Transport:
    """Transport with very low retry attempts for snappy tests."""
    return Transport(_BASE, max_attempts=2)


class TestSuccess:
    @respx.mock
    def test_returns_parsed_json(self, transport: Transport) -> None:
        respx.post(f"{_BASE}/echo").mock(
            return_value=httpx.Response(200, json={"ok": True, "value": 42})
        )
        result = transport.request("POST", "/echo", json={"hello": "world"})
        assert result == {"ok": True, "value": 42}

    @respx.mock
    def test_captures_request_id_on_error(self, transport: Transport) -> None:
        respx.post(f"{_BASE}/x").mock(
            return_value=httpx.Response(
                401,
                json={"error": "Invalid login credentials"},
                headers={"sb-request-id": "req-abc-123"},
            )
        )
        with pytest.raises(AuthError) as exc:
            transport.request("POST", "/x", json={})
        assert exc.value.request_id == "req-abc-123"
        assert exc.value.status_code == 401


class TestErrorMapping:
    @respx.mock
    @pytest.mark.parametrize("status", [401, 403])
    def test_auth_error(self, transport: Transport, status: int) -> None:
        respx.post(f"{_BASE}/x").mock(
            return_value=httpx.Response(status, json={"error": "no"})
        )
        with pytest.raises(AuthError):
            transport.request("POST", "/x")

    @respx.mock
    @pytest.mark.parametrize("status", [400, 422])
    def test_validation_error(self, transport: Transport, status: int) -> None:
        respx.post(f"{_BASE}/x").mock(
            return_value=httpx.Response(status, json={"error": "bad input"})
        )
        with pytest.raises(ValidationError):
            transport.request("POST", "/x")

    @respx.mock
    def test_rate_limit_error_with_retry_after(self, transport: Transport) -> None:
        # The route returns 429 always; transport will retry max_attempts
        # times then re-raise.
        respx.post(f"{_BASE}/x").mock(
            return_value=httpx.Response(
                429, json={"error": "slow down"}, headers={"Retry-After": "2"}
            )
        )
        with pytest.raises(RateLimitError) as exc:
            transport.request("POST", "/x")
        assert exc.value.retry_after_seconds == 2.0

    @respx.mock
    @pytest.mark.parametrize("status", [500, 503, 504])
    def test_server_error(self, transport: Transport, status: int) -> None:
        respx.post(f"{_BASE}/x").mock(
            return_value=httpx.Response(status, json={"error": "oops"})
        )
        with pytest.raises(ServerError):
            transport.request("POST", "/x")

    @respx.mock
    def test_unknown_error_falls_back_to_apierror(self, transport: Transport) -> None:
        respx.post(f"{_BASE}/x").mock(
            return_value=httpx.Response(418, json={"error": "teapot"})
        )
        with pytest.raises(APIError) as exc:
            transport.request("POST", "/x")
        assert exc.value.status_code == 418


class TestErrorBodyParsing:
    @respx.mock
    def test_extracts_message_from_error_key(self, transport: Transport) -> None:
        respx.post(f"{_BASE}/x").mock(
            return_value=httpx.Response(401, json={"error": "Invalid creds"})
        )
        with pytest.raises(AuthError) as exc:
            transport.request("POST", "/x")
        assert "Invalid creds" in exc.value.message

    @respx.mock
    def test_falls_back_to_status_text_for_non_json(self, transport: Transport) -> None:
        respx.post(f"{_BASE}/x").mock(
            return_value=httpx.Response(500, text="<html>boom</html>")
        )
        with pytest.raises(ServerError) as exc:
            transport.request("POST", "/x")
        # Either the HTTP reason phrase or our default; both are non-empty.
        assert exc.value.message
