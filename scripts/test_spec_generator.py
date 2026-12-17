"""Delivery spec text: per-screen values, audio, color names, and plain errors."""

from __future__ import annotations

import json
import logging
import sys
import tempfile
from pathlib import Path

import docx
from fastapi import HTTPException

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.routes.spec import GenerateSpecBody, generate_spec_endpoint, spec_status_endpoint
from modules.config import ConfigInvalidError, _build_show_config, validate_config
from modules.spec_generator import generate_spec, spec_doc_status, spec_output_filename

_NO_SCREENS = "Add at least one screen in Config before generating the delivery spec."


def _config(**overrides) -> dict:
    data = {
        "schema_version": 2,
        "preset": "pixera",
        "show_name": "AccuracyShow",
        "show_date": "2026-12-14",
        "operator": {"company_name": "Prestige", "name": "Pat", "email": "pat@example.com"},
        "expected_specs": {
            "framerate": 30,
            "color_space": "bt709",
            "color_range": "tv",
            "audio_sample_rate": 48000,
            "audio_channels": 2,
        },
        "expected_codecs": ["prores_422_hq"],
        "preferred_codecs": ["prores_422_hq"],
        "screens": [
            {"id": "SCR01", "name": "HouseLeft", "resolution": "1920x1080"},
            {"id": "SCR02", "name": "HouseRight", "resolution": "3840x2160"},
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
    }
    for key, value in overrides.items():
        data[key] = value
    return data


def _generate(data: dict) -> docx.Document:
    with tempfile.TemporaryDirectory() as tmp:
        path = generate_spec(Path(tmp), _build_show_config(data))
        return docx.Document(str(path))


def _row_value(document: docx.Document, label: str) -> str:
    for table in document.tables:
        for row in table.rows:
            if row.cells[0].text.strip() == label:
                return row.cells[1].text.strip()
    raise AssertionError(f"no row labeled {label}")


def _screen_notes(document: docx.Document, screen_id: str) -> str:
    for row in document.tables[0].rows:
        if row.cells[0].text.strip() == screen_id:
            return row.cells[3].text.strip()
    raise AssertionError(f"no screen row {screen_id}")


def _body(document: docx.Document) -> str:
    parts = [para.text for para in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                parts.append(cell.text)
    return "\n".join(parts)


def test_uniform_screens_state_shared_specs() -> None:
    document = _generate(_config())
    frame = _row_value(document, "Frame Rate")
    color = _row_value(document, "Color Space")
    audio = _row_value(document, "Audio")
    codec = _row_value(document, "Codec")
    assert frame == "30 fps - must match across all deliverables for this show", frame
    assert color == "Rec. 709 - video/legal range (luma 16-235). Not full range", color
    assert audio == (
        "48 kHz, stereo (2.0). Audio extracted at intake - embed in videos, "
        "don't deliver separately"
    ), audio
    assert codec == "ProRes 422 HQ", codec
    assert _screen_notes(document, "SCR01") == ""
    assert _screen_notes(document, "SCR02") == ""
    assert _screen_notes(document, "SCRall") == ""
    body = _body(document)
    assert "see Notes" not in body
    assert "Optional Notes" not in body
    assert "Additional Info goes here" not in body
    assert "24-bit" not in body
    assert "48kHz" not in body
    assert "are not the same content" in body
    assert any(
        "See attached screen diagram" in para.text for para in document.paragraphs
    )
    print("PASS  uniform screens state the shared specs and leave Notes blank")


def test_sample_rates_and_color_names() -> None:
    cases = [
        (44100, "bt2020nc", "pc", 16, "44.1 kHz", "Rec. 2020 (NCL)", "full range", "16-bit"),
        (48000, "bt709", "tv", None, "48 kHz", "Rec. 709", "video/legal range", None),
        (96000, "smpte432", "tv", 24, "96 kHz", "Display P3", "video/legal range", "24-bit"),
        (48000, "smpte431", "pc", None, "48 kHz", "DCI-P3", "full range", None),
        (48000, "srgb", None, None, "48 kHz", "sRGB", None, None),
        (48000, "iec61966-2-1", None, None, "48 kHz", "sRGB", None, None),
        (48000, "gbr", None, None, "48 kHz", "RGB", None, None),
        (48000, "studio-rgb", None, None, "48 kHz", "studio-rgb", None, None),
    ]
    for rate, space, color_range, depth, rate_text, space_text, range_text, depth_text in cases:
        specs = {
            "framerate": 30,
            "color_space": space,
            "color_range": color_range,
            "audio_sample_rate": rate,
            "audio_channels": 2,
        }
        if depth is not None:
            specs["audio_bit_depth"] = depth
        document = _generate(_config(expected_specs=specs))
        audio = _row_value(document, "Audio")
        color = _row_value(document, "Color Space")
        assert rate_text in audio, (rate, audio)
        assert f"{rate // 1000}kHz" not in audio, audio
        assert space_text in color, (space, color)
        if space != space_text:
            assert space not in color, (space, color)
        if range_text is not None:
            assert range_text in color, (space, color)
        else:
            assert "16-235" not in color, color
            assert "full range" not in color, color
        if depth_text is not None:
            assert depth_text in audio, audio
        else:
            assert "bit" not in audio, audio
    print("PASS  sample rates and color-space names match the spec")


def test_bit_depth_omitted_when_unset() -> None:
    document = _generate(_config())
    audio = _row_value(document, "Audio")
    assert "bit" not in audio, audio
    specs = _config()["expected_specs"] | {"audio_bit_depth": None, "audio_sample_rate": 44100}
    document = _generate(_config(expected_specs=specs))
    audio = _row_value(document, "Audio")
    assert audio == (
        "44.1 kHz, stereo (2.0). Audio extracted at intake - embed in videos, "
        "don't deliver separately"
    ), audio
    print("PASS  bit depth is omitted unless the config sets it")


def test_mixed_screens_list_each_screen() -> None:
    data = _config(output_specs={"mode": "per_screen"})
    data["screens"] = [
        {
            "id": "SCR01",
            "name": "LED",
            "resolution": "1920x1080",
            "expected_specs": {
                "framerate": 30,
                "color_space": "bt709",
                "color_range": "tv",
                "audio_sample_rate": None,
                "audio_channels": None,
            },
        },
        {
            "id": "SCR02",
            "name": "Proj",
            "resolution": "3840x2160",
            "expected_specs": {
                "framerate": 60,
                "color_space": "bt2020nc",
                "color_range": "pc",
                "audio_sample_rate": 96000,
                "audio_channels": 6,
            },
        },
    ]
    document = _generate(data)
    frame = _row_value(document, "Frame Rate")
    color = _row_value(document, "Color Space")
    audio = _row_value(document, "Audio")
    assert frame == "SCR01: 30 fps; SCR02: 60 fps", frame
    assert color == "SCR01: Rec. 709, legal range; SCR02: Rec. 2020 (NCL), full range", color
    assert "see Notes" not in frame
    assert "must match" not in frame
    assert audio == (
        "48 kHz, stereo (2.0). SCR02: 96 kHz, 6 channels. "
        "Audio extracted at intake - embed in videos, don't deliver separately"
    ), audio
    assert _screen_notes(document, "SCR01") == "30 fps, Rec. 709, legal range"
    assert _screen_notes(document, "SCR02") == (
        "60 fps, Rec. 2020 (NCL), full range, 96 kHz, 6 channels"
    )
    assert "kHz" not in _screen_notes(document, "SCR01")
    assert _screen_notes(document, "SCRall") == ""
    assert "Optional Notes" not in _body(document)
    print("PASS  mixed screens list real frame rate, color, and audio overrides")


def test_matching_per_screen_values_stay_on_one_line() -> None:
    data = _config(output_specs={"mode": "per_screen"})
    data["expected_specs"]["framerate"] = 30
    screen_specs = {
        "framerate": 24,
        "color_space": "bt2020",
        "color_range": "tv",
        "audio_sample_rate": None,
        "audio_channels": None,
    }
    for screen in data["screens"]:
        screen["expected_specs"] = dict(screen_specs)
    document = _generate(data)
    frame = _row_value(document, "Frame Rate")
    color = _row_value(document, "Color Space")
    assert frame == "24 fps - must match across all deliverables for this show", frame
    assert "30" not in frame
    assert color.startswith("Rec. 2020 - "), color
    assert "NCL" not in color
    assert _screen_notes(document, "SCR01") == ""
    assert _screen_notes(document, "SCR02") == ""
    print("PASS  matching per-screen values collapse to one line")


def test_show_date_and_folder_root() -> None:
    document = _generate(_config())
    header = document.paragraphs[1].text
    assert "Show Date: 2026-12-14" in header, header
    assert "Delivery Target: [YYYY-MM-DD]" in header, header
    folder = next(para.text for para in document.paragraphs if para.text.endswith("/"))
    assert folder == "AccuracyShow_20261214/", folder
    print("PASS  show date fills Show Date and the folder root, not Delivery Target")


def test_missing_optional_keys_still_generates() -> None:
    data = {
        "schema_version": 2,
        "show_name": "Partial",
        "show_date": "2026-01-02",
        "operator": {"name": "Pat", "email": "pat@example.com"},
        "expected_specs": {
            "framerate": None,
            "color_space": None,
            "color_range": None,
            "audio_sample_rate": None,
            "audio_channels": None,
        },
        "expected_codecs": ["h264"],
        "preferred_codecs": ["h264"],
        "screens": [{"id": "SCR01", "name": "Main", "resolution": "1920x1080"}],
        "validation_strictness": {},
    }
    document = _generate(data)
    frame = _row_value(document, "Frame Rate")
    color = _row_value(document, "Color Space")
    assert frame == (
        "As agreed with operator - must match across all deliverables for this show"
    ), frame
    assert color == "As agreed with operator", color
    assert "16-235" not in color, color
    audio = _row_value(document, "Audio")
    assert audio == (
        "As agreed with operator. Audio extracted at intake - embed in videos, "
        "don't deliver separately"
    ), audio
    assert _row_value(document, "Codec") == "H.264"
    assert _screen_notes(document, "SCR01") == ""
    assert "Project: Partial" in document.paragraphs[1].text
    assert "Show Date: 2026-01-02" in document.paragraphs[1].text
    print("PASS  a config with missing optional keys still generates")


def test_flat_intake_still_formats_audio() -> None:
    document = _generate(_config(intake={"mode": "flat"}))
    audio = _row_value(document, "Audio")
    assert "48 kHz" in audio, audio
    assert "24-bit" not in audio
    assert any("single folder" in para.text for para in document.paragraphs)
    print("PASS  flat intake still formats audio from the config")


def test_incomplete_config_is_plain_english() -> None:
    records: list[logging.LogRecord] = []

    class _Capture(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            records.append(record)

    logger = logging.getLogger("smit")
    handler = _Capture()
    logger.addHandler(handler)
    previous = logger.level
    logger.setLevel(logging.ERROR)
    try:
        config = _build_show_config(_config())
        config.expected_specs = None  # type: ignore[assignment]
        with tempfile.TemporaryDirectory() as tmp:
            try:
                generate_spec(Path(tmp), config)
            except Exception as exc:
                message = str(exc)
                assert type(exc).__name__ == "SpecGenerationError", type(exc).__name__
                assert "Traceback" not in message
                assert "AttributeError" not in message
                assert "framerate" not in message
                assert message.endswith(".")
            else:
                raise AssertionError("expected a plain-English error")

        records.clear()
        config = _build_show_config(_config())
        config.screens = ["not-a-screen"]  # type: ignore[assignment]
        with tempfile.TemporaryDirectory() as tmp:
            try:
                generate_spec(Path(tmp), config)
            except Exception as exc:
                message = str(exc)
                assert type(exc).__name__ == "SpecGenerationError", type(exc).__name__
                assert "Traceback" not in message
                assert "AttributeError" not in message
                assert "\n" not in message
            else:
                raise AssertionError("expected a plain-English error for a bad screen list")
        assert records, "the failure should be written to the log"
        assert records[-1].exc_info, "the log should keep the traceback"
    finally:
        logger.removeHandler(handler)
        logger.setLevel(previous)
    print("PASS  a bad config raises a plain-English error and logs the traceback")


def test_missing_or_empty_screens_write_nothing() -> None:
    missing = _config()
    del missing["screens"]
    empty = _config()
    empty["screens"] = []
    logger = logging.getLogger("smit")
    handler = logging.NullHandler()
    logger.addHandler(handler)
    try:
        _assert_no_screens_refused(missing)
        _assert_no_screens_refused(empty)
    finally:
        logger.removeHandler(handler)
    print("PASS  a missing or empty screen list is a 4xx and writes no document")


def _assert_no_screens_refused(data: dict) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "show_config.json").write_text(
            json.dumps(data),
            encoding="utf-8",
        )
        try:
            generate_spec_endpoint(GenerateSpecBody(path=str(root)))
        except HTTPException as exc:
            assert exc.status_code == 400, exc.status_code
            assert exc.detail == _NO_SCREENS, exc.detail
            assert "Traceback" not in str(exc.detail)
        else:
            raise AssertionError("a show with no screens should be refused")
        assert list(root.glob("*.docx")) == []
        config = _build_show_config(data)
        try:
            generate_spec(root, config)
        except Exception as exc:
            assert type(exc).__name__ == "SpecGenerationError"
            assert str(exc) == _NO_SCREENS
            assert getattr(exc, "status_code", None) == 400
        else:
            raise AssertionError("generate_spec should refuse a show with no screens")
        assert list(root.glob("*.docx")) == []


def test_numbering_and_cloud_lines_are_clear() -> None:
    document = _generate(_config())
    body = _body(document)
    assert (
        "Numbering: from the audience's view, left to right, "
        "starting with the screen furthest away"
    ) in body, body
    assert "audience perspective, furthest away left to closest right" not in body
    assert "please organize by screen" in body
    assert "Please organize by screen" not in body
    print("PASS  numbering and cloud-delivery lines are plain")


def test_bad_bit_depth_is_plain_english() -> None:
    data = _config()
    data["expected_specs"]["audio_bit_depth"] = "high"
    for load in (_build_show_config, validate_config):
        try:
            load(data)
        except ConfigInvalidError as exc:
            message = str(exc)
            assert "Traceback" not in message
            assert "bit" in message.lower(), message
            assert "\n" not in message
        else:
            raise AssertionError(f"{load.__name__} should refuse a non-numeric bit depth")
    good = _config()
    good["expected_specs"]["audio_bit_depth"] = 16
    validate_config(good)
    assert _build_show_config(good).expected_specs.audio_bit_depth == 16
    print("PASS  a bad audio bit depth is refused in plain English")


def _screens(count: int) -> list[dict]:
    return [
        {"id": f"SCR{n:02d}", "name": f"Screen{n}", "resolution": "1920x1080"}
        for n in range(1, count + 1)
    ]


def _tree_paragraphs(document: docx.Document) -> list:
    return [p for p in document.paragraphs if p.text.startswith(("├──", "└──"))]


def _assert_folder_tree(count: int) -> None:
    document = _generate(_config(screens=_screens(count)))
    tree = _tree_paragraphs(document)
    expected = count + 2  # every screen + SCRall + AUD
    assert len(tree) == expected, f"{count} screens: {len(tree)} tree lines, wanted {expected}"
    for index, para in enumerate(tree, start=1):
        wanted = "└" if index == expected else "├"
        assert para.text.startswith(wanted), f"line {index} should start with {wanted}: {para.text}"
    assert f"{expected:02d}_AUD/" in tree[-1].text, tree[-1].text
    assert f"{count + 1:02d}_SCRall/" in tree[-2].text, tree[-2].text
    fonts = {(p.runs[0].font.name, p.runs[0].font.size, p.runs[0].font.bold) for p in tree}
    assert len(fonts) == 1, f"tree lines use mixed fonts: {fonts}"
    assert tree[0].runs[0].font.name == "Consolas"
    shaded = {bool(p._p.xpath("./w:pPr/w:shd")) for p in tree}
    assert shaded == {True}, "every tree line keeps the grey code-block shading"
    # The tree must be one unbroken block, and nothing after it may be overwritten.
    elements = [p._p for p in document.paragraphs]
    first = elements.index(tree[0]._p)
    assert elements[first : first + expected] == [p._p for p in tree], "tree lines are not contiguous"
    body = _body(document)
    assert "BEFORE FULL DELIVERY - REQUIRED TEST RENDER" in body
    assert "KEY RULES" in body
    for rule in (
        "Deliver as early as possible",
        "Versions only increment",
        "Slug stays identical across versions",
        "No spaces, dots or special characters in filenames",
        "Match the folder structure above",
    ):
        assert rule in body, f"{count} screens: key rule lost: {rule}"


def test_folder_tree_survives_any_screen_count() -> None:
    for count in (1, 3, 5, 6, 8, 12):
        _assert_folder_tree(count)
    print("PASS  folder tree is complete and consistently styled for 1-12 screens")


def test_flat_intake_has_no_folder_tree() -> None:
    document = _generate(_config(screens=_screens(8), intake={"mode": "flat"}))
    assert _tree_paragraphs(document) == []
    assert "KEY RULES" in _body(document)
    print("PASS  flat intake drops the folder tree and keeps the key rules")


def test_spec_status_missing_then_existing() -> None:
    data = _config()
    config = _build_show_config(data)
    assert spec_output_filename(config) == "AccuracyShow_DeliverySpec.docx"
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "show_config.json").write_text(json.dumps(data), encoding="utf-8")
        missing = spec_doc_status(root, config)
        assert missing.exists is False
        assert missing.filename == "AccuracyShow_DeliverySpec.docx"
        assert missing.size_bytes is None and missing.modified_at is None
        assert spec_status_endpoint(path=str(root))["exists"] is False

        written = generate_spec(root, config)
        status = spec_status_endpoint(path=str(root))
        assert status["exists"] is True, status
        assert status["path"] == str(written), status
        assert status["size_bytes"] == written.stat().st_size > 0, status
        # ISO-8601 with a UTC offset, e.g. 2026-12-17T10:45:00-05:00
        assert "T" in status["modified_at"] and status["modified_at"][-6] in "+-", status
        assert set(status) == {"exists", "filename", "path", "size_bytes", "modified_at"}
    print("PASS  spec status reports missing, then the generated file's size and time")


def test_spec_status_errors_are_plain_english() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        try:
            spec_status_endpoint(path=str(Path(tmp) / "missing"))
        except HTTPException as exc:
            assert exc.status_code == 404 and "not found" in str(exc.detail).lower()
        else:
            raise AssertionError("missing show folder should be 404")
        try:
            spec_status_endpoint(path=tmp)
        except HTTPException as exc:
            assert exc.status_code == 404, exc.status_code
        else:
            raise AssertionError("folder without show_config.json should be 404")
    print("PASS  spec status refuses a missing folder or config in plain English")


def main() -> int:
    tests = [
        test_uniform_screens_state_shared_specs,
        test_sample_rates_and_color_names,
        test_bit_depth_omitted_when_unset,
        test_mixed_screens_list_each_screen,
        test_matching_per_screen_values_stay_on_one_line,
        test_show_date_and_folder_root,
        test_missing_optional_keys_still_generates,
        test_flat_intake_still_formats_audio,
        test_incomplete_config_is_plain_english,
        test_missing_or_empty_screens_write_nothing,
        test_numbering_and_cloud_lines_are_clear,
        test_bad_bit_depth_is_plain_english,
        test_folder_tree_survives_any_screen_count,
        test_flat_intake_has_no_folder_tree,
        test_spec_status_missing_then_existing,
        test_spec_status_errors_are_plain_english,
    ]
    failures = 0
    for test in tests:
        try:
            test()
        except Exception as exc:
            failures += 1
            print(f"FAIL  {test.__name__}: {exc}")
    if failures:
        print(f"\n{failures} test(s) failed.")
        return 1
    print("\nAll spec generator tests passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
