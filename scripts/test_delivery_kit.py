"""Delivery kit .zip, per-screen Notes, and spec sheet Color Space."""

from __future__ import annotations

import base64
import copy
import json
import sys
import tempfile
import zipfile
from pathlib import Path

import docx
from fastapi import HTTPException

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.routes.delivery_kit import BuildKitBody, ExtraUpload, build_endpoint, preview_endpoint
from modules.config import (
    ConfigInvalidError,
    _build_show_config,
    load_config,
    save_config,
    validate_config,
)
from modules.delivery_kit import (
    DeliveryKitError,
    build_delivery_kit,
    default_zip_filename,
    preview_delivery_kit,
    validate_zip_filename,
)
from modules.spec_generator import generate_spec

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAIwDI0Uf///9xGFhOTkAAAAAAABjRU5ErkJggg=="
)


def _config(**overrides) -> dict:
    data = {
        "schema_version": 2,
        "preset": "pixera",
        "show_name": "PRI 2026",
        "show_date": "2026-12-10",
        "operator": {"company_name": "Prestige", "name": "JJ", "email": "jj@example.com"},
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
            {"id": "SCR01", "name": "Side Screens", "resolution": "1920x1080"},
            {"id": "SCR02", "name": "Center Screen", "resolution": "8640x1080"},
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
    }
    for key, value in overrides.items():
        data[key] = value
    return data


def _make_show(tmp: str, data: dict | None = None, *, patterns: bool = True, spec: bool = True) -> Path:
    root = Path(tmp) / "show"
    root.mkdir()
    (root / "show_config.json").write_text(json.dumps(data or _config()), encoding="utf-8")
    if patterns:
        folder = root / "Media" / "_REFERENCE" / "TestPatterns"
        folder.mkdir(parents=True)
        (folder / "SCR01_1920x1080.png").write_bytes(PNG)
        (folder / "SCR02_8640x1080.png").write_bytes(PNG)
    if spec:
        generate_spec(root, load_config(root))
    return root


def _tables(path: Path):
    doc = docx.Document(str(path))
    screens = [[c.text for c in r.cells] for r in doc.tables[0].rows]
    video = [[c.text for c in r.cells] for r in doc.tables[1].rows]
    return screens, video


def test_notes_fill_screen_table_notes_column() -> None:
    data = _config()
    data["screens"][0]["notes"] = "Side Screens are mirrored"
    data["screens"][1]["notes"] = "  Center   Screen "
    with tempfile.TemporaryDirectory() as tmp:
        root = _make_show(tmp, data, patterns=False)
        screens, _video = _tables(root / "PRI 2026_DeliverySpec_v1.docx")
        assert screens[1][3] == "Side Screens are mirrored", screens
        assert screens[2][3] == "Center Screen", screens


def test_missing_notes_keep_existing_notes_column() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = _make_show(tmp, patterns=False)
        screens, _video = _tables(root / "PRI 2026_DeliverySpec_v1.docx")
        assert screens[1][3] == "" and screens[2][3] == "", screens
    cfg = _build_show_config(_config())
    assert cfg.screens[0].notes == ""
    assert cfg.delivery.color_space is None


def test_notes_round_trip_and_validation() -> None:
    data = _config()
    data["screens"][0]["notes"] = "Side Screens are mirrored"
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        save_config(root, data)
        saved = json.loads((root / "show_config.json").read_text(encoding="utf-8"))
        assert saved["screens"][0]["notes"] == "Side Screens are mirrored"
        assert load_config(root).screens[0].notes == "Side Screens are mirrored"
    bad = _config()
    bad["screens"][0]["notes"] = 5
    try:
        validate_config(bad, for_save=True)
    except ConfigInvalidError:
        pass
    except Exception as exc:  # screen issues may raise a different error type
        assert "notes" in str(exc), exc
    else:
        raise AssertionError("non-text notes should be rejected")
    too_long = _config()
    too_long["screens"][0]["notes"] = "x" * 501
    try:
        validate_config(too_long, for_save=True)
        raise AssertionError("long notes should be rejected")
    except AssertionError:
        raise
    except Exception:
        pass


