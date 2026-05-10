"""Base Page Object: shared scaffolding for all pages in the browser flow.

Each concrete page (Login, MFA, Account) subclasses BasePage and exposes
domain methods like `sign_in()` or `update_banking()`. Selectors stay
inside the page class; the runner only sees high-level operations.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from razi_challenge.logging_setup import get_logger

if TYPE_CHECKING:
    from pathlib import Path

    from playwright.sync_api import Locator, Page
# Default timeout for any single wait/action. Playwright auto-waits, but
# we bound it so a hung page doesn't freeze the script.
DEFAULT_TIMEOUT_MS = 15_000


class BasePage:
    """Common helpers for Page Objects.

    Subclasses should define their selectors as class-level constants
    and expose semantic methods that operate on them.
    """

    def __init__(self, page: Page) -> None:
        self._page = page
        self._log = get_logger(self.__class__.__name__)

    # ---- Selector helpers ----

    def locator(self, selector: str) -> Locator:
        """Return a Playwright locator for the given selector.

        Locators are lazy: they re-query on each action, which avoids
        StaleElement-style flakiness.
        """
        return self._page.locator(selector)

    def by_test_id(self, test_id: str) -> Locator:
        """Return a locator for an element with the given data-testid."""
        return self._page.locator(f'[data-testid="{test_id}"]')

    # ---- Waits ----

    def wait_for_url_contains(self, fragment: str, *, timeout_ms: int = DEFAULT_TIMEOUT_MS) -> None:
        """Wait until the current URL contains the given substring."""
        self._page.wait_for_url(f"**{fragment}**", timeout=timeout_ms)

    def wait_for_visible(self, selector: str, *, timeout_ms: int = DEFAULT_TIMEOUT_MS) -> None:
        """Wait until an element matching `selector` is visible."""
        self._page.locator(selector).wait_for(state="visible", timeout=timeout_ms)

    # ---- Diagnostics ----

    def screenshot(self, output_dir: Path, name: str) -> Path:
        """Save a full-page screenshot. Useful for failure artifacts."""
        output_dir.mkdir(parents=True, exist_ok=True)
        path = output_dir / f"{name}.png"
        self._page.screenshot(path=str(path), full_page=True)
        self._log.debug("screenshot_saved", path=str(path))
        return path
