"""Atomic text writes for show config and other small JSON files."""

from __future__ import annotations

import os
import secrets
import shutil
import time
from pathlib import Path

_REPLACE_ATTEMPTS = 5
_REPLACE_PAUSE_SEC = 0.1


def _busy_message(path: Path) -> str:
    if path.name == "show_config.json":
        return (
            "Couldn't save show_config.json because another program is using it. "
            "Your changes are still on screen — close the other program and press Save again. "
            "The previous version was not changed."
        )
    return (
        f"Couldn't save {path.name} because another program is using it. "
        "Close the other program and try again. The previous version was not changed."
    )


def _clean_stray_parts(path: Path) -> None:
    """Remove leftover part files from an interrupted save of *path*."""
    if not path.parent.is_dir():
        return
    prefix = path.name + "."
    for entry in path.parent.iterdir():
        if not entry.is_file():
            continue
        if entry.name.startswith(prefix) and entry.name.endswith(".smit-part"):
            try:
                entry.unlink()
            except OSError:
                pass


def _cleanup(tmp_path: Path) -> None:
    try:
        tmp_path.unlink(missing_ok=True)
    except OSError:
        pass


def _maybe_fault() -> None:
    if os.environ.get("SMIT_ENABLE_FAULTS") == "1" and os.environ.get("SMIT_FAULT") == "config_before_replace":
        os._exit(1)


def atomic_write_text(path: Path, text: str, *, keep_backup: bool = False) -> None:
    """Write *text* to *path* via a same-folder temp file and ``os.replace``.

    The existing file is not opened for writing until the replace. When
    *keep_backup* is set and *path* already exists, it is copied to
    ``<name>.bak`` first (one generation). ``os.replace`` is retried on
    ``PermissionError`` for Dropbox, antivirus, and editor locks.

    A crash between the temp write and the replace leaves the original file
    untouched. The next successful call removes stray ``*.smit-part`` files
    for this path.

    The fault hook ``SMIT_ENABLE_FAULTS=1`` and ``SMIT_FAULT=config_before_replace``
    exits the process after the temp file is flushed and before the replace.
    It is inert unless both variables are set.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    _clean_stray_parts(path)
    tmp_path = path.parent / f"{path.name}.{secrets.token_hex(4)}.smit-part"
    try:
        with tmp_path.open("w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        _maybe_fault()
        if keep_backup and path.is_file():
            backup = path.with_name(path.name + ".bak")
            shutil.copy2(path, backup)
        last_error: PermissionError | None = None
        for attempt in range(_REPLACE_ATTEMPTS):
            try:
                os.replace(tmp_path, path)
                last_error = None
                break
            except PermissionError as exc:
                last_error = exc
                if attempt < _REPLACE_ATTEMPTS - 1:
                    time.sleep(_REPLACE_PAUSE_SEC)
        if last_error is not None:
            _cleanup(tmp_path)
            from modules.config import ConfigError

            raise ConfigError(_busy_message(path)) from last_error
    except Exception as exc:
        from modules.config import ConfigError

        if isinstance(exc, ConfigError):
            raise
        _cleanup(tmp_path)
        raise
