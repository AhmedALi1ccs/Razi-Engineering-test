"""LoginPage: the /login screen with email + password + Sign in button."""

from __future__ import annotations

from typing import TYPE_CHECKING

from razi_challenge.browser.pages.base import BasePage

if TYPE_CHECKING:
    from playwright.sync_api import Page


class LoginPage(BasePage):
    """Page Object for the credential entry step.

    The same /login URL also renders the MFA challenge after a successful
    password submit, so we identify "we're on the login form" by the
    presence of the email input rather than by URL alone.
    """

    EMAIL_INPUT = "#email"
    PASSWORD_INPUT = "#password"
    SUBMIT_BUTTON = 'form button[type="submit"]'

    def __init__(self, page: Page, login_url: str) -> None:
        super().__init__(page)
        self._login_url = login_url

    def navigate(self) -> None:
        """Open the login page and wait for the email field to be ready."""
        self._log.info("navigating_to_login", url=self._login_url)
        self._page.goto(self._login_url)
        self.wait_for_visible(self.EMAIL_INPUT)

    def sign_in(self, email: str, password: str) -> None:
        """Fill credentials and submit the form."""
        self._log.info("entering_credentials", email=email)
        self.locator(self.EMAIL_INPUT).fill(email)
        self.locator(self.PASSWORD_INPUT).fill(password)
        self.locator(self.SUBMIT_BUTTON).click()
        self._log.debug("login_form_submitted")
