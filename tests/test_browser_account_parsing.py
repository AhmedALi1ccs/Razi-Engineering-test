"""Unit tests for AccountPage summary parsing.

We stub the Playwright Page so the parsing logic can be tested without
launching a real browser. The point is to catch regressions in how the
'last updated' text is parsed into BankingSummary / PaymentSummary.
"""

from __future__ import annotations

from unittest.mock import MagicMock

from razi_challenge.browser.pages.account import (
    AccountPage,
    BankingSummary,
    PaymentSummary,
)


def _account_page_with_summary_text(test_id: str, text: str) -> AccountPage:
    """Build an AccountPage whose summary block returns the given text."""
    page = MagicMock()
    locator = MagicMock()
    locator.inner_text.return_value = text
    locator.wait_for.return_value = None
    page.locator.return_value = locator
    return AccountPage(page, account_url="https://example.test/account")


class TestBankingSummaryParsing:
    def test_parses_canonical_format(self) -> None:
        text = (
            "Routing: •••••6789  |  Account: ••••••••6789\n"
            "Last updated: 5/10/2026, 12:20:18 PM"
        )
        page = _account_page_with_summary_text("bank-saved-info", text)
        summary = page.read_banking_summary()
        assert isinstance(summary, BankingSummary)
        assert summary.routing_last4 == "6789"
        assert summary.account_last4 == "6789"
        assert "5/10/2026" in summary.last_updated_text

    def test_parses_different_last4_per_field(self) -> None:
        text = (
            "Routing: •••••6780  |  Account: ••••••••6709\n"
            "Last updated: 5/10/2026, 1:00:12 PM"
        )
        page = _account_page_with_summary_text("bank-saved-info", text)
        summary = page.read_banking_summary()
        assert summary.routing_last4 == "6780"
        assert summary.account_last4 == "6709"


class TestPaymentSummaryParsing:
    def test_parses_visa(self) -> None:
        text = (
            "VISA ending in 4242  |  Expires 12/2030\n"
            "Last updated: 5/10/2026, 1:00:13 PM"
        )
        page = _account_page_with_summary_text("payment-saved-info", text)
        summary = page.read_payment_summary()
        assert isinstance(summary, PaymentSummary)
        assert summary.brand == "VISA"
        assert summary.card_last4 == "4242"
        assert summary.expiry == "12/2030"

    def test_parses_mastercard(self) -> None:
        text = (
            "MASTERCARD ending in 0331  |  Expires 12/2030\n"
            "Last updated: 5/10/2026, 1:00:13 PM"
        )
        page = _account_page_with_summary_text("payment-saved-info", text)
        summary = page.read_payment_summary()
        assert summary.brand == "MASTERCARD"
        assert summary.card_last4 == "0331"
