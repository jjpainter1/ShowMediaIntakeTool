"""Refuse files that are still being written, and skip partial download names.

One source for this rule. The window is a constant so production always waits
the same length of time. Tests pass their own window and sleep.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger("smit.stability")

# One pause for the whole delivery, not per file.
STABILITY_WINDOW_SEC = 2.0

STILL_BEING_WRITTEN = (
    "Still being written. Run intake again when the transfer finishes."
)

# Shown where a destination would be. The file is not copied anywhere.
LEFT_IN_DROP = "(left in drop)"

# Incomplete downloads. Matched on the file name, case-insensitive.
_PARTIAL_SUFFIXES = frozenset({".tmp", ".part", ".crdownload"})
_PARTIAL_PREFIX = "~$"
_DROPBOX_CACHE = ".dropbox.cache"


@dataclass(frozen=True)
class FileSample:
    size: int
    mtime_ns: int


@dataclass(frozen=True)
class StabilityResult:
    """stable False means the file changed during the window and must not be copied."""

    stable: bool
    reason: str | None = None
    detail: str = ""


def is_partial_or_temp(path: Path) -> bool:
    """True for names that are a download or an editor temp, not a delivery file."""
    name = path.name
    if name.lower().startswith(_PARTIAL_PREFIX):
        return True
    if path.suffix.lower() in _PARTIAL_SUFFIXES:
        return True
    for part in path.parts:
        if part.lower() == _DROPBOX_CACHE:
            return True
    return False


def _sample(path: Path) -> FileSample | None:
    try:
        stat = path.stat()
    except OSError as exc:
        logger.info("Could not read size for %s: %s", path, exc)
        return None
    return FileSample(stat.st_size, stat.st_mtime_ns)


def assess_stability(
    paths: list[Path],
    *,
    window_sec: float | None = None,
    sleep: Callable[[float], None] | None = None,
) -> dict[str, StabilityResult]:
    """Compare size and mtime across one short window.

    Keys are str(path), matching FilePlan source paths. A file that cannot be
    stat'd is left as stable here; the copy step reports a missing file itself.
    An empty list does not sleep.
    """
    if not paths:
        return {}
    window = STABILITY_WINDOW_SEC if window_sec is None else window_sec
    pause = sleep if sleep is not None else time.sleep
    before = {str(path): _sample(path) for path in paths}
    pause(window)
    after = {str(path): _sample(path) for path in paths}

    results: dict[str, StabilityResult] = {}
    for key, first in before.items():
        second = after.get(key)
        if first is None or second is None:
            results[key] = StabilityResult(
                stable=True,
                detail="size could not be read; the copy step will report a missing file",
            )
            continue
        if first != second:
            detail = (
                f"size {first.size} -> {second.size}, "
                f"mtime_ns {first.mtime_ns} -> {second.mtime_ns}"
            )
            logger.info("File still changing path=%s %s", key, detail)
            results[key] = StabilityResult(
                stable=False,
                reason=STILL_BEING_WRITTEN,
                detail=detail,
            )
            continue
        results[key] = StabilityResult(stable=True, detail="size and modified time held still")
    return results
