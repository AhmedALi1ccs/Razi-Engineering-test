"""High-level Razi API client.

The client owns auth state (the bearer token) and exposes one method per
operation the challenge requires. Construct it as a context manager so
the underlying HTTP connection is cleaned up:

    with RaziClient(...) as client:
        client.authenticate(email=..., password=..., mfa_code=...)
        banking = client.update_banking(routing_number=..., account_number=...)
        payment = client.update_payment(...)

Auth strategies (selected at construction time via `auth_mode`):

* "documented" (default) — the two-step flow described in the challenge
  docs: POST /api-v1/auth/token → POST /api-v1/auth/mfa/verify with code.
* "native" — Supabase's password grant on /auth/v1/token. Retained as a
  fallback in case the documented endpoint regresses (it returned 401
  on the documented happy path until recently).

Both produce equivalent bearer tokens for the downstream PUT endpoints.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from razi_challenge.api.exceptions import APIError
from razi_challenge.api.models import (
    BankingConfirmation,
    BankingRequest,
    MFAVerifyRequest,
    MFAVerifyResponse,
    PasswordGrantRequest,
    PasswordGrantResponse,
    PaymentConfirmation,
    PaymentRequest,
    TokenRequest,
    TokenResponse,
)
from razi_challenge.api.transport import Transport
from razi_challenge.logging_setup import get_logger

if TYPE_CHECKING:
    from types import TracebackType

    from razi_challenge.config import AuthMode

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
        auth_mode: AuthMode = "documented",
        max_attempts: int = 5,
    ) -> None:
        # The same apikey header is required on both Supabase paths
        # (/auth/v1/* and /functions/v1/api-v1/*), so we share it as the
        # default header on both transports.
        common_headers = {"apikey": supabase_anon_key}
        self._api_transport = Transport(
            base_url, max_attempts=max_attempts, default_headers=common_headers
        )
        self._native_auth_transport = Transport(
            supabase_auth_url,
            max_attempts=max_attempts,
            default_headers=common_headers,
        )
        self._auth_mode: AuthMode = auth_mode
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
        self._native_auth_transport.close()

    # ---- Auth (public) ----

    def authenticate(self, *, email: str, password: str, mfa_code: str | None = None) -> None:
        """Authenticate and store the bearer token.

        Dispatches to the documented two-step flow or the native password
        grant depending on `auth_mode` set at construction.

        Args:
            email: account email.
            password: account password.
            mfa_code: required when auth_mode='documented'; ignored otherwise.

        Raises:
            AuthError: bad credentials or wrong MFA code (HTTP 401/403).
            ValidationError: malformed request (HTTP 400/422).
            ValueError: auth_mode='documented' but mfa_code was not provided.
        """
        _log.info("authenticating", email=email, auth_mode=self._auth_mode)
        if self._auth_mode == "documented":
            if mfa_code is None:
                raise ValueError("mfa_code is required when auth_mode='documented'")
            self._authenticate_documented(email=email, password=password, mfa_code=mfa_code)
        else:
            self._authenticate_native(email=email, password=password)

    # ---- Auth (private strategies) ----

    def _authenticate_documented(self, *, email: str, password: str, mfa_code: str) -> None:
        """Two-step documented flow: /auth/token then /auth/mfa/verify."""
        # Step 1: exchange credentials for an mfa_token.
        token_req = TokenRequest(email=email, password=password)  # type: ignore[arg-type]
        step1_raw = self._api_transport.request(
            "POST",
            "/auth/token",
            json={
                "email": token_req.email,
                "password": token_req.password.get_secret_value(),
            },
        )
        step1 = TokenResponse.model_validate(step1_raw)
        if not step1.mfa_required:
            raise APIError(
                "Server returned mfa_required=false; expected MFA challenge",
                body=step1_raw,
            )

        # Step 2: exchange (mfa_token, code) for the bearer token.
        verify_req = MFAVerifyRequest(mfa_token=step1.mfa_token, code=mfa_code)
        step2_raw = self._api_transport.request(
            "POST",
            "/auth/mfa/verify",
            json=verify_req.model_dump(),
        )
        step2 = MFAVerifyResponse.model_validate(step2_raw)

        self._access_token = step2.access_token
        _log.info(
            "authenticated",
            auth_mode="documented",
            token_type=step2.token_type,
            expires_in=step2.expires_in,
        )

    def _authenticate_native(self, *, email: str, password: str) -> None:
        """Single-call native flow: /auth/v1/token?grant_type=password."""
        request = PasswordGrantRequest(email=email, password=password)  # type: ignore[arg-type]
        body = self._native_auth_transport.request(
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
            auth_mode="native",
            token_type=response.token_type,
            expires_in=response.expires_in,
        )

    # ---- Account updates ----

    def update_banking(self, *, routing_number: str, account_number: str) -> BankingConfirmation:
        """Update saved banking details. Returns the masked confirmation."""
        request = BankingRequest(routing_number=routing_number, account_number=account_number)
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
            raise NotAuthenticatedError("Client is not authenticated; call authenticate() first.")
        return {"Authorization": f"Bearer {self._access_token}"}
