"""Per-show lock shared by the GUI backend and the CLI.

The lock file lives at ``Media/_LOGS/.intake.lock``. The operating system
releases it if the process dies, so a crash cannot leave a stale lock.
"""

from __future__ import annotations

import json
import os
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Iterator


class IntakeBusyError(Exception):
    """Another intake is already copying into this show."""


def _lock_path(show_root: Path) -> Path:
    return show_root / "Media" / "_LOGS" / ".intake.lock"


def _format_when(raw: str) -> str:
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return ""
    clock = parsed.strftime("%I:%M %p").lstrip("0")
    return clock


def _busy_message(path: Path) -> str:
    info: dict = {}
    try:
        info = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeError):
        info = {}
    if not isinstance(info, dict):
        info = {}
    who = str(info.get("who") or "").strip()
    started = _format_when(str(info.get("started_at") or ""))
    if who and started:
        return (
            f"Another copy is already running into this show (started {started} from the {who}). "
            "Wait for it to finish, then scan again."
        )
    if who:
        return (
            f"Another copy is already running into this show (from the {who}). "
            "Wait for it to finish, then scan again."
        )
    return (
        "Another copy is already running into this show. "
        "Wait for it to finish, then scan again."
    )


def _try_lock(handle) -> None:
    if os.name == "nt":
        import msvcrt

        handle.seek(0)
        if handle.read(1) == b"":
            handle.write(b"\n")
            handle.flush()
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        return
    import fcntl

    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


def _unlock(handle) -> None:
    if os.name == "nt":
        import msvcrt

        try:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        return
    import fcntl

    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass


@contextmanager
def show_intake_lock(show_root: Path, who: str = "GUI") -> Iterator[None]:
    """Hold the show's intake lock. Raise :class:`IntakeBusyError` if it is taken."""
    path = _lock_path(show_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open("a+b")
    try:
        try:
            _try_lock(handle)
        except OSError as exc:
            raise IntakeBusyError(_busy_message(path)) from exc
        payload = {
            "pid": os.getpid(),
            "started_at": datetime.now().isoformat(timespec="seconds"),
            "who": who,
        }
        handle.seek(0)
        handle.truncate()
        handle.write(json.dumps(payload).encode("utf-8"))
        handle.flush()
        yield
    finally:
        _unlock(handle)
        handle.close()
