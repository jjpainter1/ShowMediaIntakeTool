"""Test pattern settings: defaults, merging, validation, names, and the check API.

Registered in scripts/run-tests.ps1.
"""

from __future__ import annotations

import copy
import json
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from modules import test_patterns as tp  # noqa: E402
from modules.config import (  # noqa: E402
    ConfigInvalidError,
    load_config,
    read_config_dict,
    save_config,
    screen_issues,
    validate_config,
)

FIXTURES = ROOT / "docs" / "specs" / "fixtures" / "test_pattern_cases.json"
TODAY = date(2026, 12, 18)


def base_config(screens: list[dict] | None = None) -> dict:
    return {
        "schema_version": 2,
        "preset": "pixera",
        "show_name": "DemoShowTemplate",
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
        "screens": screens if screens is not None else [
            {"id": "SCR01", "name": "Left", "resolution": "1920x1080"},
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
    }


def write_show(data: dict) -> Path:
    root = Path(tempfile.mkdtemp())
    (root / "show_config.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    return root


def refusal(data: dict) -> str:
    try:
        validate_config(data)
    except ConfigInvalidError as exc:
        return str(exc)
    raise AssertionError("config should have been refused")


def screen_errors(screen: dict) -> list[str]:
    return [i.message for i in screen_issues([screen]) if i.level == "error"]


def resolve(screen: dict, show: object = None, show_name: str = "DemoShowTemplate") -> dict:
    return tp.resolve_screen(screen, show, show_name, index=0, today=TODAY)


def messages(result: dict) -> list[str]:
    return [e["message"] for e in result["errors"]]


# ---------------------------------------------------------------------------


def test_defaults_and_merge() -> None:
    settings = tp.merge_settings()
    assert settings["info"]["enabled"] is True
    assert settings["horizontal_line"] == {
        "enabled": False, "color": "#00ff00", "thickness_px": 4,
        "y_percent": 50, "above_info_block": False,
    }
    assert settings["led_gray"]["crosshair_length_px"] is None
    assert settings["reference_in_spec"] is False

    show = {"info": {"display_name": False, "size_percent": 120}, "projection": {"square_px": 200}}
    screen = {
        "id": "SCR01", "name": "A", "resolution": "1920x1080",
        "test_pattern": {"overrides": {
            "info": {"enabled": False},
            "horizontal_line": {"enabled": True, "above_info_block": True},
        }},
    }
    merged = resolve(screen, show)["settings"]
    # Screen override replaces one key; the show's other keys in the group stay.
    assert merged["info"]["enabled"] is False
    assert merged["info"]["display_name"] is False
    assert merged["info"]["size_percent"] == 120
    assert merged["info"]["screen_id"] is True
    assert merged["projection"]["square_px"] == 200
    assert merged["horizontal_line"]["enabled"] is True
    assert merged["horizontal_line"]["above_info_block"] is True
    assert merged["horizontal_line"]["color"] == "#00ff00"
    # Inputs are not mutated.
    assert show == {"info": {"display_name": False, "size_percent": 120}, "projection": {"square_px": 200}}

    # Screen beats show.
    screen2 = dict(screen, test_pattern={"overrides": {"projection": {"square_px": 60}}})
    assert resolve(screen2, show)["settings"]["projection"]["square_px"] == 60
    print("PASS  defaults, and defaults <- show <- screen merge key by key")


def test_default_styles() -> None:
    assert resolve({"id": "A", "resolution": "100x100", "screen_type": "led"})["style"] == "led_color"
    assert resolve({"id": "A", "resolution": "100x100", "screen_type": "projection"})["style"] == "projection"
    assert resolve({"id": "A", "resolution": "100x100"})["style"] == "projection"
    blend = {"displays": {"cols": 2, "rows": 1}, "display_resolution": "1920x1080", "overlap": {"x": 200, "y": 0}}
    assert resolve({"id": "A", "resolution": "3640x1080", "blend": blend})["style"] == "projection_blend"
    print("PASS  the default style follows the screen type and a blend layout")


def test_fixtures() -> None:
    cases = json.loads(FIXTURES.read_text(encoding="utf-8"))["cases"]
    assert len(cases) >= 8
    for case in cases:
        result = resolve(case["screen"], case.get("test_patterns"), case["show_name"])
        expect = case["expect"]
        for key in ("style", "screen_type", "canvas", "filename", "render"):
            if key in expect:
                assert result[key] == expect[key], (case["name"], key, result[key])
        for key in ("panels", "squares"):
            if key in expect:
                for sub, value in expect[key].items():
                    assert result["derived"][key][sub] == value, (case["name"], key, sub, result["derived"][key])
        if "blend_vertical_zones" in expect:
            assert result["derived"]["blend"]["zones"]["vertical"] == expect["blend_vertical_zones"], case["name"]
        if "blend_horizontal_zones" in expect:
            assert result["derived"]["blend"]["zones"]["horizontal"] == expect["blend_horizontal_zones"], case["name"]
        if "blend_projectors" in expect:
            assert result["derived"]["blend"]["zones"]["projectors"] == expect["blend_projectors"], case["name"]
        if "blend_summary" in expect:
            assert result["lines"]["blend_summary"] == expect["blend_summary"], case["name"]
        if "errors" in expect:
            assert messages(result) == expect["errors"], (case["name"], messages(result))
        if "warnings" in expect:
            assert result["warnings"] == expect["warnings"], (case["name"], result["warnings"])
    print(f"PASS  derived values, zones, and file names match the {len(cases)} shared fixtures")


def test_lines_and_names() -> None:
    lines = resolve({"id": "SCR01", "name": "House Left", "resolution": "2688x1152", "screen_type": "led"})["lines"]
    assert lines == {
        "project_name": "DEMOSHOWTEMPLATE",
        "screen_id": "SCR01",
        "display_name": "House Left",
        "resolution": "2688 × 1152 px",
        "count": "Panels: 14 × 6 (192 × 192 px)",
        "ratio": "Ratio: 2.33 : 1",
        "generated": "Generated 2026-12-18 · LED Color",
    }, lines
    assert tp.pattern_filename("SCR01", "Demo", 10, 20) == "SCR01_Demo_TestPattern_10x20.png"
    for bad in ("../x", "a/b", "a\\\\b", "C:", "CON.", "", "a b", None, "a\x00"):
        assert tp.pattern_filename(bad, "Demo", 10, 20) is None, bad
    for bad in ("../x", "a/b", "a\\b", "C:", "CON.", "", "   ", None, "a\x00"):
        assert tp.pattern_filename("SCR01", bad, 10, 20) is None, bad
    # Show names may contain spaces.
    assert tp.pattern_filename("SCR01", "Demo Show", 10, 20) == "SCR01_Demo Show_TestPattern_10x20.png"
    from modules.config import ConfigInvalidError, _require_show_name_safe
    _require_show_name_safe("Demo Show 2026")
    _require_show_name_safe("  Demo Show  ")
    for bad in ("   ", "Demo/Show", "Demo.Show"):
        try:
            _require_show_name_safe(bad)
        except ConfigInvalidError:
            pass
        else:
            raise AssertionError(f"show_name {bad!r} should be rejected")
    from modules.setup import show_folder_name
    assert show_folder_name("Demo Show", "2026-12-18") == "Demo Show_2026-12-18"
    assert tp.OUTPUT_FOLDER == "Media\\_REFERENCE\\TestPatterns"
    print("PASS  info block text, file names, and the output folder")


def test_display_names() -> None:
    for good in ("Center Blend", "House-Left_2", "A.B (main) & C", "x" * 64, "Screen 1"):
        assert tp.display_name_problem(good) is None, good
        assert screen_errors({"id": "SCR01", "name": good, "resolution": "10x10"}) == [], good
    bad_cases = {
        " Center": "start or end",
        "Center ": "start or end",
        "Center  Blend": "two spaces",
        "x" * 65: "at most 64",
        "Bad/name": "invalid characters",
        "a\\\\b": "invalid characters",
        "a:b": "invalid characters",
        "a*b": "invalid characters",
        "a?b": "invalid characters",
        'a"b': "invalid characters",
        "a<b": "invalid characters",
        "a>b": "invalid characters",
        "a|b": "invalid characters",
        "a\tb": "invalid characters",
        "a\nb": "invalid characters",
        "Café": "invalid characters",
        "a+b": "invalid characters",
    }
    for name, fragment in bad_cases.items():
        problem = tp.display_name_problem(name)
        assert problem is not None and fragment in problem, (name, problem)
        errors = screen_errors({"id": "SCR01", "name": name, "resolution": "10x10"})
        assert errors == [problem], (name, errors)
        assert refusal(base_config([{"id": "SCR01", "name": name}])) == problem
    # Blank names stay a warning, not an error.
    issues = screen_issues([{"id": "SCR01", "name": "   "}])
    assert [(i.field, i.level) for i in issues] == [("name", "warning")]
    # Screen ids keep the strict rule.
    assert screen_errors({"id": "SCR 01", "name": "Center Blend"}) == [
        "Screen id 'SCR 01' has invalid characters. Use letters, digits, hyphens, and underscores."
    ]
    validate_config(base_config([{"id": "SCR01", "name": "Center Blend", "resolution": "1920x1080"}]))
    print("PASS  display names allow spaces and . ( ) &, and still refuse unsafe characters")


def test_validation_messages() -> None:
    led = {"id": "SCR01", "name": "A", "resolution": "2688x1152", "screen_type": "led"}
    cases: list[tuple[dict, str]] = [
        (dict(led, screen_type="ledd"), "Screen type has to be LED, Projection or Display."),
        (dict(led, panel_resolution="0x192"), "Panel size 0x192 isn't valid. Use two whole numbers like 192x192."),
        (dict(led, panel_resolution="192"), "Panel size 192 isn't valid. Use two whole numbers like 192x192."),
        (dict(led, panel_resolution="4000x192"), "SCR01 is 2688 px wide but its panels are 4000 px wide."),
        (dict(led, panel_resolution="192x2000"), "SCR01 is 1152 px tall but its panels are 2000 px tall."),
        (dict(led, resolution="1920x1080", panel_resolution="1x1"),
         "That would be 2,073,600 panels. Check the panel size."),
        (dict(led, test_pattern={"style": "sparkle"}),
         "Pattern style has to be LED Color, LED Gray, Projection or Blended Projection."),
        (dict(led, test_pattern={"style": "projection_blend"}), "Blended Projection needs a blend layout for SCR01."),
        (dict(led, test_pattern={"style": "projection"},
             blend={"displays": {"cols": 2, "rows": 1}, "display_resolution": "1920x1080"}),
         "A blend layout only works with the Blended Projection style (SCR01)."),
    ]
    for screen, expected in cases:
        errors = screen_errors(screen)
        assert expected in errors, (screen, errors)
        assert refusal(base_config([screen])) == errors[0], screen

    blend = {"displays": {"cols": 2, "rows": 1}, "display_resolution": "1920x1080", "overlap": {"x": 200, "y": 0}}
    b = {"id": "SCR03", "name": "B", "resolution": "3640x1080", "blend": blend}
    assert screen_errors(b) == []
    blend_cases = [
        (dict(blend, overlap={"x": 1920, "y": 0}), "Overlap has to be smaller than the display (1920 px)."),
        (dict(blend, overlap={"x": -1, "y": 0}), "Blend overlap has to be a whole number of pixels, 0 or more."),
        (dict(blend, displays={"cols": 17, "rows": 1}), "Blend columns and rows have to be from 1 to 16."),
        (dict(blend, displays={"cols": 0, "rows": 1}), "Blend columns and rows have to be from 1 to 16."),
        (dict(blend, displays={"cols": 16, "rows": 16}), "A blend layout can have at most 64 displays."),
        (dict(blend, display_resolution="wide"), "Blend display size 'wide' isn't valid. Use two whole numbers like 1920x1080."),
        ("nope", "The blend layout for SCR03 has to be an object."),
    ]
    for layout, expected in blend_cases:
        errors = screen_errors(dict(b, blend=layout))
        assert expected in errors, (layout, errors)
    mismatch = screen_errors(dict(b, resolution="3840x1080"))
    assert mismatch == [
        "The blend layout makes a 3640x1080 canvas, which can't cover SCR03 at 3840x1080. "
        "Add projectors or reduce the overlap."
    ], mismatch
    # A blend raster larger than the screen (overscan) is valid and centered.
    wide = {
        "id": "SCR02", "name": "Wide", "resolution": "8640x1080", "screen_type": "projection",
        "blend": {"displays": {"cols": 5, "rows": 1}, "display_resolution": "1920x1080", "overlap": {"x": 200, "y": 0}},
    }
    over = tp.resolve_screen(wide, None, "Demo")
    assert over["errors"] == [], over["errors"]
    assert over["canvas"] == {"width": 8640, "height": 1080}, over["canvas"]
    assert over["warnings"] == ["Blend raster is 8800 x 1080, centered on 8640 x 1080 (80 px overscan per side)."], over["warnings"]
    zones = over["derived"]["blend"]["zones"]
    assert [z["x"] for z in zones["vertical"]] == [1640, 3360, 5080, 6800], zones["vertical"]
    assert [p["x"] for p in zones["projectors"]] == [-80, 1640, 3360, 5080, 6800], zones["projectors"]
    short = tp.resolve_screen(dict(wide, blend=dict(wide["blend"], displays={"cols": 4, "rows": 1}, overlap={"x": 0, "y": 0})), None, "Demo")
    assert [e["message"] for e in short["errors"]] == [
        "The blend layout makes a 7680x1080 canvas, which can't cover SCR02 at 8640x1080. "
        "Add projectors or reduce the overlap."
    ], short["errors"]
    fit = tp.resolve_screen(dict(wide, blend=dict(wide["blend"], overlap={"x": 240, "y": 0})), None, "Demo")
    assert fit["errors"] == [] and not any("overscan" in w for w in fit["warnings"]), fit

    def override(group: dict) -> dict:
        return dict(led, test_pattern={"overrides": group})

    setting_cases = [
        ({"projection": {"square_px": 39}}, "Square size has to be from 40 to 480 px."),
        ({"projection": {"square_px": 481}}, "Square size has to be from 40 to 480 px."),
        ({"projection": {"square_px": 40.5}}, "Square size has to be from 40 to 480 px."),
        ({"info": {"size_percent": 49}}, "Info block size has to be from 50 to 200 %."),
        ({"info": {"size_percent": 201}}, "Info block size has to be from 50 to 200 %."),
        ({"info": {"enabled": "yes"}}, "Info block has to be on or off."),
        ({"info": {"enabled": 1}}, "Info block has to be on or off."),
        ({"layers": {"grid": "on"}}, "Grid has to be on or off."),
        ({"led_gray": {"grid_color": "#12"}}, "Colour '#12' isn't valid. Use six digits like #D62828."),
        ({"led_gray": {"grid_color": "red"}}, "Colour 'red' isn't valid. Use six digits like #D62828."),
        ({"led_gray": {"grid_line_px": 0}}, "Line thickness has to be from 1 to 64 px."),
        ({"led_gray": {"crosshair_px": 65}}, "Line thickness has to be from 1 to 64 px."),
        ({"led_gray": {"crosshair_length_px": 0}},
         "Crosshair length has to be a whole number of at least 1 px, or empty for full width."),
        ({"horizontal_line": {"color": "#00ff0"}}, "Colour '#00ff0' isn't valid. Use six digits like #D62828."),
        ({"horizontal_line": {"enabled": "true"}}, "Horizontal line has to be on or off."),
        ({"horizontal_line": {"above_info_block": 1}}, "Horizontal line layering has to be on or off."),
        ({"horizontal_line": {"thickness_px": 0}}, "Horizontal line thickness has to be from 1 to 1152 px."),
        ({"horizontal_line": {"thickness_px": 1153}}, "Horizontal line thickness has to be from 1 to 1152 px."),
        ({"horizontal_line": {"y_percent": -1}}, "Horizontal line position has to be from 0 to 100 %."),
        ({"horizontal_line": {"y_percent": 100.5}}, "Horizontal line position has to be from 0 to 100 %."),
        ({"horizontal_line": {"y_percent": True}}, "Horizontal line position has to be from 0 to 100 %."),
        ({"info": []}, "screens[0].test_pattern.overrides.info has to be an object."),
    ]
    for group, expected in setting_cases:
        errors = screen_errors(override(group))
        assert expected in errors, (group, errors)

    # Boundaries that are allowed.
    for group in (
        {"projection": {"square_px": 40}}, {"projection": {"square_px": 480}},
        {"info": {"size_percent": 50}}, {"info": {"size_percent": 200}},
        {"led_gray": {"grid_line_px": 1}}, {"led_gray": {"crosshair_px": 64}},
        {"led_gray": {"crosshair_length_px": None}}, {"led_gray": {"crosshair_length_px": 50}},
        {"horizontal_line": {"thickness_px": 1}}, {"horizontal_line": {"thickness_px": 1152}},
        {"horizontal_line": {"y_percent": 0}}, {"horizontal_line": {"y_percent": 100}},
        {"horizontal_line": {"y_percent": 33.3}}, {"horizontal_line": {"color": "#00FF00"}},
        {"info": {"enabled": False}}, {"future_group": {"x": 1}},
    ):
        assert screen_errors(override(group)) == [], group

    # Show-wide settings.
    for show, expected in [
        ({"projection": {"square_px": 10}}, "Square size has to be from 40 to 480 px."),
        ({"horizontal_line": {"color": "blue"}}, "Colour 'blue' isn't valid. Use six digits like #D62828."),
        ({"info": {"enabled": "no"}}, "Info block has to be on or off."),
        ({"reference_in_spec": "yes"}, "Reference in spec has to be on or off."),
        ([], "test_patterns has to be an object."),
    ]:
        data = base_config()
        data["test_patterns"] = show
        assert refusal(data) == expected, (show, refusal(data))
    ok = base_config()
    ok["test_patterns"] = {
        "info": {"enabled": False}, "horizontal_line": {"enabled": True, "thickness_px": 8},
        "reference_in_spec": False, "custom": {"kept": True},
    }
    validate_config(ok)
    print("PASS  every validation rule refuses with its plain-English message, and boundaries pass")


def test_limits_do_not_block_save() -> None:
    big = {"id": "SCR05", "name": "Big", "resolution": "20000x4000"}
    result = resolve(big)
    assert result["render"] == "too_large"
    assert messages(result) == [
        "SCR05 is 20000 x 4000 px. One test pattern can be at most 16384 px on a side and "
        "268 million pixels in total. Large-canvas export isn't available yet."
    ]
    assert screen_errors(big) == []
    validate_config(base_config([big]))

    assert tp.render_limit(16384, 16384, "S")[0] == "warn_large"  # at the limit, but over 100 MP
    assert tp.render_limit(16385, 10, "S")[0] == "too_large"
    assert tp.render_limit(16384, 16385, "S")[0] == "too_large"
    warn = resolve({"id": "SCR07", "name": "W", "resolution": "12000x8334"})
    assert warn["render"] == "warn_large", warn["render"]
    assert warn["warnings"] == ["SCR07 is 100 megapixels. Exporting will take a while and the file will be large."], warn["warnings"]
    assert resolve({"id": "S", "resolution": "10000x10000"})["render"] == "ok"
    assert resolve({"id": "S", "resolution": "10001x10000"})["render"] == "warn_large"

    missing = {"id": "SCR02", "name": "M"}
    assert screen_errors(missing) == []
    print("PASS  size limits and a missing resolution are reported by the check, not by a save")


def test_backward_compatibility_and_round_trip() -> None:
    old = base_config([
        {"id": "SCR01", "name": "Left", "resolution": "1920x1080"},
        {"id": "SCR02", "resolution": "1920x1080"},
    ])
    root = write_show(old)
    before = (root / "show_config.json").read_bytes()
    config = load_config(root)
    assert config.schema_version == 2
    assert config.screens[0].screen_type == "projection"
    assert config.screens[0].panel_resolution == "192x192"
    assert config.screens[0].blend is None and config.screens[0].test_pattern is None
    assert config.test_patterns is None
    # Only the existing warning about a blank display name, no new notes.
    assert not [n for n in config.load_notes if "test" in n.lower() or "pattern" in n.lower()], config.load_notes
    assert not [n for n in config.load_notes if "recogn" in n], config.load_notes
    save_config(root, read_config_dict(root))
    assert (root / "show_config.json").read_bytes() == before

    new = base_config([
        {"id": "SCR01", "name": "Center Blend", "resolution": "2688x1152", "screen_type": "led",
         "panel_resolution": "192x192", "custom_screen_key": {"a": 1},
         "test_pattern": {"style": "led_gray", "overrides": {"info": {"display_name": False}}, "extra": 2}},
    ])
    new["test_patterns"] = {"horizontal_line": {"enabled": True, "future": "kept"}, "top_extra": [1, 2]}
    new["unknown_top"] = "kept"
    root = write_show(new)
    save_config(root, read_config_dict(root))
    saved = read_config_dict(root)
    assert saved == new
    config = load_config(root)
    assert config.load_notes == [] or all("recogn" not in n for n in config.load_notes)
    assert config.screens[0].screen_type == "led"
    assert config.screens[0].test_pattern["style"] == "led_gray"
    assert config.test_patterns["horizontal_line"]["enabled"] is True
    print("PASS  old shows load with no new notes and save unchanged; unknown keys survive")


def test_load_is_permissive() -> None:
    data = base_config([
        {"id": "SCR01", "name": "A", "resolution": "1920x1080", "screen_type": "ledd",
         "panel_resolution": "nope", "test_pattern": {"style": "weird"}},
        {"id": "SCR02", "name": "B", "resolution": "1920x1080", "screen_type": "led"},
    ])
    data["test_patterns"] = {"projection": {"square_px": 9999}, "horizontal_line": {"color": "#12"}}
    config = load_config(write_show(data))
    assert config.screens[0].screen_type == "projection"
    assert config.screens[0].panel_resolution == "192x192"
    assert config.screens[1].screen_type == "led"
    notes = config.load_notes
    assert 'screens[0].screen_type "ledd" was not recognised; using projection.' in notes, notes
    assert 'screens[0].panel_resolution "nope" was not recognised; using 192x192.' in notes, notes
    assert any(n.startswith("test_patterns.projection.square_px") for n in notes), notes
    assert any("horizontal_line.color" in n for n in notes), notes
    # A bad stored value falls back to the default when resolved.
    result = resolve(data["screens"][0], data["test_patterns"])
    assert result["settings"]["projection"]["square_px"] == 120
    assert result["settings"]["horizontal_line"]["color"] == "#00ff00"
    print("PASS  loading falls back to defaults with plain notes and never fails on bad pattern values")


def test_check() -> None:
    body = {
        "show_name": "DemoShowTemplate",
        "screens": [
            {"id": "SCR01", "name": "Center Blend", "resolution": "2688x1152", "screen_type": "led"},
            {"id": "SCR02", "name": "B", "resolution": "1920x1080", "screen_type": "bad"},
        ],
        "test_patterns": {"horizontal_line": {"enabled": True}},
    }
    result = tp.check(copy.deepcopy(body))
    assert result["ok"] is False
    assert result["folder"] == "Media\\_REFERENCE\\TestPatterns"
    assert [e["message"] for e in result["errors"]] == ["Screen type has to be LED, Projection or Display."]
    first = result["screens"][0]
    assert first["filename"] == "SCR01_DemoShowTemplate_TestPattern_2688x1152.png"
    assert first["settings"]["horizontal_line"]["enabled"] is True
    assert first["render"] == "ok"
    assert "load_notes" not in first
    json.dumps(result)

    good = tp.check({"show_name": "Demo", "screens": [body["screens"][0]]})
    assert good["ok"] is True and good["errors"] == []

    thick = tp.check({
        "show_name": "Demo",
        "screens": [{"id": "SCR01", "name": "A", "resolution": "1920x100"}],
        "test_patterns": {"horizontal_line": {"thickness_px": 200}},
    })
    assert "Horizontal line thickness has to be from 1 to 100 px." in [e["message"] for e in thick["errors"]]

    bad_list = tp.check({"screens": "nope"})
    assert bad_list["ok"] is False and bad_list["errors"][0]["message"] == "Field 'screens' must be an array"
    print("PASS  the check resolves each screen and reports issues without writing anything")


def _free_port() -> int:
    import socket

    for _ in range(8):
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        probe.bind(("127.0.0.1", 0))
        port = int(probe.getsockname()[1])
        probe.close()
        if port != 18080:
            return port
    raise AssertionError("could not reserve a test port")


def _post(port: int, body: dict, token: str | None) -> tuple[int, str]:
    import urllib.error
    import urllib.request

    request = urllib.request.Request(
        f"http://127.0.0.1:{port}/api/test-patterns/check",
        data=json.dumps(body).encode("utf-8"),
        method="POST",
    )
    request.add_header("Content-Type", "application/json")
    if token is not None:
        request.add_header("X-SMIT-Token", token)
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8")


def test_check_api() -> None:
    """Start a private backend, the same way scripts/test_api_phase12.py does."""
    import os
    import subprocess
    import time

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        local = Path(tmp)
        port = _free_port()
        env = os.environ.copy()
        env["LOCALAPPDATA"] = str(local)
        env["SMIT_PORT"] = str(port)
        env["PYTHONPATH"] = str(ROOT)
        kwargs: dict = {}
        if os.name == "nt":
            kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
        proc = subprocess.Popen(
            [sys.executable, "-m", "backend.serve"],
            cwd=str(ROOT),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            **kwargs,
        )
        try:
            runtime = local / "ShowMediaIntakeTool" / "runtime.json"
            deadline = time.time() + 20
            info: dict = {}
            while time.time() < deadline:
                if runtime.is_file():
                    try:
                        info = json.loads(runtime.read_text(encoding="utf-8"))
                    except (OSError, json.JSONDecodeError):
                        info = {}
                    if info.get("port") and info.get("token"):
                        break
                time.sleep(0.05)
            assert info.get("token"), "backend did not start"
            token = info["token"]

            body = {"show_name": "Demo", "screens": [
                {"id": "SCR01", "name": "Center Blend", "resolution": "1920x1080"},
            ]}
            status, _ = _post(port, body, None)
            assert status == 401, status
            status, text = _post(port, body, token)
            assert status == 200, text
            data = json.loads(text)
            assert data["ok"] is True, data
            assert data["screens"][0]["filename"] == "SCR01_Demo_TestPattern_1920x1080.png"

            status, text = _post(
                port,
                {"show_name": "Demo",
                 "screens": [{"id": "SCR01", "screen_type": 5, "resolution": "10x10"}],
                 "test_patterns": {"info": {"size_percent": 5}}},
                token,
            )
            assert status == 200, text
            assert "Traceback" not in text
            found = [e["message"] for e in json.loads(text)["errors"]]
            assert "Screen type has to be LED, Projection or Display." in found, found
            assert "Info block size has to be from 50 to 200 %." in found, found
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
            for pipe in (proc.stdout, proc.stderr):
                if pipe is not None:
                    pipe.close()
    print("PASS  POST /api/test-patterns/check needs the token and answers in plain English")




def _make_minimal_png(width: int, height: int, *, bit_depth: int = 8, color_type: int = 2, interlace: int = 0) -> bytes:
    """Build a valid minimal PNG with stdlib struct + zlib (no Pillow)."""
    import struct
    import zlib

    def chunk(ctype: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(ctype + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, bit_depth, color_type, 0, 0, interlace)
    bpp = 3 if color_type == 2 else 4
    raw = b"".join(b"\x00" + b"\x00" * (width * bpp) for _ in range(height))
    idat = zlib.compress(raw)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


def _request(port: int, method: str, path: str, body: bytes | None, token: str | None, content_type: str = "application/json") -> tuple[int, str]:
    import urllib.error
    import urllib.request

    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=body, method=method)
    if content_type:
        req.add_header("Content-Type", content_type)
    if token is not None:
        req.add_header("X-SMIT-Token", token)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8")


def test_png_validation_and_path_safety() -> None:
    from modules import test_pattern_export as tpe

    good_png = _make_minimal_png(16, 8)
    tpe.validate_png_bytes(good_png, 16, 8, "SCR01")

    # Reject non-PNG magic bytes
    for bad in (b"not a png at all" * 4, b"\x89PNG" + b"\x00" * 40):
        try:
            tpe.validate_png_bytes(bad, 16, 8, "SCR01")
            raise AssertionError("expected PatternExportError")
        except tpe.PatternExportError as exc:
            assert "Nothing was saved." in str(exc)

    # Reject dimension mismatch
    try:
        tpe.validate_png_bytes(good_png, 32, 8, "SCR01")
        raise AssertionError("expected dimension error")
    except tpe.PatternExportError as exc:
        assert "The image sent is 16 x 8 but SCR01 should be 32 x 8. Nothing was saved." == str(exc)

    # Reject truncated PNG missing IEND
    try:
        tpe.validate_png_bytes(good_png[:-12], 16, 8, "SCR01")
        raise AssertionError("expected missing IEND error")
    except tpe.PatternExportError as exc:
        assert "Nothing was saved." in str(exc)

    # Reject bad bit depth / interlace
    for bad_png in (_make_minimal_png(8, 8, bit_depth=16), _make_minimal_png(8, 8, interlace=1)):
        try:
            tpe.validate_png_bytes(bad_png, 8, 8, "SCR01")
            raise AssertionError("expected format error")
        except tpe.PatternExportError as exc:
            assert "Nothing was saved." in str(exc)

    # Path traversal and symlink escape checks
    root = write_show(base_config([{"id": "SCR01", "name": "Left", "resolution": "16x8"}]))
    folder = tpe.resolve_output_folder(root)
    for bad_name in ("../escape.png", "sub/a.png", "a\\b.png", "notpng.txt"):
        try:
            tpe.verify_target_file_inside_folder(folder, bad_name)
            raise AssertionError(f"expected traversal refusal for {bad_name}")
        except tpe.PatternExportError as exc:
            assert "Nothing was saved." in str(exc)

    # Plain overwrite vs refusal, and NO _replaced folder
    res1 = tpe.write_pattern_png(folder, "SCR01_Demo_TestPattern_16x8.png", good_png, 16, 8, "SCR01", allow_overwrite=False)
    assert res1["replaced"] is False
    assert (folder / "SCR01_Demo_TestPattern_16x8.png").is_file()

    # Refuses silent overwrite when allow_overwrite=False
    try:
        tpe.write_pattern_png(folder, "SCR01_Demo_TestPattern_16x8.png", good_png, 16, 8, "SCR01", allow_overwrite=False)
        raise AssertionError("expected overwrite refusal")
    except tpe.PatternExportError as exc:
        assert "Nothing was saved." in str(exc)

    # Plain overwrite when allow_overwrite=True (NO _replaced folder)
    good_png_rgba = _make_minimal_png(16, 8, color_type=6)
    res2 = tpe.write_pattern_png(folder, "SCR01_Demo_TestPattern_16x8.png", good_png_rgba, 16, 8, "SCR01", allow_overwrite=True)
    assert res2["replaced"] is True
    assert not (folder / "_replaced").exists()
    assert (folder / "SCR01_Demo_TestPattern_16x8.png").read_bytes() == good_png_rgba

    # Symlink escape test (when OS allows symlinks)
    outside = Path(tempfile.mkdtemp(prefix="smit_outside_"))
    sym_show = write_show(base_config([{"id": "SCR01", "name": "Left", "resolution": "16x8"}]))
    (sym_show / "Media" / "_REFERENCE").mkdir(parents=True, exist_ok=True)
    try:
        (sym_show / "Media" / "_REFERENCE" / "TestPatterns").symlink_to(outside, target_is_directory=True)
    except OSError:
        pass
    else:
        try:
            tpe.resolve_output_folder(sym_show)
            raise AssertionError("expected symlink escape refusal")
        except tpe.PatternExportError as exc:
            assert "That folder points outside the show. Nothing was saved." == str(exc)

    print("PASS  PNG validation, path traversal, symlink escape, and plain overwrite checks")


def test_plan_and_export_api() -> None:
    """End-to-end plan + PUT PNG upload against a private backend (no httpx)."""
    import os
    import subprocess
    import time

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        local = Path(tmp) / "local"
        local.mkdir()
        show_root = write_show(base_config([
            {"id": "SCR01", "name": "Main Wall", "resolution": "32x16", "screen_type": "led", "panel_resolution": "16x16"},
        ]))
        port = _free_port()
        env = os.environ.copy()
        env["LOCALAPPDATA"] = str(local)
        env["SMIT_PORT"] = str(port)
        env["PYTHONPATH"] = str(ROOT)
        kwargs: dict = {}
        if os.name == "nt":
            kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
        proc = subprocess.Popen(
            [sys.executable, "-m", "backend.serve"],
            cwd=str(ROOT),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            **kwargs,
        )
        try:
            runtime = local / "ShowMediaIntakeTool" / "runtime.json"
            deadline = time.time() + 20
            info: dict = {}
            while time.time() < deadline:
                if runtime.is_file():
                    try:
                        info = json.loads(runtime.read_text(encoding="utf-8"))
                    except (OSError, json.JSONDecodeError):
                        info = {}
                    if info.get("port") and info.get("token"):
                        break
                time.sleep(0.05)
            assert info.get("token"), "backend did not start"
            token = info["token"]

            plan_payload = {
                "path": str(show_root),
                "show_name": "DemoShowTemplate",
                "screens": [{"id": "SCR01", "name": "Main Wall", "resolution": "32x16", "screen_type": "led", "panel_resolution": "16x16"}],
                "on_exists": "ask",
            }
            # Auth required
            status, _ = _request(port, "POST", "/api/test-patterns/plan", json.dumps(plan_payload).encode(), None)
            assert status == 401, status

            # Plan fresh show -> writable plan_id
            status, text = _request(port, "POST", "/api/test-patterns/plan", json.dumps(plan_payload).encode(), token)
            assert status == 200, text
            plan = json.loads(text)
            assert plan["needs_decision"] is False
            assert plan["plan_id"]
            plan_id = plan["plan_id"]

            # Bad magic bytes rejected
            status, text = _request(port, "PUT", f"/api/test-patterns/plan/{plan_id}/items/0", b"NOT_A_PNG", token, "image/png")
            assert status == 400, (status, text)
            assert "Nothing was saved." in text

            # Wrong dimensions rejected
            wrong_png = _make_minimal_png(16, 16)
            status, text = _request(port, "PUT", f"/api/test-patterns/plan/{plan_id}/items/0", wrong_png, token, "image/png")
            assert status == 400, (status, text)
            assert "Nothing was saved." in text

            # Valid PNG succeeds
            good_png = _make_minimal_png(32, 16)
            status, text = _request(port, "PUT", f"/api/test-patterns/plan/{plan_id}/items/0", good_png, token, "image/png")
            assert status == 200, (status, text)
            saved = json.loads(text)
            assert saved["file"] == "SCR01_DemoShowTemplate_TestPattern_32x16.png"
            assert saved["replaced"] is False
            out_file = show_root / "Media" / "_REFERENCE" / "TestPatterns" / saved["file"]
            assert out_file.read_bytes() == good_png

            # Re-uploading same plan item refused
            status, text = _request(port, "PUT", f"/api/test-patterns/plan/{plan_id}/items/0", good_png, token, "image/png")
            assert status == 400, (status, text)

            # Planning again with on_exists="ask" reports existing file & no plan_id
            status, text = _request(port, "POST", "/api/test-patterns/plan", json.dumps(plan_payload).encode(), token)
            assert status == 200, text
            ask_plan = json.loads(text)
            assert ask_plan["needs_decision"] is True
            assert ask_plan["plan_id"] is None
            assert ask_plan["existing_files"] == ["SCR01_DemoShowTemplate_TestPattern_32x16.png"]

            # Planning with on_exists="replace" performs plain overwrite (no _replaced folder)
            replace_payload = dict(plan_payload, on_exists="replace")
            status, text = _request(port, "POST", "/api/test-patterns/plan", json.dumps(replace_payload).encode(), token)
            assert status == 200, text
            rep_plan = json.loads(text)
            assert rep_plan["needs_decision"] is False
            new_png = _make_minimal_png(32, 16, color_type=6)
            status, text = _request(
                port,
                "PUT",
                f"/api/test-patterns/plan/{rep_plan['plan_id']}/items/0",
                new_png,
                token,
                "image/png",
            )
            assert status == 200, (status, text)
            assert json.loads(text)["replaced"] is True
            assert out_file.read_bytes() == new_png
            assert not (out_file.parent / "_replaced").exists()
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
            for pipe in (proc.stdout, proc.stderr):
                if pipe is not None:
                    pipe.close()
    print("PASS  POST /api/test-patterns/plan and PUT /items/{index} enforce auth, PNG checks, and plain overwrite")


def test_project_name_override() -> None:
    screen = {"id": "SCR01", "name": "House Left", "resolution": "1920x1080"}
    custom = tp.resolve_screen(
        dict(screen, test_pattern={"overrides": {"info": {"project_name_override": "  Gala Night  "}}}),
        None,
        "DemoShowTemplate",
    )
    assert custom["lines"]["project_name"] == "GALA NIGHT", custom["lines"]
    assert custom["settings"]["info"]["project_name_override"] == "Gala Night", custom["settings"]["info"]
    assert custom["errors"] == [], custom["errors"]

    from_show = tp.resolve_screen(screen, {"info": {"project_name_override": "Tour 2027"}}, "DemoShowTemplate")
    assert from_show["lines"]["project_name"] == "TOUR 2027", from_show["lines"]

    blank = tp.resolve_screen(
        dict(screen, test_pattern={"overrides": {"info": {"project_name_override": "   "}}}),
        {"info": {"project_name_override": "Tour 2027"}},
        "DemoShowTemplate",
    )
    assert blank["lines"]["project_name"] == "DEMOSHOWTEMPLATE", blank["lines"]

    plain = tp.resolve_screen(screen, None, "DemoShowTemplate")
    assert plain["lines"]["project_name"] == "DEMOSHOWTEMPLATE", plain["lines"]
    assert plain["settings"]["info"]["project_name_override"] == ""

    too_long = tp.resolve_screen(
        dict(screen, test_pattern={"overrides": {"info": {"project_name_override": "x" * 121}}}),
        None,
        "DemoShowTemplate",
        strict=True,
    )
    assert any("Project Name" in e["message"] for e in too_long["errors"]), too_long["errors"]
    not_text = tp.resolve_screen(
        dict(screen, test_pattern={"overrides": {"info": {"project_name_override": 5}}}),
        None,
        "DemoShowTemplate",
        strict=True,
    )
    assert any("Project Name" in e["message"] for e in not_text["errors"]), not_text["errors"]
    print("PASS  custom Project Name override, blank falls back to the show name")


def main() -> None:
    test_defaults_and_merge()
    test_default_styles()
    test_fixtures()
    test_lines_and_names()
    test_project_name_override()
    test_display_names()
    test_validation_messages()
    test_limits_do_not_block_save()
    test_backward_compatibility_and_round_trip()
    test_load_is_permissive()
    test_check()
    test_check_api()
    test_png_validation_and_path_safety()
    test_plan_and_export_api()
    print("All test pattern tests passed.")


if __name__ == "__main__":
    main()
