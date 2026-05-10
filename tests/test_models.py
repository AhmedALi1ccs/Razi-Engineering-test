"""Unit tests for Pydantic models in the API layer."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, ClassVar

import pytest
from pydantic import ValidationError as PydanticValidationError

from razi_challenge.api.models import (
    BankingRequest,
    PaymentRequest,
)


class TestBankingRequest:
    def test_valid(self) -> None:
        req = BankingRequest(routing_number="123456789", account_number="0001234")
        assert req.routing_number == "123456789"
        assert req.account_number == "0001234"

    @pytest.mark.parametrize("routing", ["12345678", "1234567890", "12345678a", ""])
    def test_invalid_routing_rejected(self, routing: str) -> None:
        with pytest.raises(PydanticValidationError):
            BankingRequest(routing_number=routing, account_number="0001234")

    @pytest.mark.parametrize(
        "account",
        [
            "123",  # too short
            "1" * 18,  # too long
            "123abc456",  # non-digit
            "",
        ],
    )
    def test_invalid_account_rejected(self, account: str) -> None:
        with pytest.raises(PydanticValidationError):
            BankingRequest(routing_number="123456789", account_number=account)


class TestPaymentRequest:
    _BASE: ClassVar[dict[str, Any]] = {
        "cardholder_name": "Test User",
        "card_number": "4242424242424242",
        "exp_month": 12,
        "exp_year": 2030,
        "cvc": "123",
    }

    def test_valid(self) -> None:
        req = PaymentRequest(**self._BASE)
        assert req.card_number == "4242424242424242"
        assert req.exp_month == 12

    def test_non_luhn_card_rejected(self) -> None:
        bad = {**self._BASE, "card_number": "4242424242424241"}
        with pytest.raises(PydanticValidationError) as exc:
            PaymentRequest(**bad)
        assert "luhn" in str(exc.value).lower()

    @pytest.mark.parametrize("cvc", ["12", "12345", "abc", ""])
    def test_invalid_cvc_rejected(self, cvc: str) -> None:
        bad = {**self._BASE, "cvc": cvc}
        with pytest.raises(PydanticValidationError):
            PaymentRequest(**bad)

    @pytest.mark.parametrize("month", [0, 13, -1, 100])
    def test_invalid_month_rejected(self, month: int) -> None:
        bad = {**self._BASE, "exp_month": month}
        with pytest.raises(PydanticValidationError):
            PaymentRequest(**bad)

    def test_expiry_is_future_true_for_future(self) -> None:
        req = PaymentRequest(**self._BASE)
        ref = datetime(2025, 1, 1, tzinfo=UTC)
        assert req.expiry_is_future(now=ref) is True

    def test_expiry_is_future_false_for_past(self) -> None:
        req = PaymentRequest(**self._BASE)
        ref = datetime(2099, 12, 1, tzinfo=UTC)  # well after exp 12/2030
        assert req.expiry_is_future(now=ref) is False

    def test_expiry_is_future_true_for_current_month(self) -> None:
        req = PaymentRequest(**{**self._BASE, "exp_year": 2030, "exp_month": 6})
        ref = datetime(2030, 6, 15, tzinfo=UTC)
        assert req.expiry_is_future(now=ref) is True
