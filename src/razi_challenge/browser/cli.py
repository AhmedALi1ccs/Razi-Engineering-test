"""CLI entry point for Part 1: razi-browser."""

from __future__ import annotations

import sys

import typer

from razi_challenge.browser.runner import VerificationError, run
from razi_challenge.config import get_settings
from razi_challenge.logging_setup import configure_logging, get_logger

app = typer.Typer(
    add_completion=False,
    help="Sign in, complete MFA, and update banking + payment via the browser.",
)
_log = get_logger(__name__)


@app.command()
def main(
    json_logs: bool = typer.Option(
        False, "--json-logs", help="Emit JSON logs (CI-friendly)."
    ),
    log_level: str = typer.Option(
        None, "--log-level", help="Override LOG_LEVEL (e.g. DEBUG)."
    ),
) -> None:
    """Run the full browser flow end-to-end."""
    settings = get_settings()
    effective_level = log_level or settings.log_level
    configure_logging(level=effective_level, json_logs=json_logs)

    try:
        result = run(settings)
    except VerificationError as exc:
        _log.error("verification_failed", error=str(exc))
        typer.echo(f"VERIFICATION FAILED: {exc}", err=True)
        sys.exit(2)
    except Exception as exc:
        _log.exception("browser_flow_unhandled_error")
        typer.echo(f"ERROR: {exc}", err=True)
        sys.exit(1)

    typer.echo("Banking saved:")
    typer.echo(f"  routing  ****{result.banking.routing_last4}")
    typer.echo(f"  account  ****{result.banking.account_last4}")
    typer.echo(f"  {result.banking.last_updated_text}")
    typer.echo("")
    typer.echo("Payment saved:")
    typer.echo(f"  {result.payment.brand} ending in {result.payment.card_last4}")
    typer.echo(f"  expires {result.payment.expiry}")
    typer.echo(f"  {result.payment.last_updated_text}")


if __name__ == "__main__":
    app()
