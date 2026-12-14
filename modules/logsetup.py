"""File logging for Show Media Intake Tool.

Tracebacks go to smit.log. Callers that talk to the operator should use
:func:`unexpected_error_message` instead of ``str(exc)``.
"""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

_LOGGER_NAME = "smit"
_MAX_BYTES = 1_000_000
_BACKUP_COUNT = 5
_configured = False


def log_file_path() -> Path | None:
    """Return the smit.log path, or None when the user-data folder is unavailable."""
    try:
        from modules.paths import get_user_data_root

        return get_user_data_root() / "logs" / "smit.log"
    except OSError:
        return None


def configure_logging() -> None:
    """Attach a rotating file handler once. Safe to call from every entry point."""
    global _configured
    logger = logging.getLogger(_LOGGER_NAME)
    logger.setLevel(logging.INFO)
    if _configured:
        return
    path = log_file_path()
    if path is None:
        if not any(isinstance(h, logging.StreamHandler) for h in logger.handlers):
            logger.addHandler(logging.StreamHandler())
        _configured = True
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(
        path,
        maxBytes=_MAX_BYTES,
        backupCount=_BACKUP_COUNT,
        encoding="utf-8",
    )
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    )
    logger.addHandler(handler)
    _configured = True


def unexpected_error_message(action: str) -> str:
    """One sentence for the GUI. The traceback belongs in smit.log only."""
    path = log_file_path()
    if path is None:
        return f"Something went wrong while {action}. Details are in the log."
    return f"Something went wrong while {action}. Details are in the log: {path}."


def user_message_for_unexpected(exc: BaseException, action: str) -> str:
    """Log *exc* and return a message that does not include it."""
    logging.getLogger(_LOGGER_NAME).error(
        "Unexpected error while %s",
        action,
        exc_info=(type(exc), exc, exc.__traceback__),
    )
    return unexpected_error_message(action)
