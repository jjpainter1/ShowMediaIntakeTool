"""Config save and load resilience tests (v2.2.2 data-safety patch)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from modules.config import (
    ConfigError,
    ConfigInvalidError,
    load_config,
    migrate_v1_config,
    save_config,
)


def _valid_config(show_name: str = "TestShow") -> dict:
    return {
        "schema_version": 2,
        "preset": "pixera",
        "show_name": show_name,
        "show_date": "2026-07-27",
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
        "screens": [{"id": "SCR01", "name": "Main", "resolution": "1920x1080"}],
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


def _part_files(folder: Path) -> list[Path]:
    return [path for path in folder.glob("*.smit-part") if path.is_file()]


def test_save_failure_before_replace_keeps_original() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        show = Path(tmp)
        path = save_config(show, _valid_config("Original"))
        before = path.read_bytes()
        with patch("modules.fsutil.os.replace", side_effect=OSError("replace failed")):
            try:
                save_config(show, _valid_config("Changed"))
            except OSError:
                pass
            else:
                raise AssertionError("save_config should raise when replace fails")
        assert path.read_bytes() == before
        assert _part_files(show) == []
    print("PASS  save failure before replace keeps the original config")


def test_write_failure_midway_keeps_original() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        show = Path(tmp)
        path = save_config(show, _valid_config("Original"))
        before = path.read_bytes()
        real_open = Path.open

        def broken_open(self: Path, *args, **kwargs):
            handle = real_open(self, *args, **kwargs)
            mode = args[0] if args else kwargs.get("mode", "r")
            if self.name.endswith(".smit-part") and "w" in str(mode):
                def boom(_data):
                    raise OSError("disk full mid-write")

                handle.write = boom  # type: ignore[method-assign]
            return handle

        with patch.object(Path, "open", broken_open):
            try:
                save_config(show, _valid_config("Changed"))
            except OSError:
                pass
            else:
                raise AssertionError("save_config should raise when the temp write fails")
        assert path.read_bytes() == before
        assert _part_files(show) == []
    print("PASS  mid-write failure keeps the original config")


def test_backup_is_previous_version() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        show = Path(tmp)
        save_config(show, _valid_config("First"))
        first = (show / "show_config.json").read_bytes()
        save_config(show, _valid_config("Second"))
        backup = show / "show_config.json.bak"
        assert backup.is_file()
        assert backup.read_bytes() == first
        assert json.loads((show / "show_config.json").read_text(encoding="utf-8"))["show_name"] == "Second"
    print("PASS  show_config.json.bak is the previous save")


def test_replace_retries_on_permission_error() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        show = Path(tmp)
        save_config(show, _valid_config("Original"))
        real_replace = os.replace
        attempts = {"n": 0}

        def flaky(src, dst):
            attempts["n"] += 1
            if attempts["n"] <= 2:
                raise PermissionError("locked")
            return real_replace(src, dst)

        with patch("modules.fsutil.os.replace", side_effect=flaky):
            with patch("modules.fsutil.time.sleep"):
                save_config(show, _valid_config("Retried"))
        assert attempts["n"] == 3
        assert json.loads((show / "show_config.json").read_text(encoding="utf-8"))["show_name"] == "Retried"

        before = (show / "show_config.json").read_bytes()
        with patch("modules.fsutil.os.replace", side_effect=PermissionError("locked")):
            with patch("modules.fsutil.time.sleep"):
                try:
                    save_config(show, _valid_config("Blocked"))
                except ConfigError as exc:
                    message = str(exc)
                else:
                    raise AssertionError("five permission errors should raise ConfigError")
        assert "another program is using it" in message
        assert "previous version was not changed" in message
        assert (show / "show_config.json").read_bytes() == before
        assert _part_files(show) == []
    print("PASS  replace retries on permission errors, then raises a clear ConfigError")


def test_migrate_is_atomic() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        show = Path(tmp)
        original = {"show_name": "Legacy", "screens": []}
        config_path = show / "show_config.json"
        original_text = json.dumps(original, indent=2)
        config_path.write_text(original_text, encoding="utf-8")

        real_replace = os.replace
        calls = {"n": 0}

        def fail_second(src, dst):
            calls["n"] += 1
            if calls["n"] == 2:
                raise OSError("config replace failed")
            return real_replace(src, dst)

        with patch("modules.fsutil.os.replace", side_effect=fail_second):
            try:
                migrate_v1_config(show)
            except OSError:
                pass
            else:
                raise AssertionError("migration should surface a failed config replace")
        assert config_path.read_text(encoding="utf-8") == original_text
        assert (show / "show_config.v1.bak.json").is_file()
        assert _part_files(show) == []
        # The existing "backup already exists" rule still applies after a failed replace.
        (show / "show_config.v1.bak.json").unlink()

        backup = migrate_v1_config(show)
        assert backup.name == "show_config.v1.bak.json"
        assert json.loads(backup.read_text(encoding="utf-8"))["show_name"] == "Legacy"
        migrated = json.loads(config_path.read_text(encoding="utf-8"))
        assert migrated["schema_version"] == 2
        assert migrated["show_name"] == "Legacy"
    print("PASS  v1 migration writes the backup first and does not truncate on failure")


def test_recent_shows_corrupt_file_is_quarantined() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        local = Path(tmp)
        with patch.dict(os.environ, {"LOCALAPPDATA": str(local)}):
            from modules.recent_shows import load_recent_shows

            root = local / "ShowMediaIntakeTool"
            root.mkdir()
            recent = root / ".recent_shows.json"
            recent.write_text("{not json", encoding="utf-8")
            assert load_recent_shows() == []
            quarantined = root / ".recent_shows.json.corrupt"
            assert quarantined.is_file()
            assert not recent.exists()
            assert quarantined.read_text(encoding="utf-8") == "{not json"
    print("PASS  corrupt recent-shows file is renamed aside instead of dropped silently")


def test_interrupted_save_process() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        show = Path(tmp)
        path = save_config(show, _valid_config("Original"))
        before = path.read_bytes()
        script = (
            "import json, os, sys\n"
            "from pathlib import Path\n"
            f"sys.path.insert(0, {str(ROOT)!r})\n"
            "from modules.config import save_config\n"
            "save_config(Path(sys.argv[1]), json.loads(sys.argv[2]))\n"
        )
        env = os.environ.copy()
        env["SMIT_ENABLE_FAULTS"] = "1"
        env["SMIT_FAULT"] = "config_before_replace"
        completed = subprocess.run(
            [sys.executable, "-c", script, str(show), json.dumps(_valid_config("Crashed"))],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert completed.returncode != 0, completed.stderr
        assert path.read_bytes() == before
        assert _part_files(show), "the temp file should still be on disk after the crash hook"
        save_config(show, _valid_config("Recovered"))
        assert json.loads(path.read_text(encoding="utf-8"))["show_name"] == "Recovered"
        assert _part_files(show) == []
    print("PASS  a killed save leaves the original intact and the next save cleans up")


def _write_show(folder: Path, data: object) -> Path:
    path = folder / "show_config.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_missing_required_strictness_keys_default() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        show = Path(tmp)
        data = _valid_config()
        data["validation_strictness"] = {}
        _write_show(show, data)
        config = load_config(show)
        assert config.validation_strictness["resolution"] == "strict"
        assert config.validation_strictness["framerate"] == "strict"
        assert config.validation_strictness["codec"] == "strict"
        assert config.validation_strictness["codec_flavor"] == "warn"
        assert config.validation_strictness["color_space"] == "warn"
        assert config.validation_strictness["color_range"] == "warn"
        assert config.validation_strictness["audio_sample_rate"] == "info"
        assert config.validation_strictness["audio_channels"] == "info"
        missing = [note for note in config.load_notes if "was missing" in note]
        assert len(missing) == 8
        assert any("codec_flavor" in note and "warn" in note for note in missing)
    print("PASS  missing strictness keys use starter-template defaults and are noted")


def test_scan_does_not_keyerror() -> None:
    from modules.ffprobe_wrapper import MediaSpecs
    from modules.intake import plan_file

    specs = MediaSpecs(
        width=1920,
        height=1080,
        framerate=30.0,
        codec_name="prores",
        codec_tag="apch",
        color_space="bt709",
        color_range="tv",
        audio_sample_rate=48000,
        audio_channels=2,
        duration_seconds=1.0,
        probe_succeeded=True,
        probe_error=None,
    )
    with tempfile.TemporaryDirectory() as tmp:
        show = Path(tmp)
        data = _valid_config()
        data["validation_strictness"] = {}
        _write_show(show, data)
        (show / "Media").mkdir()
        config = load_config(show)
        source = show / "Clip.mov"
        source.write_bytes(b"clip")
        with patch("modules.intake.probe_file", return_value=specs):
            plan = plan_file(source, config, show)
        assert plan.failures is not None
    print("PASS  a scan with empty validation_strictness does not raise KeyError")


def test_invalid_strictness_value_is_clear_error() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        show = Path(tmp)
        data = _valid_config()
        data["validation_strictness"]["codec"] = "sometimes"
        _write_show(show, data)
        try:
            load_config(show)
        except ConfigInvalidError as exc:
            message = str(exc)
        else:
            raise AssertionError("an unknown strictness value should be rejected")
        assert "validation_strictness.codec" in message
        assert "sometimes" in message
        assert "strict" in message
    print("PASS  an invalid strictness value is a clear error, not a guess")


def test_resolution_variants_normalised() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        show = Path(tmp)
        data = _valid_config()
        data["screens"] = [
            {"id": "SCR01", "name": "Main", "resolution": "1920×1080"},
            {"id": "SCR02", "name": "Side", "resolution": "1920X1080"},
            {"id": "SCR03", "name": "Wide", "resolution": " 3840 x 2160 "},
        ]
        _write_show(show, data)
        config = load_config(show)
        assert config.screens[0].size == (1920, 1080)
        assert config.screens[0].resolution == "1920x1080"
        assert config.screens[1].resolution == "1920x1080"
        assert config.screens[2].size == (3840, 2160)
        assert any("1920×1080" in note and "1920x1080" in note for note in config.load_notes)
    print("PASS  resolution text with ×, X, and spaces is read as width x height")


def test_bad_resolution_blocks_scan_not_load() -> None:
    from modules.intake import build_intake_plan

    with tempfile.TemporaryDirectory() as tmp:
        show = Path(tmp)
        data = _valid_config()
        data["screens"] = [
            {"id": "SCR01", "name": "Main", "resolution": "1920x1080"},
            {"id": "SCR02", "name": "Side", "resolution": "19x"},
        ]
        _write_show(show, data)
        config = load_config(show)
        assert config.show_name == "TestShow"
        source = show / "delivery"
        source.mkdir()
        try:
            build_intake_plan(source, config, show)
        except ValueError as exc:
            message = str(exc)
        else:
            raise AssertionError("an unusable resolution should refuse the scan")
        assert "Can't scan" in message
        assert "SCR02" in message
        assert "19x" in message
        assert "1920x1080" in message
    print("PASS  a bad resolution still loads, and the scan explains how to fix it")


def test_non_object_json_clear_error() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        show = Path(tmp)
        for payload, kind in (("[]", "a list"), ('"hello"', "a string"), ("12", "a number")):
            (show / "show_config.json").write_text(payload, encoding="utf-8")
            try:
                load_config(show)
            except ConfigInvalidError as exc:
                message = str(exc)
            else:
                raise AssertionError(f"{payload} should not load")
            assert "JSON object" in message
            assert kind in message
    print("PASS  a JSON list, string, or number is explained instead of crashing")


def test_non_numeric_schema_version() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        show = Path(tmp)
        data = _valid_config()
        data["schema_version"] = "two"
        _write_show(show, data)
        try:
            load_config(show)
        except ConfigInvalidError as exc:
            message = str(exc)
        else:
            raise AssertionError("a non-numeric schema_version should be rejected")
        assert "different version" in message
        assert "two" in message
    print("PASS  a non-numeric schema_version is a clear version error")


def test_schema_version_3_rejected() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        show = Path(tmp)
        data = _valid_config()
        data["schema_version"] = 3
        _write_show(show, data)
        try:
            load_config(show)
        except ConfigInvalidError as exc:
            message = str(exc)
        else:
            raise AssertionError("schema_version 3 should be rejected")
        assert "different version" in message
    print("PASS  schema_version other than 2 is rejected")


def test_bom_file_loads() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        show = Path(tmp)
        raw = json.dumps(_valid_config()).encode("utf-8")
        (show / "show_config.json").write_bytes(b"\xef\xbb\xbf" + raw)
        config = load_config(show)
        assert config.show_name == "TestShow"
    print("PASS  a UTF-8 BOM from PowerShell Set-Content still loads")


def test_truncated_json_message_has_line_and_column() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        show = Path(tmp)
        (show / "show_config.json").write_text('{\n  "show_name": ', encoding="utf-8")
        (show / "show_config.json.bak").write_text("{}\n", encoding="utf-8")
        try:
            load_config(show)
        except ConfigInvalidError as exc:
            message = str(exc)
        else:
            raise AssertionError("truncated JSON should not load")
        assert "line" in message
        assert "column" in message
        assert "show_config.json.bak" in message
    print("PASS  truncated JSON names the line and column and mentions the backup")


def test_unreadable_file_message() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        show = Path(tmp)
        _write_show(show, _valid_config())
        with patch.object(Path, "read_text", side_effect=PermissionError("busy")):
            try:
                load_config(show)
            except ConfigInvalidError as exc:
                message = str(exc)
            else:
                raise AssertionError("an unreadable config should be a ConfigInvalidError")
        assert "Can't read show_config.json" in message
        assert "another program" in message
    print("PASS  a config that can't be read explains that another program may be using it")


def test_json_array_is_not_offered_migration() -> None:
    from fastapi import HTTPException

    from backend.routes.shows import load_show

    with tempfile.TemporaryDirectory() as tmp:
        show = Path(tmp)
        (show / "show_config.json").write_text("[]", encoding="utf-8")
        try:
            load_show(str(show))
        except HTTPException as exc:
            assert exc.status_code == 400
            detail = str(exc.detail)
        else:
            raise AssertionError("a JSON array should not load")
        assert "list" in detail
        assert "migration" not in detail.lower()
    print("PASS  a JSON array is an error, not a v1 migration prompt")


def test_ws_catch_all_does_not_leak_raw_exception_text() -> None:
    from modules.logsetup import user_message_for_unexpected

    message = user_message_for_unexpected(KeyError("resolution"), "scanning")
    assert "resolution" not in message
    assert "Traceback" not in message
    assert "KeyError" not in message
    assert "scanning" in message
    assert "log" in message
    print("PASS  unexpected scan errors do not show the raw exception text")


def test_cli_prints_defaulted_strictness_notes() -> None:
    import io

    from cli_intake import _print_config_load_notes

    with tempfile.TemporaryDirectory() as tmp:
        show = Path(tmp)
        data = _valid_config()
        data["validation_strictness"] = {}
        _write_show(show, data)
        config = load_config(show)
        buffer = io.StringIO()
        with patch("sys.stdout", buffer):
            _print_config_load_notes(config)
        text = buffer.getvalue()
        assert "loaded with default settings" in text
        assert "was missing" in text
        assert "codec_flavor" in text
    print("PASS  the CLI prints defaulted strictness notes")


def test_config_retry_eof_exits_plainly() -> None:
    from modules.setup import load_config_with_retry

    with tempfile.TemporaryDirectory() as tmp:
        show = Path(tmp)
        with patch("modules.setup.load_config", side_effect=ConfigInvalidError("strictness is wrong")):
            with patch("modules.setup.open_in_editor", side_effect=AssertionError("editor opened")):
                with patch("builtins.input", side_effect=EOFError):
                    try:
                        load_config_with_retry(show)
                    except SystemExit as exc:
                        assert exc.code == 1
                    else:
                        raise AssertionError("EOF should leave the prompt")
    print("PASS  EOF at the config prompt exits without a traceback")


def main() -> int:
    tests = [
        test_save_failure_before_replace_keeps_original,
        test_write_failure_midway_keeps_original,
        test_backup_is_previous_version,
        test_replace_retries_on_permission_error,
        test_migrate_is_atomic,
        test_recent_shows_corrupt_file_is_quarantined,
        test_interrupted_save_process,
        test_missing_required_strictness_keys_default,
        test_scan_does_not_keyerror,
        test_invalid_strictness_value_is_clear_error,
        test_resolution_variants_normalised,
        test_bad_resolution_blocks_scan_not_load,
        test_non_object_json_clear_error,
        test_non_numeric_schema_version,
        test_schema_version_3_rejected,
        test_bom_file_loads,
        test_truncated_json_message_has_line_and_column,
        test_unreadable_file_message,
        test_json_array_is_not_offered_migration,
        test_ws_catch_all_does_not_leak_raw_exception_text,
        test_cli_prints_defaulted_strictness_notes,
        test_config_retry_eof_exits_plainly,
    ]
    failures = 0
    for test in tests:
        try:
            test()
        except Exception as exc:  # noqa: BLE001
            failures += 1
            print(f"FAIL  {test.__name__}: {exc}")
    if failures:
        print(f"\n{failures} test(s) failed.")
        return 1
    print("\nAll config resilience tests passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