def test_color_space_absent_keeps_automatic_row() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = _make_show(tmp, patterns=False)
        _screens, video = _tables(root / "PRI 2026_DeliverySpec_v1.docx")
        labels = [row[0] for row in video]
        assert "Color Space" in labels
        color = video[labels.index("Color Space")][1]
        assert "709" in color, color


def test_color_space_text_printed_below_codec() -> None:
    data = _config()
    data["delivery"] = {"color_space": "Rec.709"}
    with tempfile.TemporaryDirectory() as tmp:
        root = _make_show(tmp, data, patterns=False)
        _screens, video = _tables(root / "PRI 2026_DeliverySpec_v1.docx")
        labels = [row[0] for row in video]
        idx = labels.index("Color Space")
        assert labels[idx - 1] == "Codec", labels
        assert video[idx][1] == "Rec.709", video[idx]
        assert labels.count("Color Space") == 1


def test_color_space_empty_removes_row() -> None:
    data = _config()
    data["delivery"] = {"color_space": ""}
    with tempfile.TemporaryDirectory() as tmp:
        root = _make_show(tmp, data, patterns=False)
        _screens, video = _tables(root / "PRI 2026_DeliverySpec_v1.docx")
        labels = [row[0] for row in video]
        assert "Color Space" not in labels, labels
        assert "Codec" in labels and "Pixel Aspect" in labels


def test_color_space_validation_and_round_trip() -> None:
    data = _config()
    data["delivery"] = {"color_space": ""}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        save_config(root, data)
        assert load_config(root).delivery.color_space == ""
    bad = _config()
    bad["delivery"] = {"color_space": 709}
    try:
        validate_config(bad, for_save=True)
        raise AssertionError("non-text color space should be rejected")
    except ConfigInvalidError:
        pass


def test_default_zip_filename() -> None:
    assert default_zip_filename("PRI 2026") == "PRI 2026_DeliveryKit_v1.zip"
    assert default_zip_filename("PRI 2026", "v1", "JJ") == "PRI 2026_DeliveryKit_v1_JJ.zip"
    assert default_zip_filename("A/B", "v2", "J:J") == "A_B_DeliveryKit_v2_J_J.zip"


def test_zip_filename_validation() -> None:
    assert validate_zip_filename("Kit") == "Kit.zip"
    for bad in ["../evil.zip", "..\\evil.zip", "a/b.zip", "C:\\x.zip", "", "   ", ".zip", "CON.zip", "a?.zip"]:
        try:
            validate_zip_filename(bad)
            raise AssertionError(f"should reject {bad!r}")
        except DeliveryKitError:
            pass


def test_preview_lists_spec_and_patterns() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = _make_show(tmp)
        info = preview_delivery_kit(root)
        assert [d["filename"] for d in info["spec_docs"]] == ["PRI 2026_DeliverySpec_v1.docx"]
        assert info["spec_docs"][0]["latest"] is True
        assert [p["filename"] for p in info["patterns"]] == ["SCR01_1920x1080.png", "SCR02_8640x1080.png"]
        assert info["default_zip_filename"] == "PRI 2026_DeliveryKit_v1.zip"


