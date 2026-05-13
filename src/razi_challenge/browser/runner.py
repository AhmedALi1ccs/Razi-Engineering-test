"""Runner: orchestrates the full browser flow.

Manages the Playwright browser lifecycle, walks the page objects through
login → MFA → account updates, and verifies the saved data via the
"last updated" summary blocks.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from playwright.sync_api import sync_playwright

from razi_challenge.browser.pages.account import (
    AccountPage,
    BankingSummary,
    PaymentSummary,
)
from razi_challenge.browser.pages.login import LoginPage
from razi_challenge.browser.pages.mfa import MFAPage
from razi_challenge.logging_setup import get_logger

if TYPE_CHECKING:
    from collections.abc import Iterator

    from playwright.sync_api import Browser, BrowserContext, Page

    from razi_challenge.config import Settings

_log = get_logger(__name__)

# Where Playwright traces and screenshots end up.
_ARTIFACTS_DIR = Path("artifacts")


@dataclass(frozen=True)
class RunResult:
    """Final outcome of a run, useful for callers / tests."""

    banking: BankingSummary
    payment: PaymentSummary


class VerificationError(RuntimeError):
    """Raised when a saved value doesn't match what we submitted."""


@contextmanager
def _browser_session(
    *, headless: bool, trace: bool
) -> Iterator[tuple[Browser, BrowserContext, Page]]:
    """Yield (browser, context, page); always cleans up.

    Optionally captures a Playwright trace.zip — useful for debugging,
    expensive enough that we make it opt-in via settings.
    """
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=headless)
        context = browser.new_context()
        if trace:
            context.tracing.start(screenshots=True, snapshots=True, sources=True)
        page = context.new_page()
        try:
            yield browser, context, page
        finally:
            if trace:
                _ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
                context.tracing.stop(path=str(_ARTIFACTS_DIR / "trace.zip"))
            context.close()
            browser.close()


def _verify_banking(
    submitted_routing: str, submitted_account: str, summary: BankingSummary
) -> None:
    """Assert the submitted last-4s match what the page now displays."""
    expected_routing = submitted_routing[-4:]
    expected_account = submitted_account[-4:]
    if summary.routing_last4 != expected_routing:
        raise VerificationError(
            f"Banking routing mismatch: expected last4={expected_routing}, "
            f"got={summary.routing_last4} (raw={summary.raw_text!r})"
        )
    if summary.account_last4 != expected_account:
        raise VerificationError(
            f"Banking account mismatch: expected last4={expected_account}, "
            f"got={summary.account_last4} (raw={summary.raw_text!r})"
        )


def _verify_payment(
    submitted_card_number: str,
    submitted_exp_month: str,
    submitted_exp_year: str,
    summary: PaymentSummary,
) -> None:
    """Assert the submitted card last-4 and expiry match the summary."""
    expected_last4 = submitted_card_number[-4:]
    expected_expiry = f"{int(submitted_exp_month):02d}/{submitted_exp_year}"
    if summary.card_last4 != expected_last4:
        raise VerificationError(
            f"Card last4 mismatch: expected={expected_last4}, "
            f"got={summary.card_last4} (raw={summary.raw_text!r})"
        )
    if summary.expiry != expected_expiry:
        raise VerificationError(
            f"Card expiry mismatch: expected={expected_expiry}, "
            f"got={summary.expiry} (raw={summary.raw_text!r})"
        )


def run(settings: Settings) -> RunResult:
    """Execute the full flow and return the verified summaries.

    Raises:
        VerificationError: if the read-back doesn't match what we submitted.
        playwright.sync_api.Error: for any browser-level failure.
    """
    _log.info(
        "starting_browser_flow",
        headless=settings.razi_headless,
        trace=settings.razi_trace,
    )

    with _browser_session(headless=settings.razi_headless, trace=settings.razi_trace) as (
        _browser,
        _context,
        page,
    ):
        try:
            # ---- Login ----
            login = LoginPage(page, login_url=str(settings.razi_login_url))
            login.navigate()
            login.sign_in(
                email=settings.razi_username,
                password=settings.razi_password.get_secret_value(),
            )

            # ---- MFA ----
            mfa = MFAPage(page)
            if not mfa.is_displayed():
                raise RuntimeError("Expected MFA challenge after login, none appeared.")
            mfa.submit_code(settings.razi_mfa_code.get_secret_value())

            # ---- Account updates ----
            account = AccountPage(page, account_url=str(settings.razi_account_url))
            account.navigate()

            account.update_banking(
                routing=settings.razi_bank_routing,
                account=settings.razi_bank_account,
            )
            banking = account.read_banking_summary()
            _verify_banking(
                settings.razi_bank_routing,
                settings.razi_bank_account,
                banking,
            )
            _log.info(
                "banking_verified",
                routing_last4=banking.routing_last4,
                account_last4=banking.account_last4,
                last_updated=banking.last_updated_text,
            )

            account.update_payment(
                cardholder=settings.razi_card_holder,
                card_number=settings.razi_card_number,
                exp_month=settings.razi_card_exp_month,
                exp_year=settings.razi_card_exp_year,
                cvc=settings.razi_card_cvc.get_secret_value(),
            )
            payment = account.read_payment_summary()
            _verify_payment(
                settings.razi_card_number,
                settings.razi_card_exp_month,
                settings.razi_card_exp_year,
                payment,
            )
            _log.info(
                "payment_verified",
                brand=payment.brand,
                card_last4=payment.card_last4,
                expiry=payment.expiry,
                last_updated=payment.last_updated_text,
            )

            return RunResult(banking=banking, payment=payment)

        except Exception:
            # Always capture a screenshot on failure for debugging.
            _ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(_ARTIFACTS_DIR / "failure.png"), full_page=True)
            _log.exception("browser_flow_failed")
            raise
