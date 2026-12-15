"""Screen editor rules: order, next id, and bulk-add preview.

Run from the repo root: python scripts/test_screen_editor.py
"""

from __future__ import annotations

import json
import logging
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi import HTTPException

from backend.routes.shows import next_screen_token, preview_screen_range
from backend.routes.shows import NextTokenBody, PreviewRangeBody
from modules.config import (
    FILENAME_SAFE,
    SCREEN_ID_TOO_LONG,
    ConfigInvalidError,
    load_config,
    save_config,
    validate_config,
)
from modules.logsetup import unexpected_error_message
from modules.screen_editor import (
    ScreenEditorError,
    preview_range,
    reduce_aspect,
    suggest_next_token,
)


def _valid_config(screens: list[dict] | None = None) -> dict:
    return {
        "schema_version": 2,
        "preset": "pixera",
        "show_name": "WallTest",
        "show_date": "2026-12-14",
        "operator": {"company_name": "Co", "name": "Op", "email": "op@test.com"},
        "expected_specs": {
            "framerate": 30,
            "color_space": "bt709",
            "color_range": "tv",
            "audio_sample_rate": 48000,
            "audio_channels": 2,
        },
        "expected_codecs": ["prores_422_hq"],
        "preferred_codecs": ["prores_422_hq"],
        "screens": screens
        if screens is not None
        else [
            {"id": "SCR02", "name": "Right", "resolution": "1920x1080"},
            {"id": "SCR01", "name": "Left", "resolution": "3840x1080"},
        ],
        "validation_strictness": {
            "resolution": "strict",
            "framerate": "strict",
            "codec": "strict",
            "codec_flavor": "warn",
            "color_space": "warn",
            "color_range": "warn",
            "audio_sample_rate": "info",
            "audio_channels": "info",
        },
        "intake": {"mode": "routed"},
        "output_specs": {"mode": "uniform"},
        "delivery": {},
        "filename_convention": {"enabled": False},
    }


def test_next_token_increments_and_skips() -> None:
    assert suggest_next_token(["SCR01", "SCR04"], "SCR04") == "SCR05"
    assert suggest_next_token(["SCR04", "SCR05"], "SCR04") == "SCR06"
    assert suggest_next_token(["SCR99"], "SCR99") == "SCR100"
    assert suggest_next_token(["SCR004"], "SCR004") == "SCR005"
    assert suggest_next_token(["MAIN", "MAIN2"], "MAIN") == "MAIN3"
    assert suggest_next_token([], "SCR00") == "SCR01"
    assert suggest_next_token(["LED-01"], "LED-01") == "LED-02"
    assert suggest_next_token(["scr04"], "SCR04") == "SCR05"
    assert suggest_next_token(["scr05"], "SCR04") == "SCR06"
    assert suggest_next_token(["SCR05"], "scr04") == "scr06"
    print("PASS  next screen id skips ids that are already in the list")


def test_next_token_refuses_bad_source() -> None:
    for source in ("", "   ", "SCR 04", "SCR/04"):
        try:
            suggest_next_token([], source)
        except ScreenEditorError as exc:
            assert "not found" not in exc.message.lower(), exc.message
            assert exc.message.endswith(".")
        else:
            raise AssertionError(f"expected a refusal for {source!r}")
    try:
        suggest_next_token("SCR01", "SCR01")  # type: ignore[arg-type]
    except ScreenEditorError as exc:
        assert "list" in exc.message.lower()
    else:
        raise AssertionError("existing ids must be a list")
    print("PASS  next screen id refuses a source that cannot be saved")


def test_next_token_stops_after_a_full_search() -> None:
    existing = [f"SCR{n:02d}" for n in range(0, 10001)]
    try:
        suggest_next_token(existing, "SCR00")
    except ScreenEditorError as exc:
        assert "10000" in exc.message
    else:
        raise AssertionError("a packed id list should stop the search")
    print("PASS  next screen id stops after 10000 tries")


