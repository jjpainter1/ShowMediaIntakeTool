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


# The JSON note stays at the start of the file. Windows locks are mandatory
# for the byte range they cover, so the lock lives past the note. A second
# process can then read who started the copy. 4096 is far past any note we write.
LOCK_REGION_OFFSET = 4096


def _lock_path(show_root: Path) -> Path:
    return show_root / "Media" / "_LOGS" / ".intake.lock"


def _format_when(raw: str) -> str:
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return ""
    clock = parsed.strftime("%I:%M %p").lstrip("0")
    return clock


def _read_lock_note(path: Path) -> bytes:
    """Read the note and stop before the locked byte.

    A buffered read asks for 8 KB even when the caller wants less, and that
    span includes the lock at LOCK_REGION_OFFSET. Windows then refuses the
    whole read. Unbuffered, and never requesting that byte, is what works.
    """
    try:
        handle = path.open("rb", buffering=0)
    except OSError:
        return b""
    try:
        chunks: list[bytes] = []
        remaining = LOCK_REGION_OFFSET
        while remaining > 0:
            try:
                piece = handle.read(remaining)
            except OSError:
                break
            if not piece:
                break
            if len(piece) > remaining:
                piece = piece[:remaining]
            chunks.append(piece)
            remaining -= len(piece)
        return b"".join(chunks)
    finally:
        handle.close()


def _read_lock_info(path: Path) -> dict:
    """Read the note at the start of the lock file, not the locked byte."""
    blob = _read_lock_note(path)
    # Windows append mode used to ignore seek() and write the lock NUL in
    # front of the JSON. Keep reading a file that still looks like that.
    text = blob.strip(b"\x00").decode("utf-8", errors="replace").strip()
    if not text:
        return {}
    try:
        value, _end = json.JSONDecoder().raw_decode(text)
    except json.JSONDecodeError:
        return {}
    return value if isinstance(value, dict) else {}


def _busy_message(path: Path) -> str:
    info = _read_lock_info(path)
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


def _ensure_lock_byte(handle) -> None:
    """Make sure the lock byte exists without touching the note in front of it."""
    handle.seek(0, os.SEEK_END)
    if handle.tell() <= LOCK_REGION_OFFSET:
        handle.seek(LOCK_REGION_OFFSET)
        handle.write(b"\0")
        handle.flush()


def _write_lock_note(handle, payload: dict) -> None:
    blob = json.dumps(payload).encode("utf-8")
    if len(blob) >= LOCK_REGION_OFFSET:
        raise RuntimeError("Intake lock note does not fit in front of the lock byte")
    handle.seek(0)
    handle.write(blob)
    handle.write(b"\n")
    handle.flush()


def _try_lock(handle) -> None:
    if os.name == "nt":
        import msvcrt

        _ensure_lock_byte(handle)
        handle.seek(LOCK_REGION_OFFSET)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        return
    import fcntl

    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


def _unlock(handle) -> None:
    if os.name == "nt":
        import msvcrt

        try:
            handle.seek(LOCK_REGION_OFFSET)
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
    # r+b, not append. On Windows, append mode ignores seek() for writes, so
    # the lock NUL and the JSON note both land at the start of the file.
    if not path.exists():
        path.touch()
    handle = path.open("r+b")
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
        _write_lock_note(handle, payload)
        yield
    finally:
        _unlock(handle)
        handle.close()
