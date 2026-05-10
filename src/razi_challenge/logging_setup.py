"""Structured logging setup using structlog.

Provides JSON output suitable for log aggregators in CI/production, with
a console-friendly fallback when running interactively. Sensitive values
(passwords, tokens, card numbers) are scrubbed before they hit the log.
"""

from __future__ import annotations

import logging
import sys
from typing import TYPE_CHECKING, Any

import structlog
from structlog.types import EventDict  # noqa: TC002 - used at runtime by structlog

if TYPE_CHECKING:
    from structlog.types import Processor
# Field names whose values should never appear in logs in plaintext.
_SENSITIVE_KEYS = frozenset(
    {
        "password",
        "razi_password",
        "mfa_code",
        "razi_mfa_code",
        "cvc",
        "razi_card_cvc",
        "card_number",
        "razi_card_number",
        "token",
        "access_token",
        "bearer",
        "authorization",
        "account_number",
        "razi_bank_account",
    }
)


def _redact_sensitive(_logger: Any, _method_name: str, event_dict: EventDict) -> EventDict:
    """Replace any sensitive value with '***REDACTED***'."""
    for key in list(event_dict.keys()):
        if key.lower() in _SENSITIVE_KEYS:
            event_dict[key] = "***REDACTED***"
    return event_dict


def configure_logging(level: str = "INFO", *, json_logs: bool = False) -> None:
    """Configure structlog and the stdlib logging module.

    Args:
        level: Standard logging level name (DEBUG, INFO, WARNING, ERROR).
        json_logs: If True, emit JSON. Otherwise, human-readable colored output.
    """
    log_level = getattr(logging, level.upper(), logging.INFO)

    # Stdlib logging baseline: structlog wraps it, but third-party libs
    # (httpx, playwright) log via stdlib, so we configure both.
    logging.basicConfig(
        format="%(message)s",
        stream=sys.stderr,
        level=log_level,
    )

    shared_processors: list[Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        _redact_sensitive,
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]

    renderer: Processor = (
        structlog.processors.JSONRenderer()
        if json_logs
        else structlog.dev.ConsoleRenderer(colors=True)
    )

    structlog.configure(
        processors=[*shared_processors, renderer],
        wrapper_class=structlog.make_filtering_bound_logger(log_level),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(file=sys.stderr),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str | None = None) -> structlog.stdlib.BoundLogger:
    """Return a structlog logger bound with the given name."""
    return structlog.get_logger(name)  # type: ignore[no-any-return]
