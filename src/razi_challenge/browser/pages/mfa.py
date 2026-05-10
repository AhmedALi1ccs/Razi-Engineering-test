"""MFAPage: the OTP challenge that follows a successful login."""

from __future__ import annotations

from razi_challenge.browser.pages.base import BasePage

# input-otp library: the visible 4-box widget is backed by a single
# hidden input with this attribute. It's the library's stable API.
_OTP_INPUT = 'input[data-input-otp="true"]'
_VERIFY_BUTTON = 'form button[type="submit"]'
_HEADING = 'h1:has-text("Verify your identity")'


class MFAPage(BasePage):
    """Page Object for the 4-digit OTP step.

    The challenge runs at the same /login URL as the credential page;
    we discriminate by looking for the 'Verify your identity' heading.
    """

    def is_displayed(self, *, timeout_ms: int = 10_000) -> bool:
        """Return True if the MFA challenge is currently visible."""
        try:
            self.wait_for_visible(_HEADING, timeout_ms=timeout_ms)
        except Exception:
            return False
        return True

    def submit_code(self, code: str) -> None:
        """Type the OTP code and submit.

        The verify button is disabled until 4 digits are entered, so we
        wait for it to become enabled before clicking.
        """
        self._log.info("submitting_mfa_code", digits=len(code))
        otp_input = self.locator(_OTP_INPUT)
        otp_input.click()
        otp_input.press_sequentially(code, delay=30)

        verify = self.locator(_VERIFY_BUTTON)
        verify.wait_for(state="visible")
        # The button has `disabled` until 4 valid digits are entered;
        # Playwright's auto-wait on .click() handles the transition,
        # but we make it explicit for clarity in logs.
        self._page.wait_for_function(
            "() => !document.querySelector('form button[type=\"submit\"]').disabled",
            timeout=5_000,
        )
        verify.click()
        self._log.debug("mfa_form_submitted")
