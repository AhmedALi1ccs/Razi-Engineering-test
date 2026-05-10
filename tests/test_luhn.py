"""Unit tests for the Luhn algorithm."""

from __future__ import annotations

import pytest

from razi_challenge.api.models import _passes_luhn


class TestLuhn:
    @pytest.mark.parametrize(
        "card",
        [
            "4242424242424242",  # Visa test
            "4111111111111111",  # Visa test (Stripe)
            "5555555555554444",  # Mastercard test
            "378282246310005",  # Amex test (15 digits)
            "6011111111111117",  # Discover test
        ],
    )
    def test_known_valid_cards_pass(self, card: str) -> None:
        assert _passes_luhn(card) is True

    @pytest.mark.parametrize(
        "card",
        [
            "4242424242424241",  # one digit off from a valid card
            "1234567890123456",  # arbitrary digits
            "0000000000000001",  # mostly zeros, last digit non-zero
            "9999999999999999",  # all nines
        ],
    )
    def test_invalid_cards_fail(self, card: str) -> None:
        assert _passes_luhn(card) is False

    def test_all_zeros_passes(self) -> None:
        # Edge case: 0000... is technically valid by Luhn (sum=0). Documents
        # the algorithm's behavior; real validators reject this separately.
        assert _passes_luhn("0000000000000000") is True
