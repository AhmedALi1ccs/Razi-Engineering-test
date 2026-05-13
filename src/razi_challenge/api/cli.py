"""CLI entry point for Part 2: razi-api."""

from __future__ import annotations

import sys

import typer

from razi_challenge.api.client import RaziClient
from razi_challenge.api.exceptions import (
    APIError,
    AuthError,
    RateLimitError,
    ValidationError,
)
from razi_challenge.config import AuthMode, get_settings
from razi_challenge.logging_setup import configure_logging, get_logger

app = typer.Typer(
    add_completion=False,
    help="Authenticate and update banking + payment via the Razi REST API.",
)
_log = get_logger(__name__)


@app.command()
def main(
    auth_mode: AuthMode = typer.Option(
        None,
        "--auth-mode",
        help=(
            "Override RAZI_AUTH_MODE. 'documented' uses the two-step "
            "/auth/token + /auth/mfa/verify flow; 'native' uses Supabase's "
            "native password grant as a fallback."
        ),
    ),
    json_logs: bool = typer.Option(False, "--json-logs", help="Emit JSON logs (CI-friendly)."),
    log_level: str = typer.Option(None, "--log-level", help="Override LOG_LEVEL (e.g. DEBUG)."),
) -> None:
    """Run the full API flow end-to-end."""
    settings = get_settings()
    configure_logging(level=log_level or settings.log_level, json_logs=json_logs)
    effective_auth_mode: AuthMode = auth_mode if auth_mode is not None else settings.razi_auth_mode

    try:
        with RaziClient(
            base_url=str(settings.razi_api_base_url),
            supabase_auth_url=str(settings.razi_supabase_auth_url),
            supabase_anon_key=settings.razi_supabase_anon_key,
            auth_mode=effective_auth_mode,
        ) as client:
            client.authenticate(
                email=settings.razi_username,
                password=settings.razi_password.get_secret_value(),
                mfa_code=settings.razi_mfa_code.get_secret_value(),
            )

            banking = client.update_banking(
                routing_number=settings.razi_bank_routing,
                account_number=settings.razi_bank_account,
            )
            typer.echo("Banking updated:")
            typer.echo(f"  routing  {banking.routing_masked}")
            typer.echo(f"  account  {banking.account_masked}")
            typer.echo(f"  token    {banking.token}")
            typer.echo("")

            payment = client.update_payment(
                cardholder_name=settings.razi_card_holder,
                card_number=settings.razi_card_number,
                exp_month=int(settings.razi_card_exp_month),
                exp_year=int(settings.razi_card_exp_year),
                cvc=settings.razi_card_cvc.get_secret_value(),
            )
            typer.echo("Payment updated:")
            typer.echo(f"  {payment.card_brand.upper()} ending in {payment.last4}")
            typer.echo(f"  expires {payment.exp_month:02d}/{payment.exp_year}")
            typer.echo(f"  token   {payment.token}")

    except AuthError as exc:
        _log.error("auth_failed", error=str(exc))
        typer.echo(f"AUTH FAILED: {exc}", err=True)
        sys.exit(2)
    except ValidationError as exc:
        _log.error("validation_failed", error=str(exc), body=exc.body)
        typer.echo(f"VALIDATION FAILED: {exc}", err=True)
        sys.exit(3)
    except RateLimitError as exc:
        _log.error("rate_limited", error=str(exc), retry_after=exc.retry_after_seconds)
        typer.echo(f"RATE LIMITED: {exc}", err=True)
        sys.exit(4)
    except APIError as exc:
        _log.error("api_error", error=str(exc), status=exc.status_code)
        typer.echo(f"API ERROR: {exc}", err=True)
        sys.exit(5)
    except Exception as exc:
        _log.exception("unhandled_error")
        typer.echo(f"ERROR: {exc}", err=True)
        sys.exit(1)


if __name__ == "__main__":
    app()
