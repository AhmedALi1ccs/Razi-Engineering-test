"""Unit tests for the runner's verification helpers."""

from __future__ import annotations

import pytest

from razi_challenge.browser.pages.account import BankingSummary, PaymentSummary
from razi_challenge.browser.runner import (
    VerificationError,
    _verify_banking,
    _verify_payment,
)


class TestVerifyBanking:
    def test_passes_when_last4_matches(self) -> None:
        summary = BankingSummary(
            routing_last4="6789",
            account_last4="1234",
            last_updated_text="Last updated: now",
            raw_text="...",
        )
        # No exception = pass
        _verify_banking("123456789", "00000001234", summary)

    def test_fails_on_routing_mismatch(self) -> None:
        summary = BankingSummary(
            routing_last4="0000",
            account_last4="1234",
            last_updated_text="...",
            raw_text="...",
        )
        with pytest.raises(VerificationError, match="routing"):
            _verify_banking("123456789", "00000001234", summary)

    def test_fails_on_account_mismatch(self) -> None:
        summary = BankingSummary(
            routing_last4="6789",
            account_last4="0000",
            last_updated_text="...",
            raw_text="...",
        )
        with pytest.raises(VerificationError, match="account"):
            _verify_banking("123456789", "00000001234", summary)


class TestVerifyPayment:
    def test_passes_when_last4_and_expiry_match(self) -> None:
        summary = PaymentSummary(
            brand="VISA",
            card_last4="4242",
            expiry="12/2030",
            last_updated_text="...",
            raw_text="...",
        )
        _verify_payment("4242424242424242", "12", "2030", summary)

    def test_passes_when_month_is_unpadded(self) -> None:
        # Tests the int(month):02d normalization in the runner.
        summary = PaymentSummary(
            brand="VISA",
            card_last4="4242",
            expiry="07/2030",
            last_updated_text="...",
            raw_text="...",
        )
        _verify_payment("4242424242424242", "7", "2030", summary)

    def test_fails_on_card_mismatch(self) -> None:
        summary = PaymentSummary(
            brand="VISA",
            card_last4="0000",
            expiry="12/2030",
            last_updated_text="...",
            raw_text="...",
        )
        with pytest.raises(VerificationError, match="last4"):
            _verify_payment("4242424242424242", "12", "2030", summary)

    def test_fails_on_expiry_mismatch(self) -> None:
        summary = PaymentSummary(
            brand="VISA",
            card_last4="4242",
            expiry="11/2030",
            last_updated_text="...",
            raw_text="...",
        )
        with pytest.raises(VerificationError, match="expiry"):
            _verify_payment("4242424242424242", "12", "2030", summary)
