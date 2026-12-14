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


def main() -> int:
    tests = [
        test_save_failure_before_replace_keeps_original,
        test_write_failure_midway_keeps_original,
        test_backup_is_previous_version,
        test_replace_retries_on_permission_error,
        test_migrate_is_atomic,
        test_recent_shows_corrupt_file_is_quarantined,
        test_interrupted_save_process,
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