def test_aspect_ratio() -> None:
    assert reduce_aspect(3840, 1080) == {"width": 32, "height": 9, "label": "32:9"}
    assert reduce_aspect(1920, 1080) == {"width": 16, "height": 9, "label": "16:9"}
    assert reduce_aspect(1080, 1920) == {"width": 9, "height": 16, "label": "9:16"}
    assert reduce_aspect(0, 1080) is None
    assert reduce_aspect(1920, 0) is None
    print("PASS  aspect ratio reduces with the greatest common divisor")


def test_preview_skips_existing_and_canonicalizes() -> None:
    preview = preview_range(
        existing_ids=["SCR03", " SCR05 "],
        start=" SCR01 ",
        end="SCR05",
        resolution="3840×1080",
        framerate=30,
        codecs=["prores_422_hq"],
    )
    assert preview["resolution"] == "3840x1080"
    assert preview["aspect"] == {"width": 32, "height": 9, "label": "32:9"}
    assert preview["create_count"] == 3
    assert preview["skip_count"] == 2
    by_id = {row["id"]: row for row in preview["rows"]}
    assert [row["id"] for row in preview["rows"]] == ["SCR01", "SCR02", "SCR03", "SCR04", "SCR05"]
    assert by_id["SCR03"]["skipped"] is True
    assert "already in this show" in by_id["SCR03"]["reason"]
    assert "not found" not in by_id["SCR03"]["reason"].lower()
    assert by_id["SCR01"]["skipped"] is False
    assert preview["codecs"] == ["prores_422_hq"]
    assert preview["framerate"] == 30
    print("PASS  bulk preview skips existing ids and canonicalizes resolution")


def test_preview_single_and_blank_resolution() -> None:
    one = preview_range(["SCR01"], "SCR02", "SCR02", "", None, [])
    assert one["create_count"] == 1
    assert one["resolution"] == ""
    assert one["aspect"] is None
    assert one["framerate"] is None
    full = preview_range(["SCR01"], "SCR01", "SCR01", "1920x1080", 24, [])
    assert full["create_count"] == 0
    assert full["skip_count"] == 1
    print("PASS  a one-id range and a blank resolution are allowed")


def test_preview_refusals() -> None:
    cases = [
        (["SCR01"], "SCR12", "SCR01", "1920x1080", 30, [], "higher"),
        (["SCR01"], "SCR01", "LED12", "1920x1080", 30, [], "same name"),
        (["SCR01"], "scr01", "SCR12", "1920x1080", 30, [], "same name"),
        (["SCR01"], "SCR", "SCR12", "1920x1080", 30, [], "number"),
        ([], "SCR01", "SCR12", "nope", 30, [], "1920x1080"),
        ([], "SCR01", "SCR12", "0x1080", 30, [], "1 to 32768"),
        ([], "SCR01", "SCR12", "1920x1080", 0, [], "1 to 240"),
        ([], "SCR01", "SCR12", "1920x1080", True, [], "1 to 240"),
        ([], "SCR01", "SCR12", "1920x1080", 30, ["ProRes HQ"], "codec"),
        ([], "SCR01", "SCR250", "1920x1080", 30, [], "200"),
    ]
    for existing, start, end, resolution, fps, codecs, needle in cases:
        try:
            preview_range(existing, start, end, resolution, fps, codecs)
        except ScreenEditorError as exc:
            assert needle.lower() in exc.message.lower(), (needle, exc.message)
            assert "not found" not in exc.message.lower()
            assert "bad gateway" not in exc.message.lower()
        else:
            raise AssertionError(f"expected refusal containing {needle!r} for {start}-{end}")
    print("PASS  bulk preview refuses a range that cannot be saved")


def test_preview_uppercase_x_and_padding_growth() -> None:
    preview = preview_range([], "SCR98", "SCR101", "1920X1080", 29.97, ["notchlc"])
    assert preview["resolution"] == "1920x1080"
    assert [row["id"] for row in preview["rows"]] == ["SCR98", "SCR99", "SCR100", "SCR101"]
    assert preview["framerate"] == 29.97
    print("PASS  padding grows when the number no longer fits")


