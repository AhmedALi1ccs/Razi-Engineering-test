"""Pydantic models for the Razi API.

Supports two auth strategies (selectable via RAZI_AUTH_MODE):

1. "documented" (default) — the official two-step flow:
   - POST /api-v1/auth/token   → returns {mfa_required, mfa_token, message}
   - POST /api-v1/auth/mfa/verify → returns {access_token, token_type,
     expires_in, refresh_token}

2. "native" (fallback) — Supabase's password grant:
   - POST /auth/v1/token?grant_type=password → returns the same bearer
     token directly. The marketplace frontend itself uses this. Retained
     so the client still works if the documented endpoint regresses
     (it was returning 401 on the documented happy path until recently).

Both produce equivalent JWTs accepted by the documented PUT endpoints.
"""

from __future__ import annotations

from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator


class _StrictModel(BaseModel):
    """Base for our models. Strips whitespace; ignores extra response fields."""

    model_config = ConfigDict(str_strip_whitespace=True)


# ---- Documented auth: step 1 (POST /api-v1/auth/token) ----


class TokenRequest(_StrictModel):
    """Body for POST /api-v1/auth/token."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    email: str = Field(..., min_length=3)
    password: SecretStr


class TokenResponse(_StrictModel):
    """Response from POST /api-v1/auth/token (success path)."""

    mfa_required: bool
    mfa_token: str
    message: str | None = None


# ---- Documented auth: step 2 (POST /api-v1/auth/mfa/verify) ----


class MFAVerifyRequest(_StrictModel):
    """Body for POST /api-v1/auth/mfa/verify."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    mfa_token: str
    code: str = Field(..., pattern=r"^\d{4,8}$")


class MFAVerifyResponse(_StrictModel):
    """Response from POST /api-v1/auth/mfa/verify."""

    access_token: str
    token_type: str
    expires_in: int
    refresh_token: str | None = None


# ---- Native auth (POST /auth/v1/token?grant_type=password) ----


class PasswordGrantRequest(_StrictModel):
    """Body for POST /auth/v1/token?grant_type=password."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    email: str = Field(..., min_length=3)
    password: SecretStr


class PasswordGrantResponse(_StrictModel):
    """Response from POST /auth/v1/token?grant_type=password.

    The real response includes additional fields (user, expires_at, etc.)
    which we ignore — only access_token + expires_in matter for our flow.
    """

    access_token: str
    token_type: str
    expires_in: int
    refresh_token: str | None = None


# ---- Banking (PUT /account/banking) ----


class BankingRequest(_StrictModel):
    """Body for PUT /account/banking."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    routing_number: str = Field(..., pattern=r"^\d{9}$")
    account_number: str = Field(..., pattern=r"^\d{4,17}$")


class BankingConfirmation(_StrictModel):
    """Response from PUT /account/banking."""

    routing_masked: str
    account_masked: str
    token: str  # server-side reference, not an auth token


# ---- Payment (PUT /account/payment) ----


class PaymentRequest(_StrictModel):
    """Body for PUT /account/payment."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    cardholder_name: str = Field(..., min_length=1, max_length=100)
    card_number: str = Field(..., pattern=r"^\d{12,19}$")
    exp_month: int = Field(..., ge=1, le=12)
    exp_year: int = Field(..., ge=2024, le=2099)
    cvc: SecretStr

    @field_validator("cvc")
    @classmethod
    def _cvc_format(cls, v: SecretStr) -> SecretStr:
        raw = v.get_secret_value()
        if not raw.isdigit() or not (3 <= len(raw) <= 4):
            raise ValueError("cvc must be 3 or 4 digits")
        return v

    @field_validator("card_number")
    @classmethod
    def _luhn_check(cls, v: str) -> str:
        if not _passes_luhn(v):
            raise ValueError("card_number fails Luhn check")
        return v

    def expiry_is_future(self, *, now: datetime | None = None) -> bool:
        """True if exp_month/exp_year is in the future relative to `now` (UTC)."""
        ref = now or datetime.now(tz=UTC)
        return (self.exp_year, self.exp_month) >= (ref.year, ref.month)


class PaymentConfirmation(_StrictModel):
    """Response from PUT /account/payment."""

    card_brand: str
    last4: str
    exp_month: int
    exp_year: int
    token: str


# ---- Helpers ----


def _passes_luhn(card_number: str) -> bool:
    """Return True if `card_number` (digits only) passes the Luhn checksum."""
    digits = [int(c) for c in card_number]
    checksum = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        checksum += d
    return checksum % 10 == 0
