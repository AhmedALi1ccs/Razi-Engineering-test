"""High-level Razi API client.

The client owns auth state (the bearer token) and exposes one method per
operation the challenge requires. Construct it as a context manager so
the underlying HTTP connection is cleaned up:

    with RaziClient(...) as client:
        client.authenticate(email=..., password=...)
        banking = client.update_banking(routing_number=..., account_number=...)
        payment = client.update_payment(...)

Auth note: we use Supabase's native /auth/v1/token?grant_type=password
endpoint rather than the documented /api-v1/auth/token +
/api-v1/auth/mfa/verify flow. The documented MFA endpoint returns 401
"Invalid or expired MFA session" on the documented happy path; the
marketplace frontend itself uses the native endpoint. See models.py and
the README for details.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from razi_challenge.api.exceptions import APIError
from razi_challenge.api.models import (
    BankingConfirmation,
    BankingRequest,
    PasswordGrantRequest,
    PasswordGrantResponse,
    PaymentConfirmation,
    PaymentRequest,
)
from razi_challenge.api.transport import Transport
from razi_challenge.logging_setup import get_logger

if TYPE_CHECKING:
    from types import TracebackType

_log = get_logger(__name__)


class NotAuthenticatedError(APIError):
    """Raised when a write method is called before authenticate()."""


class RaziClient:
    """SDK-style client for the Razi marketplace API.

    Stateful: holds the bearer token after `authenticate()` succeeds and
    sends it on every subsequent request.
    """

    def __init__(
        self,
        *,
        base_url: str,
        supabase_auth_url: str,
        supabase_anon_key: str,
        max_attempts: int = 5,
    ) -> None:
        # The same apikey header is required on both Supabase paths
        # (/auth/v1/* and /functions/v1/api-v1/*), so we share it as the
        # default header on both transports.
        common_headers = {"apikey": supabase_anon_key}
        self._api_transport = Transport(
            base_url, max_attempts=max_attempts, default_headers=common_headers
        )
        self._auth_transport = Transport(
            supabase_auth_url,
            max_attempts=max_attempts,
            default_headers=common_headers,
        )
        self._access_token: str | None = None

    # ---- Context manager ----

    def __enter__(self) -> RaziClient:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        self._api_transport.close()
        self._auth_transport.close()

    # ---- Auth ----

    def authenticate(self, *, email: str, password: str) -> None:
        """Exchange email + password for a bearer token via Supabase native auth.

        Raises:
            AuthError: bad credentials (HTTP 401).
            ValidationError: malformed request (HTTP 400/422).
        """
        _log.info("authenticating", email=email)

        request = PasswordGrantRequest(email=email, password=password)  # type: ignore[arg-type]
        body = self._auth_transport.request(
            "POST",
            "/token?grant_type=password",
            json={
                "email": request.email,
                "password": request.password.get_secret_value(),
            },
        )
        response = PasswordGrantResponse.model_validate(body)

        self._access_token = response.access_token
        _log.info(
            "authenticated",
            token_type=response.token_type,
            expires_in=response.expires_in,
        )

    # ---- Account updates ----

    def update_banking(
        self, *, routing_number: str, account_number: str
    ) -> BankingConfirmation:
        """Update saved banking details. Returns the masked confirmation."""
        request = BankingRequest(
            routing_number=routing_number, account_number=account_number
        )
        _log.info(
            "updating_banking",
            routing_last4=request.routing_number[-4:],
            account_last4=request.account_number[-4:],
        )
        body = self._api_transport.request(
            "PUT",
            "/account/banking",
            json=request.model_dump(),
            headers=self._auth_header(),
        )
        return BankingConfirmation.model_validate(body)

    def update_payment(
        self,
        *,
        cardholder_name: str,
        card_number: str,
        exp_month: int,
        exp_year: int,
        cvc: str,
    ) -> PaymentConfirmation:
        """Update saved payment method. Returns the masked confirmation."""
        request = PaymentRequest(
            cardholder_name=cardholder_name,
            card_number=card_number,
            exp_month=exp_month,
            exp_year=exp_year,
            cvc=cvc,  # type: ignore[arg-type]
        )
        if not request.expiry_is_future():
            raise ValueError(
                f"card expiry {request.exp_month:02d}/{request.exp_year} is not in the future"
            )
        _log.info(
            "updating_payment",
            card_last4=request.card_number[-4:],
            expiry=f"{request.exp_month:02d}/{request.exp_year}",
        )
        body = self._api_transport.request(
            "PUT",
            "/account/payment",
            json={
                "cardholder_name": request.cardholder_name,
                "card_number": request.card_number,
                "exp_month": request.exp_month,
                "exp_year": request.exp_year,
                "cvc": request.cvc.get_secret_value(),
            },
            headers=self._auth_header(),
        )
        return PaymentConfirmation.model_validate(body)

    # ---- Internal ----

    def _auth_header(self) -> dict[str, str]:
        if not self._access_token:
            raise NotAuthenticatedError(
                "Client is not authenticated; call authenticate() first."
            )
        return {"Authorization": f"Bearer {self._access_token}"}
