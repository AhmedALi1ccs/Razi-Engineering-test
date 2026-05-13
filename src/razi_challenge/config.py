"""Typed application settings loaded from environment variables.

Uses pydantic-settings so every value is validated at startup. If the
.env file is missing a required variable, the program fails fast with a
clear message rather than blowing up later in a request.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, HttpUrl, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

_REPO_ROOT = Path(__file__).resolve().parents[2]

# Which auth flow the Part 2 API client uses.
# - "documented": the two-step /api-v1/auth/token + /api-v1/auth/mfa/verify
#   flow described in the official API docs. This is the default.
# - "native": the Supabase /auth/v1/token?grant_type=password endpoint
#   the marketplace frontend itself uses. Retained as a fallback in case
#   the documented endpoint regresses.
AuthMode = Literal["documented", "native"]


class Settings(BaseSettings):
    """All configuration for both Part 1 (browser) and Part 2 (API)."""

    model_config = SettingsConfigDict(
        env_file=_REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ---- URLs ----
    razi_login_url: HttpUrl = Field(
        default=HttpUrl("https://marketplace.dev-challenge.com/login"),
        description="Login page URL for the browser flow.",
    )
    razi_account_url: HttpUrl = Field(
        default=HttpUrl("https://marketplace.dev-challenge.com/app/account"),
        description="Account settings page URL.",
    )
    razi_api_base_url: HttpUrl = Field(
        default=HttpUrl("https://zvyhufnwclhcvmgtqxwp.supabase.co/functions/v1/api-v1"),
        description="Base URL for the REST API (Part 2).",
    )

    # ---- Supabase project ----
    razi_supabase_anon_key: str = Field(
        default=(
            "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9."
            "eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6Inp2eWh1Zm53Y2xoY3ZtZ3RxeHdwIiwi"
            "cm9sZSI6ImFub24iLCJpYXQiOjE3NzE0MTg0ODYsImV4cCI6MjA4Njk5NDQ4Nn0."
            "2RhFpJZLSLtLvLqzWWnPha64jEoWFexTq2u4zfUGIXg"
        ),
        description=(
            "Supabase project anon key (public, embedded in the frontend "
            "bundle). Sent as the `apikey` header on all Supabase requests. "
            "Token expires 2036."
        ),
    )
    razi_supabase_auth_url: HttpUrl = Field(
        default=HttpUrl("https://zvyhufnwclhcvmgtqxwp.supabase.co/auth/v1"),
    )

    # ---- Auth mode (Part 2) ----
    razi_auth_mode: AuthMode = Field(
        default="documented",
        description=(
            "Which auth flow Part 2 should use. 'documented' uses the "
            "official /api-v1/auth/token + /api-v1/auth/mfa/verify two-step "
            "flow; 'native' uses /auth/v1/token?grant_type=password "
            "directly (the same endpoint the marketplace frontend uses)."
        ),
    )

    # ---- Credentials (sandbox only) ----
    razi_username: str = Field(..., description="Login email.")
    razi_password: SecretStr = Field(..., description="Login password.")
    razi_mfa_code: SecretStr = Field(
        ...,
        description="Static sandbox MFA code (used by Part 1 and Part 2 documented flow).",
    )

    # ---- Banking test data ----
    razi_bank_routing: str = Field(..., min_length=9, max_length=9)
    razi_bank_account: str = Field(..., min_length=4, max_length=17)

    # ---- Payment test data ----
    razi_card_holder: str = Field(..., min_length=1)
    razi_card_number: str = Field(..., min_length=12, max_length=19)
    razi_card_exp_month: str = Field(..., min_length=1, max_length=2)
    razi_card_exp_year: str = Field(..., min_length=4, max_length=4)
    razi_card_cvc: SecretStr = Field(..., description="3-4 digit CVC.")

    # ---- Runtime ----
    log_level: str = Field(default="INFO")
    razi_headless: bool = Field(default=True)
    razi_trace: bool = Field(
        default=False,
        description="If true, capture a Playwright trace.zip for debugging.",
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()  # type: ignore[call-arg]