def test_save_preserves_order_and_other_keys() -> None:
    original = _valid_config()
    with tempfile.TemporaryDirectory() as tmp:
        show = Path(tmp)
        save_config(show, original)
        written = json.loads((show / "show_config.json").read_text(encoding="utf-8"))
        assert [screen["id"] for screen in written["screens"]] == ["SCR02", "SCR01"]
        assert "order" not in written
        loaded = load_config(show)
        assert [screen.id for screen in loaded.screens] == ["SCR02", "SCR01"]
        flipped = json.loads(json.dumps(original))
        flipped["screens"] = list(reversed(flipped["screens"]))
        save_config(show, flipped)
        again = json.loads((show / "show_config.json").read_text(encoding="utf-8"))
        assert [screen["id"] for screen in again["screens"]] == ["SCR01", "SCR02"]
        again_screens = again.pop("screens")
        original_screens = json.loads(json.dumps(original))
        original_screens.pop("screens")
        assert again == original_screens
        assert again_screens[0]["name"] == "Left"
    print("PASS  saving a reordered config changes screen order and nothing else")


def _capture_logs():
    records: list[logging.LogRecord] = []

    class ListHandler(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            records.append(record)

    logger = logging.getLogger("smit.screens")
    handler = ListHandler()
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    return logger, handler, records


def test_routes_return_plain_sentences_and_log() -> None:
    logger, handler, records = _capture_logs()
    try:
        suggested = next_screen_token(NextTokenBody(existing_ids=["SCR04"], source_id="SCR04"))
        assert suggested == {"token": "SCR05"}
        preview = preview_screen_range(
            PreviewRangeBody(
                existing_ids=["SCR02"],
                start="SCR01",
                end="SCR03",
                resolution="1920x1080",
                framerate=30,
                codecs=["prores_422_hq"],
            )
        )
        assert preview["create_count"] == 2
        assert preview["skip_count"] == 1
        try:
            preview_screen_range(
                PreviewRangeBody(
                    existing_ids=[],
                    start="SCR05",
                    end="SCR01",
                    resolution="1920x1080",
                    framerate=30,
                    codecs=[],
                )
            )
        except HTTPException as exc:
            assert exc.status_code == 400
            assert isinstance(exc.detail, str)
            assert "higher" in exc.detail.lower()
        else:
            raise AssertionError("a backwards range should be HTTP 400")
        messages = " ".join(record.getMessage() for record in records)
        assert "SCR05" in messages
        assert "SCR01" in messages
    finally:
        logger.removeHandler(handler)
    print("PASS  screen routes log the result and refuse with a plain 400")


def test_route_hides_unexpected_errors() -> None:
    logger, handler, records = _capture_logs()
    try:
        with patch(
            "backend.routes.shows.suggest_next_token",
            side_effect=RuntimeError("disk exploded"),
        ):
            try:
                next_screen_token(NextTokenBody(existing_ids=[], source_id="SCR01"))
            except HTTPException as exc:
                assert exc.status_code == 400
                assert exc.detail == unexpected_error_message("suggesting the next screen id")
                assert "disk exploded" not in str(exc.detail)
            else:
                raise AssertionError("an unexpected error should become a plain 400")
        assert any(record.exc_info for record in records)
    finally:
        logger.removeHandler(handler)
    print("PASS  an unexpected screen-editor error stays in the log")


def test_casefold_skip_and_save() -> None:
    preview = preview_range(["scr03"], "SCR01", "SCR04", "1920x1080", 30, [])
    by_id = {row["id"]: row for row in preview["rows"]}
    assert by_id["SCR03"]["skipped"] is True
    assert (
        by_id["SCR03"]["reason"]
        == "scr03 and SCR03 would share a folder on Windows. Rename one."
    )
    assert by_id["SCR01"]["skipped"] is False
    data = _valid_config(
        [
            {"id": "SCR04", "name": "A", "resolution": "1920x1080"},
            {"id": "scr04", "name": "B", "resolution": "1920x1080"},
        ]
    )
    try:
        validate_config(data)
    except ConfigInvalidError as exc:
        assert str(exc) == "SCR04 and scr04 would share a folder on Windows. Rename one."
    else:
        raise AssertionError("case-only ids should be refused on save")
    exact = _valid_config(
        [
            {"id": "SCR04", "name": "A", "resolution": "1920x1080"},
            {"id": "SCR04", "name": "B", "resolution": "1920x1080"},
        ]
    )
    try:
        validate_config(exact)
    except ConfigInvalidError as exc:
        assert str(exc) == "Duplicate screen id: 'SCR04'"
    else:
        raise AssertionError("an exact duplicate id should still be named")
    print("PASS  ids that differ only by case share a Windows folder")


def test_id_length_resolution_bounds_and_newline() -> None:
    huge = "1" * 5000
    try:
        suggest_next_token([], huge)
    except ScreenEditorError as exc:
        assert exc.message == SCREEN_ID_TOO_LONG
        assert "Traceback" not in exc.message
        assert "limit" not in exc.message.lower()
    else:
        raise AssertionError("a 5000-digit id should be a plain refusal")
    try:
        preview_range([], huge, huge, "1920x1080", 30, [])
    except ScreenEditorError as exc:
        assert exc.message == SCREEN_ID_TOO_LONG
    else:
        raise AssertionError("a huge range id should be a plain refusal")
    try:
        next_screen_token(NextTokenBody(existing_ids=[], source_id=huge))
    except HTTPException as exc:
        assert exc.status_code == 400
        assert exc.detail == SCREEN_ID_TOO_LONG
    else:
        raise AssertionError("the route should return the length sentence")
    kept = "A" * 63 + "1"
    assert len(kept) == 64
    assert suggest_next_token([], kept) == "A" * 63 + "2"
    try:
        suggest_next_token([], "A" * 65)
    except ScreenEditorError as exc:
        assert exc.message == SCREEN_ID_TOO_LONG
    else:
        raise AssertionError("65 characters should be refused")
    wide = preview_range([], "SCR01", "SCR01", "32768x32768", 30, [])
    assert wide["resolution"] == "32768x32768"
    for bad in ("32769x1080", "1920x0", "1" * 5000 + "x1080"):
        try:
            preview_range([], "SCR01", "SCR01", bad, 30, [])
        except ScreenEditorError as exc:
            assert exc.message == "Resolution width and height have to be from 1 to 32768."
            assert "Traceback" not in exc.message
        else:
            raise AssertionError(f"expected a bounds refusal for {bad}")
    too_wide = _valid_config(
        [{"id": "SCR01", "name": "A", "resolution": "32769x1080"}]
    )
    try:
        validate_config(too_wide)
    except ConfigInvalidError as exc:
        assert str(exc) == "Resolution width and height have to be from 1 to 32768."
    else:
        raise AssertionError("save should refuse a side past 32768")
    edge = _valid_config(
        [{"id": "SCR01", "name": "A", "resolution": "32768x1"}]
    )
    validate_config(edge)
    long_id = _valid_config(
        [{"id": "B" * 65, "name": "A", "resolution": "1920x1080"}]
    )
    try:
        validate_config(long_id)
    except ConfigInvalidError as exc:
        assert str(exc) == SCREEN_ID_TOO_LONG
        assert "B" * 65 not in str(exc)
    else:
        raise AssertionError("save should refuse a 65-character id")
    assert FILENAME_SAFE.fullmatch("SCR01")
    assert FILENAME_SAFE.fullmatch("SCR01\n") is None
    assert FILENAME_SAFE.match("SCR01\n") is None
    newline = _valid_config(
        [{"id": "SCR01\n", "name": "A", "resolution": "1920x1080"}]
    )
    try:
        validate_config(newline)
    except ConfigInvalidError as exc:
        assert "invalid characters" in str(exc).lower()
    else:
        raise AssertionError("a trailing newline is not a screen id")
    print("PASS  screen ids stay within 64 characters and resolutions stay in range")


def main() -> None:
    test_next_token_increments_and_skips()
    test_next_token_refuses_bad_source()
    test_next_token_stops_after_a_full_search()
    test_aspect_ratio()
    test_preview_skips_existing_and_canonicalizes()
    test_preview_single_and_blank_resolution()
    test_preview_refusals()
    test_preview_uppercase_x_and_padding_growth()
    test_save_preserves_order_and_other_keys()
    test_routes_return_plain_sentences_and_log()
    test_route_hides_unexpected_errors()
    test_casefold_skip_and_save()
    test_id_length_resolution_bounds_and_newline()
    print("All screen editor tests passed.")


if __name__ == "__main__":
    main()
