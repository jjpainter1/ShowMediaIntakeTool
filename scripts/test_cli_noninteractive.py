"""Non-interactive CLI: dry-run, copy, lock, config, JSON, and the menu path."""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import threading
from datetime import date
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import cli_intake
from modules.ffprobe_wrapper import MediaSpecs
from modules.filename_parser import FullMatch, ParsedFilename
from modules.intake_lock import show_intake_lock


def _config(*, strictness: dict | None = None) -> dict:
    data = {
        "schema_version": 2,
        "preset": "pixera",
        "show_name": "CLI Test",
        "show_date": "2026-06-18",
        "operator": {"name": "Op", "email": "op@test.com"},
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
            "screen_id": "strict",
            "filename_convention": "strict",
            "filename_format": "warn",
            "show_token": "strict",
        },
        "intake": {"mode": "routed"},
        "output_specs": {"mode": "uniform"},
        "delivery": {},
        "filename_convention": {
            "enabled": True,
            "tokens": ["screen", "slug", "version", "date"],
            "formats": {"version": {"prefix": "v"}, "date": "YYYYMMDD"},
        },
    }
    if strictness is not None:
        data["validation_strictness"] = strictness
    return data


def _specs() -> MediaSpecs:
    return MediaSpecs(
        width=1920,
        height=1080,
        framerate=30.0,
        codec_name="prores",
        codec_tag="apch",
        color_space="bt709",
        color_range="tv",
        audio_sample_rate=48000,
        audio_channels=2,
        duration_seconds=10.0,
        probe_succeeded=True,
        probe_error=None,
        media_kind="video",
    )


def _match(name: str) -> FullMatch:
    return FullMatch(
        ParsedFilename(
            screen_prefix="SCR01",
            slug="Opening",
            version=1,
            date=date(2026, 6, 18),
            extension=Path(name).suffix,
            is_loop=False,
            original_name=name,
        )
    )


def _write_show(root: Path, data: dict | None = None) -> Path:
    show = root / "Show_CLI_20260618"
    show.mkdir()
    (show / "show_config.json").write_text(
        json.dumps(_config() if data is None else data),
        encoding="utf-8",
    )
    return show


