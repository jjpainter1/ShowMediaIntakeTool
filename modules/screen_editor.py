"""Rules for the Config screens editor.

The GUI asks these functions which id to suggest and which ids a range
would add. It does not keep a second copy of the rules.
"""

from __future__ import annotations

import math
import re

from modules.config import (
    FILENAME_SAFE,
    MAX_SCREEN_ID_LENGTH,
    SCREEN_ID_TOO_LONG,
    parse_resolution,
    resolution_problem,
    windows_screen_folder_clash,
)

_TOKEN_RE = re.compile(r"^(.*?)(\d+)$")
_CODEC_RE = re.compile(r"^[A-Za-z0-9_]+$")
_MAX_ATTEMPTS = 10000
_MAX_RANGE = 200
_MAX_FPS = 240


class ScreenEditorError(Exception):
    """The editor asked for an id or a range that cannot be used."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def _id_index(existing_ids: object) -> dict[str, str]:
    """Map casefold(id) to the first spelling already in the list.

    Windows folders treat those spellings as the same name.
    """
    if not isinstance(existing_ids, list):
        raise ScreenEditorError("The screen list sent to the editor was not a list.")
    ids: dict[str, str] = {}
    for item in existing_ids:
        if not isinstance(item, str):
            raise ScreenEditorError("Each screen id has to be text.")
        text = item.strip()
        if not text:
            continue
        folded = text.casefold()
        if folded not in ids:
            ids[folded] = text
    return ids


def _reject_overlong(token: str) -> None:
    if len(token) > MAX_SCREEN_ID_LENGTH:
        raise ScreenEditorError(SCREEN_ID_TOO_LONG)


def _usable_id(token: str) -> str:
    text = token.strip()
    if not text:
        raise ScreenEditorError("Pick a screen id to copy, like SCR04.")
    _reject_overlong(text)
    if FILENAME_SAFE.fullmatch(text) is None:
        raise ScreenEditorError(
            f"{text} isn't a usable screen id. Use letters, digits, hyphens, and underscores."
        )
    return text


def _split_numbered(token: str) -> tuple[str, int, int] | None:
    # Length before int(): a 5000-digit id is a valid Python integer only until
    # the conversion limit, and that failure is a traceback instead of a sentence.
    _reject_overlong(token)
    match = _TOKEN_RE.match(token)
    if not match or not match.group(2):
        return None
    number_text = match.group(2)
    _reject_overlong(number_text)
    return match.group(1), int(number_text), len(number_text)


def format_token(prefix: str, number: int, width: int) -> str:
    """Keep the source padding until the number needs another digit."""
    text = str(number)
    if len(text) < width:
        text = text.zfill(width)
    return f"{prefix}{text}"


def suggest_next_token(existing_ids: object, source_id: object) -> str:
    """Return the next free id after source_id."""
    if not isinstance(source_id, str):
        raise ScreenEditorError("The screen id to copy has to be text.")
    existing = _id_index(existing_ids)
    source = _usable_id(source_id)
    numbered = _split_numbered(source)
    if numbered is None:
        for step in range(2, _MAX_ATTEMPTS + 2):
            candidate = f"{source}{step}"
            _reject_overlong(candidate)
            if candidate.casefold() not in existing and FILENAME_SAFE.fullmatch(candidate):
                return candidate
        raise ScreenEditorError(
            "Couldn't find a free screen id after 10000 tries. "
            "Delete an unused id and try again."
        )

    prefix, number, width = numbered
    for step in range(1, _MAX_ATTEMPTS + 1):
        candidate = format_token(prefix, number + step, width)
        _reject_overlong(candidate)
        if FILENAME_SAFE.fullmatch(candidate) is None:
            raise ScreenEditorError(
                f"{candidate} isn't a usable screen id. "
                "Use letters, digits, hyphens, and underscores."
            )
        if candidate.casefold() not in existing:
            return candidate
    raise ScreenEditorError(
        "Couldn't find a free screen id after 10000 tries. Delete an unused id and try again."
    )


def reduce_aspect(width: int, height: int) -> dict | None:
    """Return the reduced width:height, or None when the size has no area."""
    if isinstance(width, bool) or isinstance(height, bool):
        return None
    if not isinstance(width, int) or not isinstance(height, int):
        return None
    if width < 1 or height < 1:
        return None
    divisor = math.gcd(width, height)
    reduced_w = width // divisor
    reduced_h = height // divisor
    return {"width": reduced_w, "height": reduced_h, "label": f"{reduced_w}:{reduced_h}"}


def _canonical_resolution(resolution: object) -> tuple[str, dict | None]:
    if resolution is None:
        return "", None
    if not isinstance(resolution, str):
        raise ScreenEditorError("Resolution should look like 1920x1080.")
    text = resolution.strip()
    if not text:
        return "", None
    problem = resolution_problem(text)
    if problem:
        raise ScreenEditorError(problem)
    parsed = parse_resolution(text)
    if parsed is None:
        raise ScreenEditorError("Resolution should look like 1920x1080.")
    width, height = parsed
    return f"{width}x{height}", reduce_aspect(width, height)


def _framerate(value: object) -> int | float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ScreenEditorError("Frame rate has to be a number from 1 to 240.")
    if value != value or value in (float("inf"), float("-inf")):
        raise ScreenEditorError("Frame rate has to be a number from 1 to 240.")
    if value < 1 or value > _MAX_FPS:
        raise ScreenEditorError("Frame rate has to be a number from 1 to 240.")
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def _codecs(value: object) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ScreenEditorError("Codec defaults have to be a list of codec ids.")
    cleaned: list[str] = []
    for item in value:
        shown = item.strip() if isinstance(item, str) else "that value"
        if not isinstance(item, str) or not _CODEC_RE.match(shown):
            raise ScreenEditorError(
                f"Codec '{shown}' isn't a codec id. "
                "Use the id from Expected Specs, like prores_422_hq."
            )
        cleaned.append(shown)
    return cleaned


def _numbered_end(token: object, role: str) -> tuple[str, str, int, int]:
    if not isinstance(token, str):
        raise ScreenEditorError("Start and end need to be text, like SCR01 and SCR12.")
    text = token.strip()
    if not text:
        raise ScreenEditorError(
            f"Enter a {role} that ends in a number, like SCR01."
        )
    _reject_overlong(text)
    if FILENAME_SAFE.fullmatch(text) is None:
        raise ScreenEditorError(
            f"{text} isn't a usable screen id. Use letters, digits, hyphens, and underscores."
        )
    numbered = _split_numbered(text)
    if numbered is None:
        raise ScreenEditorError(
            f"{text} needs a number at the end, like SCR01, before a range can be built."
        )
    prefix, number, width = numbered
    return text, prefix, number, width


def preview_range(
    existing_ids: object,
    start: object,
    end: object,
    resolution: object,
    framerate: object,
    codecs: object,
) -> dict:
    """Describe every id from start through end, flagging ones already in use."""
    existing = _id_index(existing_ids)
    start_text, start_prefix, start_number, width = _numbered_end(start, "start")
    end_text, end_prefix, end_number, _end_width = _numbered_end(end, "end")
    if start_prefix != end_prefix:
        raise ScreenEditorError(
            "Start and end need the same name before the number. "
            f"{start_text} and {end_text} don't match."
        )
    if end_number < start_number:
        raise ScreenEditorError(
            "The end number has to be the same as the start, or higher."
        )
    count = end_number - start_number + 1
    if count > _MAX_RANGE:
        raise ScreenEditorError(
            f"That range would add {count} screens. Add at most 200 at a time."
        )

    canonical, aspect = _canonical_resolution(resolution)
    rate = _framerate(framerate)
    codec_ids = _codecs(codecs)

    rows: list[dict] = []
    for number in range(start_number, end_number + 1):
        token = format_token(start_prefix, number, width)
        _reject_overlong(token)
        if FILENAME_SAFE.fullmatch(token) is None:
            raise ScreenEditorError(
                f"{token} isn't a usable screen id. "
                "Use letters, digits, hyphens, and underscores."
            )
        known = existing.get(token.casefold())
        if known is None:
            reason = ""
        elif known == token:
            reason = f"{token} is already in this show, so it will be left as it is."
        else:
            reason = windows_screen_folder_clash(known, token)
        exists = known is not None
        rows.append(
            {
                "id": token,
                "exists": exists,
                "skipped": exists,
                "reason": reason,
            }
        )
    skipped = sum(1 for row in rows if row["skipped"])
    return {
        "resolution": canonical,
        "aspect": aspect,
        "framerate": rate,
        "codecs": codec_ids,
        "rows": rows,
        "create_count": len(rows) - skipped,
        "skip_count": skipped,
    }
