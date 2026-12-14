"""Codec identity, alpha, variable frame rate, and growing-file checks.

Fixtures are ffprobe JSON. No ffprobe binary is required.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from modules.config import _build_show_config
from modules.ffprobe_wrapper import specs_from_ffprobe_data
from modules.file_stability import STILL_BEING_WRITTEN, is_partial_or_temp
from modules.intake import (
    Action,
    build_intake_plan,
    execute_plan,
    validate_file_specs,
    walk_source,
)
from modules.media_validation import get_known_codecs, identify_codec

FIXTURES = ROOT / "scripts" / "fixtures" / "ffprobe"


def _load(name: str):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _specs(name: str):
    return specs_from_ffprobe_data(_load(name))


def _config(codecs: list[str] | None = None, preferred: list[str] | None = None):
    expected = codecs or ["prores_422_hq", "h264", "prores_4444"]
    return _build_show_config(
        {
            "schema_version": 2,
            "preset": "pixera",
            "show_name": "Validation",
            "show_date": "2026-12-14",
            "operator": {"company_name": "Co", "name": "Op", "email": "op@test.com"},
            "expected_specs": {
                "framerate": 30,
                "color_space": "bt709",
                "color_range": "tv",
                "audio_sample_rate": 48000,
                "audio_channels": 2,
            },
            "expected_codecs": expected,
            "preferred_codecs": preferred or expected,
            "screens": [{"id": "SCR01", "name": "Main", "resolution": "1920x1080"}],
            "validation_strictness": {
                "resolution": "strict",
                "framerate": "strict",
                "codec": "strict",
                "codec_flavor": "warn",
                "color_space": "ignore",
                "color_range": "ignore",
                "audio_sample_rate": "ignore",
                "audio_channels": "ignore",
                "screen_id": "strict",
            },
            "intake": {"mode": "routed"},
            "output_specs": {"mode": "uniform"},
        }
    )


def _judge(name: str, config=None):
    specs = _specs(name)
    warnings: list[str] = []
    failures: list[str] = []
    infos: list[str] = []
    validate_file_specs(
        specs,
        config or _config(),
        warnings,
        failures,
        target_screen_id="SCR01",
        infos=infos,
    )
    return specs, warnings, failures, infos


def test_codec_families_from_fixtures() -> None:
    expected = {
        "prores_hq.json": ("prores_422_hq", "ProRes 422 HQ", False, 10),
        "prores_4444_alpha.json": ("prores_4444", "ProRes 4444", True, None),
        "prores_4444_no_alpha.json": ("prores_4444", "ProRes 4444", False, None),
        "prores_4444_decode12.json": ("prores_4444", "ProRes 4444", True, None),
        "prores_lt_tag_only.json": ("prores_422_lt", "ProRes LT", False, 8),
        "prores_profile_wins.json": ("prores_422_hq", "ProRes 422 HQ", False, 10),
        "hap.json": ("hap", "HAP", False, 8),
        "hap_alpha.json": ("hap_alpha", "HAP Alpha", True, 8),
        "hap_q.json": ("hap_q", "HAP Q", False, 8),
        "hap_q_alpha.json": ("hap_q_alpha", "HAP Q Alpha", True, 8),
        "hap7.json": ("hap7", "HAP 7", False, 8),
        "dxv.json": ("dxv", "DXV High", None, 8),
        "dxv_dxd3.json": ("dxv", "DXV", None, 8),
        "dxv_dxt1.json": ("dxv", "DXV DXT1", False, 8),
        "dxv_dxt5.json": ("dxv", "DXV DXT5", True, 8),
        "dxv_ycg6.json": ("dxv", "DXV YCG6", False, 8),
        "dxv_yg10.json": ("dxv", "DXV YG10", True, 8),
        "notchlc.json": ("notchlc", "NotchLC", False, 8),
        "h264.json": ("h264", "H.264 High", False, 8),
        "h265.json": ("h265", "H.265 Main", False, 10),
        "h264_mkv.json": ("h264", "H.264 High", False, 8),
        "h264_avi.json": ("h264", "H.264 High", False, 8),
        "empty_tag_h264.json": ("h264", "H.264 High", False, 8),
        "png_alpha.json": ("png", "PNG", True, 8),
        "jpeg_no_alpha.json": ("jpeg", "JPEG", False, 8),
        "unknown.json": (None, "ffv1", False, 8),
    }
    for name, (codec_id, label, alpha, depth) in expected.items():
        specs = _specs(name)
        assert specs.probe_succeeded, name
        assert specs.codec_id == codec_id, (name, specs.codec_id)
        assert specs.codec_label == label, (name, specs.codec_label)
        assert specs.has_alpha is alpha, (name, specs.has_alpha, specs.pix_fmt)
        assert specs.bit_depth == depth, (name, specs.bit_depth)
    print("PASS  fixtures identify codec, alpha, and bit depth")


def test_mkv_does_not_fall_through_to_unknown() -> None:
    config = _config(["h264"])
    specs, warnings, failures, _infos = _judge("h264_mkv.json", config)
    assert specs.codec_id == "h264"
    assert not failures, failures
    assert not any("unknown codec" in item.lower() for item in failures + warnings)
    assert not any("prores tag" in item.lower() for item in failures + warnings)
    print("PASS  MKV H.264 resolves from codec_name, not the container tag")


def test_unknown_codec_is_plain_language() -> None:
    _specs_obj, _warnings, failures, _infos = _judge("unknown.json", _config(["prores_422_hq"]))
    assert failures
    text = " ".join(failures)
    assert "could not be matched" in text
    assert "Traceback" not in text
    assert "no recognised ProRes tag" not in text
    print("PASS  an unknown codec is a plain sentence, not a traceback")


def test_known_codec_outside_the_show_list() -> None:
    _specs_obj, warnings, failures, infos = _judge("h264.json", _config(["prores_422_hq"]))
    assert failures
    text = failures[0]
    assert "H.264" in text
    assert "h264" in text
    assert "not in the allowed list" in text
    assert not warnings
    assert not any("alpha" in item.lower() for item in failures)
    assert any("no alpha" in item.lower() for item in infos)
    print("PASS  a known codec outside the show list names the config id")


def test_alpha_is_info_not_a_route() -> None:
    config = _config(["prores_4444"])
    specs, warnings, failures, infos = _judge("prores_4444_alpha.json", config)
    assert specs.has_alpha is True
    assert not failures, failures
    assert not any("alpha" in item.lower() for item in warnings)
    assert any("prores 4444, alpha" in item.lower() for item in infos)
    assert any("bit decode" in item.lower() for item in infos)
    assert not any(item.endswith("12-bit.") or " 12-bit," in item or item.endswith("10-bit.") for item in infos)
    bare, bare_warnings, bare_failures, bare_infos = _judge("prores_4444_no_alpha.json", config)
    assert bare.has_alpha is False
    assert not bare_failures
    assert any("no alpha" in item.lower() for item in bare_infos)
    assert not any("alpha" in item.lower() for item in bare_warnings + bare_failures)
    print("PASS  alpha is reported as info and does not fail the file")


def test_dxv_rgba_is_not_alpha_unless_the_texture_says_so() -> None:
    # ffmpeg 8.1.1: profile unknown, tag DXD3, pix_fmt rgba, no texture name.
    # DXD3 is not alpha. Resolume DXV3 can carry alpha under that same tag.
    unknown, _warnings, _failures, infos = _judge("dxv_dxd3.json", _config(["dxv"]))
    assert unknown.codec_id == "dxv"
    assert unknown.codec_label == "DXV"
    assert unknown.profile is None
    assert unknown.codec_tag == "DXD3"
    assert unknown.pix_fmt == "rgba"
    assert unknown.has_alpha is None
    assert "DXV, alpha can't be read from the file header." in infos
    assert not any("with an alpha channel" in item.lower() for item in infos)
    older, _w2, _f2, older_infos = _judge("dxv.json", _config(["dxv"]))
    assert older.has_alpha is None
    assert "DXV, alpha can't be read from the file header." in older_infos
    dxt1 = _specs("dxv_dxt1.json")
    assert dxt1.pix_fmt == "rgba"
    assert dxt1.has_alpha is False
    _dxt1, _w, _f, dxt1_infos = _judge("dxv_dxt1.json", _config(["dxv"]))
    assert any("no alpha" in item.lower() for item in dxt1_infos)
    assert _specs("dxv_dxt5.json").has_alpha is True
    assert _specs("dxv_ycg6.json").has_alpha is False
    assert _specs("dxv_yg10.json").has_alpha is True
    print("PASS  DXV alpha follows the texture, not an rgba decode")


def test_prores_4444_decode_depth_is_not_the_master() -> None:
    specs, _warnings, _failures, infos = _judge("prores_4444_decode12.json", _config(["prores_4444"]))
    assert specs.bit_depth is None
    assert specs.bit_depth_label == "12-bit decode"
    assert specs.has_alpha is True
    assert any(item == "ProRes 4444, alpha, 12-bit decode." for item in infos)
    print("PASS  ProRes 4444 reports decode depth instead of a master depth")


def test_hap_alpha_without_an_alpha_pix_fmt() -> None:
    specs = _specs("hap_alpha.json")
    assert specs.pix_fmt == "yuv422p"
    assert specs.has_alpha is True
    print("PASS  HAP Alpha counts as alpha even when pix_fmt omits it")


def test_vfr_warning_and_ntsc_is_not_vfr() -> None:
    variable = _specs("h264_vfr.json")
    assert variable.variable_frame_rate
    assert variable.vfr_reason
    assert variable.vfr_reason == (
        "Variable frame rate: the header says 60 fps but it averages 23.98 fps. "
        "Playback may stutter on the media server."
    )
    assert "while" not in variable.vfr_reason
    assert "frames over" not in variable.vfr_reason
    config = _config(["h264"])
    # Expected fps is 30, and the container rate is 60, so the fps check also fails.
    # A second config at 60 isolates the VFR warning.
    data_rate = _config(["h264"])
    data_rate.expected_specs.framerate = 60
    _specs_obj, warnings, failures, _infos = _judge("h264_vfr.json", data_rate)
    assert any("variable frame rate" in item.lower() for item in warnings)
    assert not any("variable frame rate" in item.lower() for item in failures)

    ntsc = _specs("h264_ntsc.json")
    assert not ntsc.variable_frame_rate, ntsc.vfr_reason
    counted = _specs("h264_frame_count.json")
    assert counted.variable_frame_rate
    assert counted.vfr_reason == (
        "Variable frame rate: the header says 30 fps but 150 frames over 10 seconds "
        "average 15 fps. Playback may stutter on the media server."
    )
    short = _specs("h264_short.json")
    assert not short.variable_frame_rate
    still = _specs("png_alpha.json")
    assert not still.variable_frame_rate
    print("PASS  variable frame rate warns; 29.97 vs 30 and short clips do not")


def test_still_skips_codec_check() -> None:
    _specs_obj, warnings, failures, infos = _judge("png_alpha.json", _config(["prores_422_hq"]))
    assert not any("codec" in item.lower() or "allowed list" in item.lower() for item in failures + warnings)
    assert any("alpha" in item.lower() for item in infos)
    print("PASS  a PNG still skips the codec list and still reports alpha")


def test_tag_fallback_and_profile_priority() -> None:
    assert identify_codec("prores", None, "apch") == "prores_422_hq"
    assert identify_codec("prores", "LT", "apch") == "prores_422_lt"
    assert identify_codec(None, None, "HapY") == "hap_q"
    assert identify_codec("hap", None, None) == "hap"
    assert identify_codec("hevc", "Main", None) == "h265"
    assert identify_codec("dxv", None, "not-a-fourcc") == "dxv"
    known = get_known_codecs()
    for codec_id in ("prores_422_hq", "h264", "h265", "notchlc", "hap", "hap_q_alpha", "hap7", "dxv"):
        assert codec_id in known
    assert "png" not in known
    print("PASS  profile wins over the tag, and new codec ids are in the editor list")


def test_partial_names_are_ignored() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        kept = root / "SCR01_Opening_v01_20260618.mov"
        kept.write_bytes(b"mov")
        (root / "clip.mov.part").write_bytes(b"part")
        (root / "clip.tmp").write_bytes(b"tmp")
        (root / "clip.crdownload").write_bytes(b"chrome")
        (root / "~$clip.mov").write_bytes(b"office")
        cache = root / ".dropbox.cache" / "clip.mov"
        cache.parent.mkdir()
        cache.write_bytes(b"dropbox")
        found = walk_source(root)
        assert found == [kept]
        assert is_partial_or_temp(root / "Clip.TMP")
        assert is_partial_or_temp(cache)
    print("PASS  partial and temp names are left out of the scan")


def _show_config():
    config = _config(["prores_422_hq"])
    config.expected_specs.framerate = 30
    return config


def _good_specs():
    specs = _specs("prores_hq.json")
    specs.media_kind = "video"
    return specs


def test_growing_file_is_not_copied() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        show = root / "show"
        show.mkdir()
        source = root / "delivery"
        name = "SCR01_Opening_v01_20260618.mov"
        target = source / name
        target.parent.mkdir()
        target.write_bytes(b"aaaa")

        def grow(_seconds: float) -> None:
            target.write_bytes(target.read_bytes() + b"bbbb")

        with patch("modules.intake.probe_file", return_value=_good_specs()):
            plans, _stale = build_intake_plan(
                source,
                _show_config(),
                show,
                stability_window=0.0,
                stability_sleep=grow,
            )
        assert len(plans) == 1
        plan = plans[0]
        assert plan.action is Action.HOLD, (plan.action, plan.failures, plan.warnings)
        assert any(STILL_BEING_WRITTEN in item for item in plan.infos)
        assert not plan.failures

        result = execute_plan(
            plans,
            show,
            stability_window=0.0,
            stability_sleep=lambda _seconds: None,
        )
        assert result.copied == []
        assert result.copy_failures == []
        assert result.routed_to_review == []
        assert result.waiting == [target]
        assert result.items
        assert all(item.outcome == "waiting" for item in result.items)
        assert not (show / "Media" / "SCR01" / name).exists()
    print("PASS  a growing file is not copied and is not a failure")


def test_growth_at_execute_is_not_a_failure() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        show = root / "show"
        show.mkdir()
        source = root / "delivery"
        name = "SCR01_Opening_v01_20260618.mov"
        target = source / name
        target.parent.mkdir()
        target.write_bytes(b"still-at-scan")
        with patch("modules.intake.probe_file", return_value=_good_specs()):
            plans, _stale = build_intake_plan(
                source,
                _show_config(),
                show,
                stability_window=0.0,
                stability_sleep=lambda _seconds: None,
            )
        assert plans[0].action is Action.COPY, (plans[0].action, plans[0].failures, plans[0].warnings)

        def grow(_seconds: float) -> None:
            target.write_bytes(target.read_bytes() + b"-more")

        result = execute_plan(
            plans,
            show,
            stability_window=0.0,
            stability_sleep=grow,
        )
        assert result.copied == []
        assert result.copy_failures == []
        assert result.waiting == [target]
        assert not (show / "Media" / "SCR01" / name).exists()
    print("PASS  a file that grows at execute time is held, not failed")


def test_cli_waiting_does_not_change_exit_code() -> None:
    import io
    import cli_intake
    from modules.file_stability import StabilityResult
    import modules.file_stability as file_stability

    previous = file_stability.STABILITY_WINDOW_SEC
    file_stability.STABILITY_WINDOW_SEC = 0.0
    try:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            show = root / "show"
            show.mkdir()
            payload = {
                "schema_version": 2,
                "preset": "pixera",
                "show_name": "Validation",
                "show_date": "2026-12-14",
                "operator": {"company_name": "Co", "name": "Op", "email": "op@test.com"},
                "expected_specs": {
                    "framerate": 30,
                    "color_space": None,
                    "color_range": None,
                    "audio_sample_rate": None,
                    "audio_channels": None,
                },
                "expected_codecs": ["prores_422_hq"],
                "preferred_codecs": ["prores_422_hq"],
                "screens": [{"id": "SCR01", "name": "Main", "resolution": "1920x1080"}],
                "validation_strictness": {
                    "resolution": "strict",
                    "framerate": "strict",
                    "codec": "strict",
                    "codec_flavor": "warn",
                    "color_space": "ignore",
                    "color_range": "ignore",
                    "audio_sample_rate": "ignore",
                    "audio_channels": "ignore",
                    "screen_id": "strict",
                },
                "intake": {"mode": "routed"},
                "output_specs": {"mode": "uniform"},
            }
            (show / "show_config.json").write_text(json.dumps(payload), encoding="utf-8")
            source = root / "delivery"
            name = "SCR01_Opening_v01_20260618.mov"
            target = source / name
            target.parent.mkdir()
            target.write_bytes(b"growing")

            def unstable(paths, window_sec=None, sleep=None):
                del window_sec, sleep
                return {
                    str(path): StabilityResult(False, STILL_BEING_WRITTEN, "size 1 -> 2")
                    for path in paths
                }

            stdout = io.StringIO()
            stderr = io.StringIO()
            with (
                patch("modules.cli_batch.check_ffprobe_available", return_value=True),
                patch("modules.intake.probe_file", return_value=_good_specs()),
                patch("modules.intake.assess_stability", side_effect=unstable),
                patch("sys.stdout", stdout),
                patch("sys.stderr", stderr),
            ):
                code = cli_intake.main(
                    ["intake", "--show", str(show), "--source", str(source), "--yes", "--json"]
                )
            assert code == 0, code
            summary = json.loads(stdout.getvalue())
            assert summary["exit_code"] == 0
            assert summary["results"]["failed"] == 0
            assert summary["results"]["waiting"] == 1
            assert summary["results"]["copied"] == 0
            assert summary["items"][0]["outcome"] == "waiting"
            assert summary["items"][0]["action"] == "HOLD"
            assert summary["items"][0]["destination"] is None
            assert "copied" in summary["results"]
            assert not (show / "Media" / "SCR01" / name).exists()
    finally:
        file_stability.STABILITY_WINDOW_SEC = previous
    print("PASS  a waiting file keeps exit code 0")


def main() -> None:
    test_codec_families_from_fixtures()
    test_mkv_does_not_fall_through_to_unknown()
    test_unknown_codec_is_plain_language()
    test_known_codec_outside_the_show_list()
    test_alpha_is_info_not_a_route()
    test_dxv_rgba_is_not_alpha_unless_the_texture_says_so()
    test_prores_4444_decode_depth_is_not_the_master()
    test_hap_alpha_without_an_alpha_pix_fmt()
    test_vfr_warning_and_ntsc_is_not_vfr()
    test_still_skips_codec_check()
    test_tag_fallback_and_profile_priority()
    test_partial_names_are_ignored()
    test_growing_file_is_not_copied()
    test_growth_at_execute_is_not_a_failure()
    test_cli_waiting_does_not_change_exit_code()
    print("All media validation tests passed.")


if __name__ == "__main__":
    main()