def test_build_flat_zip_with_extras_and_dedupe() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = _make_show(tmp)
        outside = Path(tmp) / "renders"
        outside.mkdir()
        (outside / "ScreenLayout.png").write_bytes(PNG + b"layout")
        (outside / "SCR01_1920x1080.png").write_bytes(PNG + b"other")
        upload = base64.b64encode(b"%PDF-1.4 test").decode()
        result = build_delivery_kit(
            root,
            version="v1",
            initials="JJ",
            extra_file_paths=[str(outside / "ScreenLayout.png"), str(outside / "SCR01_1920x1080.png")],
            extra_uploads=[{"filename": "..\\evil\\ScreenLayout.png", "content_base64": upload}],
        )
        assert result["zip_filename"] == "PRI 2026_DeliveryKit_v1_JJ.zip", result
        zip_path = Path(result["zip_path"])
        assert zip_path.parent == root.resolve()
        with zipfile.ZipFile(zip_path) as zf:
            names = zf.namelist()
            assert all("/" not in n and "\\" not in n for n in names), names
            assert names[0] == "PRI 2026_DeliverySpec_v1.docx", names
            assert "SCR01_1920x1080.png" in names and "SCR02_8640x1080.png" in names
            assert "ScreenLayout.png" in names and "ScreenLayout_2.png" in names, names
            assert "SCR01_1920x1080_2.png" in names, names
            assert zf.read("ScreenLayout.png") == PNG + b"layout"
            assert zf.read("ScreenLayout_2.png") == b"%PDF-1.4 test"
            assert zf.read("SCR01_1920x1080.png") == PNG
        assert result["file_count"] == 6, result
        assert result["included_files"] == names
        assert not list(root.glob(".*.part"))
        # Rebuild overwrites atomically.
        again = build_delivery_kit(root, zip_filename="PRI 2026_DeliveryKit_v1_JJ.zip")
        assert again["file_count"] == 3, again


def test_selected_patterns_only_and_spec_excluded() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = _make_show(tmp)
        pattern = root / "Media" / "_REFERENCE" / "TestPatterns" / "SCR02_8640x1080.png"
        result = build_delivery_kit(root, include_spec_doc=False, include_pattern_paths=[str(pattern)])
        assert result["included_files"] == ["SCR02_8640x1080.png"], result


def test_path_traversal_rejected() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = _make_show(tmp)
        outside_png = Path(tmp) / "outside.png"
        outside_png.write_bytes(PNG)
        for kwargs in [
            {"include_pattern_paths": [str(outside_png)]},
            {"include_pattern_paths": ["../outside.png"]},
            {"include_pattern_paths": [str(root / ".." / "outside.png")]},
            {"spec_doc_path": str(outside_png)},
            {"zip_filename": "../escape.zip"},
            {"extra_file_paths": [str(Path(tmp) / "missing.png")]},
            {"extra_file_paths": [str(Path(tmp))]},
            {"extra_uploads": [{"filename": "x.pdf", "content_base64": "not base64!!"}]},
        ]:
            try:
                build_delivery_kit(root, **kwargs)
                raise AssertionError(f"should reject {kwargs}")
            except DeliveryKitError:
                pass
        assert not (Path(tmp) / "escape.zip").exists()
        assert not list(root.glob(".*.part"))


def test_missing_spec_message_and_generate_option() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = _make_show(tmp, spec=False)
        try:
            build_delivery_kit(root)
            raise AssertionError("missing spec should fail")
        except DeliveryKitError as exc:
            assert "Generate the spec" in str(exc)
        result = build_delivery_kit(root, generate_spec_if_missing=True)
        assert result["included_files"][0] == "PRI 2026_DeliverySpec_v1.docx"


def test_api_endpoints() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = _make_show(tmp)
        info = preview_endpoint(path=str(root))
        assert len(info["patterns"]) == 2
        body = BuildKitBody(
            path=str(root),
            zip_filename="Kit_v2_JJ.zip",
            extra_uploads=[ExtraUpload(filename="Layout.pdf", content_base64=base64.b64encode(b"pdf").decode())],
        )
        result = build_endpoint(body)
        assert result["zip_filename"] == "Kit_v2_JJ.zip"
        assert "Layout.pdf" in result["included_files"]
        try:
            build_endpoint(BuildKitBody(path=str(root), zip_filename="../bad.zip"))
            raise AssertionError("traversal should fail")
        except HTTPException as exc:
            assert exc.status_code == 400
        try:
            preview_endpoint(path=str(Path(tmp) / "nope"))
            raise AssertionError("missing show should fail")
        except HTTPException as exc:
            assert exc.status_code == 404


def main() -> int:
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    failures = 0
    for test in tests:
        try:
            test()
            print(f"PASS  {test.__name__}")
        except Exception as exc:
            failures += 1
            print(f"FAIL  {test.__name__}: {exc!r}")
    if failures:
        print(f"\n{failures} test(s) failed.")
        return 1
    print(f"\nAll {len(tests)} delivery kit tests passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
