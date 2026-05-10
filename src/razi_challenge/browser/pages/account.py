"""AccountPage: the /app/account screen with banking + payment forms."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from razi_challenge.browser.pages.base import BasePage

if TYPE_CHECKING:
    from playwright.sync_api import Page


@dataclass(frozen=True)
class BankingSummary:
    """Parsed contents of the 'last updated' banking block."""

    routing_last4: str
    account_last4: str
    last_updated_text: str
    raw_text: str


@dataclass(frozen=True)
class PaymentSummary:
    """Parsed contents of the 'last updated' payment block."""

    brand: str
    card_last4: str
    expiry: str  # e.g. "12/2030"
    last_updated_text: str
    raw_text: str


class AccountPage(BasePage):
    """Page Object for the account settings page.

    Selectors target data-testid attributes throughout, since every input
    and button on this page has one and they're the most stable hook.
    """

    # Form: banking
    BANK_ROUTING = "bank-routing"
    BANK_ACCOUNT = "bank-account"
    BANK_SAVE = "bank-save"
    BANK_SUMMARY = "bank-saved-info"

    # Form: payment
    CARD_HOLDER = "card-holder"
    CARD_NUMBER = "card-number"
    CARD_EXP_MONTH = "card-exp-month"
    CARD_EXP_YEAR = "card-exp-year"
    CARD_CVC = "card-cvc"
    CARD_SAVE = "card-save"
    CARD_SUMMARY = "payment-saved-info"

    def __init__(self, page: Page, account_url: str) -> None:
        super().__init__(page)
        self._account_url = account_url

    def navigate(self) -> None:
        """Open the account page and wait for the banking section."""
        self._log.info("navigating_to_account", url=self._account_url)
        self._page.goto(self._account_url)
        self.by_test_id("banking-section").wait_for(state="visible")

    # ---- Internal helpers ----

    def _summary_text_or_none(self, test_id: str) -> str | None:
        """Return the summary block's text, or None if it's not present yet.

        Used to snapshot the 'previous' state before a save, so we can
        detect when the page has refreshed with new values.
        """
        block = self.by_test_id(test_id)
        if block.count() == 0:
            return None
        try:
            return (block.inner_text(timeout=1_000) or "").strip()
        except Exception:
            return None

    def _wait_for_summary_change(
        self, test_id: str, previous: str | None, *, timeout_ms: int = 10_000
    ) -> None:
        """Wait until the summary block exists and differs from `previous`.

        Cold case: the summary didn't exist before — wait for it to appear.
        Warm case: the summary was showing old data — poll until the text
        changes (covers re-submitting the same values: only the timestamp
        changes, but that's enough to detect the refresh).
        """
        block = self.by_test_id(test_id)
        block.wait_for(state="visible", timeout=timeout_ms)
        if previous is None:
            return

        poll_interval_ms = 200
        elapsed = 0
        while elapsed < timeout_ms:
            current = (block.inner_text() or "").strip()
            if current != previous:
                return
            self._page.wait_for_timeout(poll_interval_ms)
            elapsed += poll_interval_ms

        raise TimeoutError(
            f"Summary block [data-testid={test_id!r}] did not refresh within "
            f"{timeout_ms}ms (still showing previous value)."
        )

    # ---- Banking ----

    def update_banking(self, routing: str, account: str) -> None:
        """Fill and submit the banking form, waiting for the summary to refresh."""
        self._log.info(
            "updating_banking",
            routing_last4=routing[-4:],
            account_last4=account[-4:],
        )
        previous = self._summary_text_or_none(self.BANK_SUMMARY)
        self.by_test_id(self.BANK_ROUTING).fill(routing)
        self.by_test_id(self.BANK_ACCOUNT).fill(account)
        self.by_test_id(self.BANK_SAVE).click()
        self._wait_for_summary_change(self.BANK_SUMMARY, previous)

    def read_banking_summary(self) -> BankingSummary:
        """Parse the 'last updated' banking block."""
        block = self.by_test_id(self.BANK_SUMMARY)
        block.wait_for(state="visible")
        raw = (block.inner_text() or "").strip()
        # Format: "Routing: •••••6789  |  Account: ••••••••6789\nLast updated: ..."
        first_line, _, second_line = raw.partition("\n")
        routing_part, _, account_part = first_line.partition("|")
        routing_last4 = routing_part.strip().split(":")[-1].strip()[-4:]
        account_last4 = account_part.strip().split(":")[-1].strip()[-4:]
        return BankingSummary(
            routing_last4=routing_last4,
            account_last4=account_last4,
            last_updated_text=second_line.strip(),
            raw_text=raw,
        )

    # ---- Payment ----

    def update_payment(
        self,
        *,
        cardholder: str,
        card_number: str,
        exp_month: str,
        exp_year: str,
        cvc: str,
    ) -> None:
        """Fill and submit the payment form, waiting for the summary to refresh."""
        self._log.info(
            "updating_payment",
            card_last4=card_number[-4:],
            expiry=f"{exp_month}/{exp_year}",
        )
        previous = self._summary_text_or_none(self.CARD_SUMMARY)
        self.by_test_id(self.CARD_HOLDER).fill(cardholder)
        self.by_test_id(self.CARD_NUMBER).fill(card_number)
        self.by_test_id(self.CARD_EXP_MONTH).fill(exp_month)
        self.by_test_id(self.CARD_EXP_YEAR).fill(exp_year)
        self.by_test_id(self.CARD_CVC).fill(cvc)
        self.by_test_id(self.CARD_SAVE).click()
        self._wait_for_summary_change(self.CARD_SUMMARY, previous)

    def read_payment_summary(self) -> PaymentSummary:
        """Parse the 'last updated' payment block."""
        block = self.by_test_id(self.CARD_SUMMARY)
        block.wait_for(state="visible")
        raw = (block.inner_text() or "").strip()
        # Format: "VISA ending in 1111  |  Expires 12/2030\nLast updated: ..."
        first_line, _, second_line = raw.partition("\n")
        left, _, right = first_line.partition("|")
        # "VISA ending in 1111"
        left_tokens = left.strip().split()
        brand = left_tokens[0] if left_tokens else ""
        card_last4 = left_tokens[-1] if left_tokens else ""
        # "Expires 12/2030"
        expiry = right.strip().removeprefix("Expires").strip()
        return PaymentSummary(
            brand=brand,
            card_last4=card_last4,
            expiry=expiry,
            last_updated_text=second_line.strip(),
            raw_text=raw,
        )
