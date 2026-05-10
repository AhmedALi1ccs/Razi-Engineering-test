"""End-to-end tests for RaziClient with mocked HTTP."""

from __future__ import annotations

import httpx
import pytest
import respx

from razi_challenge.api.client import NotAuthenticatedError, RaziClient
from razi_challenge.api.exceptions import AuthError

_API_BASE = "https://api.test.local/api-v1"
_AUTH_BASE = "https://api.test.local/auth/v1"
_ANON_KEY = "test-anon-key"


@pytest.fixture
def client() -> RaziClient:
    return RaziClient(
        base_url=_API_BASE,
        supabase_auth_url=_AUTH_BASE,
        supabase_anon_key=_ANON_KEY,
        max_attempts=1,
    )


class TestAuthenticate:
    @respx.mock
    def test_happy_path_stores_token(self, client: RaziClient) -> None:
        route = respx.post(f"{_AUTH_BASE}/token").mock(
            return_value=httpx.Response(
                200,
                json={
                    "access_token": "tok-abc",
                    "token_type": "bearer",
                    "expires_in": 3600,
                    "refresh_token": "refresh-xyz",
                },
            )
        )
        client.authenticate(email="a@b.test", password="pw")
        assert route.called
        # Inspect the call to confirm apikey header is sent.
        call = route.calls[0]
        assert call.request.headers.get("apikey") == _ANON_KEY
        assert call.request.headers.get("content-type") == "application/json"

    @respx.mock
    def test_bad_credentials_raises_auth_error(self, client: RaziClient) -> None:
        respx.post(f"{_AUTH_BASE}/token").mock(
            return_value=httpx.Response(
                401, json={"error": "Invalid login credentials"}
            )
        )
        with pytest.raises(AuthError):
            client.authenticate(email="a@b.test", password="wrong")


class TestUpdateBanking:
    @respx.mock
    def test_sends_bearer_after_auth(self, client: RaziClient) -> None:
        respx.post(f"{_AUTH_BASE}/token").mock(
            return_value=httpx.Response(
                200,
                json={
                    "access_token": "tok-abc",
                    "token_type": "bearer",
                    "expires_in": 3600,
                },
            )
        )
        banking_route = respx.put(f"{_API_BASE}/account/banking").mock(
            return_value=httpx.Response(
                200,
                json={
                    "routing_masked": "•••••6789",
                    "account_masked": "••••••••6789",
                    "token": "btok_abc",
                },
            )
        )

        client.authenticate(email="a@b.test", password="pw")
        result = client.update_banking(
            routing_number="123456789", account_number="000123456789"
        )

        assert result.routing_masked == "•••••6789"
        assert result.token == "btok_abc"

        call = banking_route.calls[0]
        assert call.request.headers.get("authorization") == "Bearer tok-abc"
        assert call.request.headers.get("apikey") == _ANON_KEY

    def test_update_before_auth_raises(self, client: RaziClient) -> None:
        with pytest.raises(NotAuthenticatedError):
            client.update_banking(
                routing_number="123456789", account_number="000123456789"
            )


class TestUpdatePayment:
    @respx.mock
    def test_happy_path(self, client: RaziClient) -> None:
        respx.post(f"{_AUTH_BASE}/token").mock(
            return_value=httpx.Response(
                200,
                json={
                    "access_token": "tok-abc",
                    "token_type": "bearer",
                    "expires_in": 3600,
                },
            )
        )
        respx.put(f"{_API_BASE}/account/payment").mock(
            return_value=httpx.Response(
                200,
                json={
                    "card_brand": "visa",
                    "last4": "4242",
                    "exp_month": 12,
                    "exp_year": 2030,
                    "token": "tok_xyz",
                },
            )
        )

        client.authenticate(email="a@b.test", password="pw")
        result = client.update_payment(
            cardholder_name="Test User",
            card_number="4242424242424242",
            exp_month=12,
            exp_year=2030,
            cvc="123",
        )
        assert result.card_brand == "visa"
        assert result.last4 == "4242"