def _plant(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


class _Capture:
    def __init__(self) -> None:
        self.out = io.StringIO()
        self.err = io.StringIO()

    def run(self, argv: list[str]) -> int:
        with patch("sys.stdout", self.out), patch("sys.stderr", self.err):
            return cli_intake.main(argv)


def _patches():
    return (
        patch("modules.cli_batch.check_ffprobe_available", return_value=True),
        patch("modules.intake.probe_file", return_value=_specs()),
        patch("modules.intake.parse_filename", side_effect=lambda name, config: _match(name)),
    )


def _quiet_data_root(tmp: Path):
    previous = os.environ.get("LOCALAPPDATA")
    os.environ["LOCALAPPDATA"] = str(tmp / "appdata")

    def restore() -> None:
        if previous is None:
            os.environ.pop("LOCALAPPDATA", None)
        else:
            os.environ["LOCALAPPDATA"] = previous

    return restore


def test_no_args_stays_interactive() -> None:
    with patch("cli_intake._run") as run:
        code = cli_intake.main([])
    assert code == 0
    run.assert_called_once()
    with patch.object(sys, "argv", ["cli_intake.py"]), patch("cli_intake._run") as run:
        code = cli_intake.main()
    assert code == 0
    run.assert_called_once()
    print("PASS  no arguments still opens the interactive tool")


def test_help_and_version() -> None:
    help_cap = _Capture()
    assert help_cap.run(["--help"]) == 0
    text = help_cap.out.getvalue()
    assert "intake" in text
    assert "validate-config" in text
    assert "--dry-run" in text
    assert "--yes" in text
    assert "exit codes" in text
    assert "6" in text
    version_cap = _Capture()
    assert version_cap.run(["--version"]) == 0
    assert "2.2.2" in version_cap.out.getvalue()
    print("PASS  --help and --version print")


def test_dry_run_copies_nothing_and_skips_recent_shows() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        restore = _quiet_data_root(root)
        try:
            show = _write_show(root)
            source = root / "delivery"
            name = "SCR01_Opening_v01_20260618.mov"
            _plant(source / name, b"payload")
            cap = _Capture()
            with _patches()[0], _patches()[1], _patches()[2]:
                code = cap.run(["intake", "--show", str(show), "--source", str(source), "--dry-run"])
            assert code == 0, cap.err.getvalue() + cap.out.getvalue()
            assert "Nothing was copied" in cap.out.getvalue() or "Dry run" in cap.out.getvalue()
            assert name in cap.out.getvalue()
            assert not (show / "Media" / "SCR01" / name).exists()
            recent = root / "appdata" / "ShowMediaIntakeTool" / ".recent_shows.json"
            assert not recent.exists()
        finally:
            restore()
    print("PASS  dry-run shows the plan and does not copy or remember the show")


def test_yes_copies() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        restore = _quiet_data_root(root)
        try:
            show = _write_show(root)
            source = root / "delivery"
            name = "SCR01_Opening_v01_20260618.mov"
            _plant(source / name, b"payload-bytes")
            cap = _Capture()
            with _patches()[0], _patches()[1], _patches()[2]:
                code = cap.run(
                    ["intake", "--show", str(show), "--source", str(source), "--yes"]
                )
            assert code == 0, cap.out.getvalue()
            assert (show / "Media" / "SCR01" / name).read_bytes() == b"payload-bytes"
            assert not (root / "appdata" / "ShowMediaIntakeTool" / ".recent_shows.json").exists()
        finally:
            restore()
    print("PASS  --yes copies through the same intake plan")


def test_missing_yes_exits_5() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        restore = _quiet_data_root(root)
        try:
            show = _write_show(root)
            source = root / "delivery"
            name = "SCR01_Opening_v01_20260618.mov"
            _plant(source / name, b"payload")
            cap = _Capture()
            with _patches()[0], _patches()[1], _patches()[2]:
                code = cap.run(["intake", "--show", str(show), "--source", str(source)])
            assert code == 5, cap.out.getvalue()
            assert "--yes" in cap.out.getvalue()
            assert not (show / "Media" / "SCR01" / name).exists()
        finally:
            restore()
    print("PASS  intake without --yes exits 5 and copies nothing")


def test_bad_config_exits_2() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        restore = _quiet_data_root(root)
        try:
            show = root / "BrokenShow"
            show.mkdir()
            (show / "show_config.json").write_text("{", encoding="utf-8")
            source = root / "delivery"
            source.mkdir()
            cap = _Capture()
            code = cap.run(
                ["intake", "--show", str(show), "--source", str(source), "--dry-run"]
            )
            text = cap.out.getvalue() + cap.err.getvalue()
            assert code == 2, text
            assert "Traceback" not in text
        finally:
            restore()
    print("PASS  a broken config exits 2 without a traceback")


def test_busy_lock_exits_3() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        restore = _quiet_data_root(root)
        try:
            show = _write_show(root)
            source = root / "delivery"
            name = "SCR01_Opening_v01_20260618.mov"
            _plant(source / name, b"payload")
            held = threading.Event()
            release = threading.Event()

            def holder() -> None:
                with show_intake_lock(show, "CLI"):
                    held.set()
                    release.wait(5)

            thread = threading.Thread(target=holder)
            thread.start()
            assert held.wait(2)
            cap = _Capture()
            try:
                with _patches()[0], _patches()[1], _patches()[2]:
                    code = cap.run(
                        ["intake", "--show", str(show), "--source", str(source), "--yes"]
                    )
            finally:
                release.set()
                thread.join(2)
            text = cap.out.getvalue()
            assert code == 3, text
            assert "CLI" in text
            assert "already running" in text
            assert not (show / "Media" / "SCR01" / name).exists()
        finally:
            restore()
    print("PASS  a held lock exits 3 and names who started the copy")


def test_json_summary_and_load_notes() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        restore = _quiet_data_root(root)
        try:
            show = _write_show(root, _config(strictness={}))
            source = root / "delivery"
            name = "SCR01_Opening_v01_20260618.mov"
            _plant(source / name, b"payload")
            cap = _Capture()
            with _patches()[0], _patches()[1], _patches()[2]:
                code = cap.run(
                    [
                        "intake",
                        "--show",
                        str(show),
                        "--source",
                        str(source),
                        "--dry-run",
                        "--json",
                    ]
                )
            assert code == 0, cap.err.getvalue()
            payload = json.loads(cap.out.getvalue())
            assert payload["ok"] is True
            assert payload["exit_code"] == 0
            assert payload["command"] == "intake"
            assert payload["dry_run"] is True
            assert payload["log_path"] is None
            assert payload["review_count"] == 0
            assert payload["config_notes"]
            assert any("was missing" in note for note in payload["config_notes"])
            assert len(payload["items"]) == 1
            item = payload["items"][0]
            assert item["name"] == name
            assert item["action"] == "COPY"
            assert item["destination"]
            assert item["outcome"] is None
            assert "results" in payload
            err = cap.err.getvalue()
            assert "default settings" in err or "was missing" in err
            assert "COPY" not in cap.out.getvalue().split("{", 1)[0]
        finally:
            restore()
    print("PASS  --json is one object on stdout and load notes go to stderr")


def test_source_inside_media_is_usage_error() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        restore = _quiet_data_root(root)
        try:
            show = _write_show(root)
            source = show / "Media" / "drop"
            source.mkdir(parents=True)
            cap = _Capture()
            code = cap.run(
                ["intake", "--show", str(show), "--source", str(source), "--dry-run"]
            )
            text = cap.out.getvalue() + cap.err.getvalue()
            assert code == 1, text
            assert "Media" in text
            assert "Traceback" not in text
        finally:
            restore()
    print("PASS  a delivery folder inside Media is rejected")


def test_validate_config() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        restore = _quiet_data_root(root)
        try:
            show = _write_show(root, _config(strictness={}))
            cap = _Capture()
            code = cap.run(["validate-config", "--show", str(show), "--json"])
            assert code == 0, cap.err.getvalue()
            payload = json.loads(cap.out.getvalue())
            assert payload["command"] == "validate-config"
            assert payload["ok"] is True
            assert payload["config_notes"]
            broken = root / "Broken"
            broken.mkdir()
            (broken / "show_config.json").write_text("{", encoding="utf-8")
            bad = _Capture()
            assert bad.run(["validate-config", "--show", str(broken)]) == 2
            assert "Traceback" not in bad.out.getvalue() + bad.err.getvalue()
        finally:
            restore()
    print("PASS  validate-config checks the file and does not prompt")


def test_glyphs_do_not_crash_on_cp1252() -> None:
    from modules.console_ui import print_success, print_warning

    class Narrow:
        encoding = "cp1252"

        def __init__(self) -> None:
            self.chunks: list[str] = []

        def write(self, text: str) -> int:
            text.encode("cp1252")
            self.chunks.append(text)
            return len(text)

        def flush(self) -> None:
            return None

    stream = Narrow()
    with patch("sys.stdout", stream):
        print_warning("loaded with a default")
        print_success("copied")
    written = "".join(stream.chunks)
    assert "loaded with a default" in written
    assert "copied" in written
    print("PASS  warning and success marks survive a cp1252 console")


def main() -> int:
    tests = [
        test_no_args_stays_interactive,
        test_help_and_version,
        test_dry_run_copies_nothing_and_skips_recent_shows,
        test_yes_copies,
        test_missing_yes_exits_5,
        test_bad_config_exits_2,
        test_busy_lock_exits_3,
        test_json_summary_and_load_notes,
        test_source_inside_media_is_usage_error,
        test_validate_config,
        test_glyphs_do_not_crash_on_cp1252,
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
    print("\nAll non-interactive CLI tests passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
