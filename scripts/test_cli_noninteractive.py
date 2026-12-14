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
import modules.file_stability as file_stability

# Keep the suite fast. The growing-file test sets its own window.
file_stability.STABILITY_WINDOW_SEC = 0.0


def _app_version() -> str:
    data = json.loads((ROOT / "version.json").read_text(encoding="utf-8"))
    version = data.get("app_version") if isinstance(data, dict) else None
    assert version, data
    return str(version)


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
    assert _app_version() in version_cap.out.getvalue()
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


def _intake_logs(show: Path) -> list[Path]:
    logs = show / "Media" / "_LOGS"
    if not logs.is_dir():
        return []
    return sorted(path for path in logs.glob("intake_*.txt") if path.is_file())


def _row_containing(text: str, needle: str) -> str:
    for line in text.splitlines():
        if needle in line and not line.startswith("    "):
            return line
    return ""


def test_plan_table_is_one_row_per_file() -> None:
    """A multi-file dry run is a compact table, not one field per line."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        restore = _quiet_data_root(root)
        try:
            data = _config()
            data["expected_media"] = {"accept_stills": True}
            show = _write_show(root, data)
            source = root / "delivery"
            names = [
                f"SCR01_Clip{index:02d}_v01_20260618.mov" for index in range(1, 8)
            ]
            long_name = "SCR01_" + ("OpeningNightCelebration" * 4) + "_v01_20260618.mov"
            names.append(long_name)
            for name in names:
                _plant(source / name, b"payload")
            for frame in range(1, 5):
                _plant(source / f"SCR01_Fire_{frame:04d}.tga", b"frame")
            review_name = "Screens_Opening_v01_20260618.mov"
            _plant(source / review_name, b"review")

            def parse(name: str, config: object) -> object:
                base = Path(name).name
                if base.startswith("Screens"):
                    from modules.filename_parser import parse_filename

                    return parse_filename(base, config)  # type: ignore[arg-type]
                return _match(base)

            cap = _Capture()
            with (
                patch(
                    "modules.cli_batch.shutil.get_terminal_size",
                    return_value=os.terminal_size((120, 24)),
                ),
                _patches()[0],
                _patches()[1],
                patch("modules.intake.parse_filename", side_effect=parse),
            ):
                code = cap.run(
                    ["intake", "--show", str(show), "--source", str(source), "--dry-run"]
                )
            text = cap.out.getvalue()
            assert code == 0, text + cap.err.getvalue()
            header = next(line for line in text.splitlines() if "Destination" in line)
            assert "File" in header and "Action" in header and "Note" in header
            assert "----" in text
            for name in names[:7]:
                row = _row_containing(text, name)
                assert row, name
                assert "Copy" in row
                assert "SCR01\\" in row
                assert str(show) not in row
            long_row = _row_containing(text, "OpeningNight")
            assert long_row
            assert "…" in long_row
            assert long_name not in text
            assert long_name[:12] in long_row
            assert long_name[-8:] not in long_row
            sequence_row = _row_containing(text, "SCR01_Fire_0001.tga")
            assert "frames" in sequence_row
            assert "SCR01_Fire_0002.tga" not in text
            review_row = _row_containing(text, "Screens_Opening")
            assert "_REVIEW\\" in review_row
            assert "—" not in review_row
            assert "(+" in review_row and "more)" in review_row
            assert "Use --verbose to see every reason." in text
            assert not any(line.startswith("    ") for line in text.splitlines())
            for line in text.splitlines():
                if "File" in line or "----" in line or ".mov" in line or ".tga" in line:
                    assert len(line) <= 120, line
            table_blob = "\n".join(
                line for line in text.splitlines()
                if "Destination" in line or "SCR01\\" in line or "_REVIEW\\" in line
            )
            table_blob.encode("cp1252")
        finally:
            restore()
    print("PASS  plan output is a compact table that fits a cp1252 console")


def test_plan_table_details_and_verbose() -> None:
    from modules.cli_batch import format_plan_table
    from modules.intake import Action, FilePlan

    show = Path("/shows/Demo_20260618")
    long_reason = (
        "Resolution is 3840x2160 and SCR01 expects 1920x1080, so this file cannot be routed."
    )
    extra = "Unrecognised SCR prefix format: 'Screens'. Expected SCR##, SCRwide-##-##, or SCRall."
    review = FilePlan(
        source_path=Path("Screens_Opening_v01_20260618.mov"),
        parsed=_match("Screens_Opening_v01_20260618.mov"),
        specs=None,
        target_screen=None,
        destination_path=show / "Media" / "_REVIEW" / "Screens_Opening_v01_20260618.mov",
        action=Action.ROUTE_TO_REVIEW,
        failures=[long_reason, extra],
    )
    warned = FilePlan(
        source_path=Path("SCR01_Opening_v01_20260618.mov"),
        parsed=_match("SCR01_Opening_v01_20260618.mov"),
        specs=None,
        target_screen="SCR01",
        destination_path=show / "Media" / "SCR01" / "SCR01_Opening_v01_20260618.mov",
        action=Action.COPY_WITH_WARNING,
        warnings=["Color space is bt2020.", "Audio is 5.1."],
    )
    frames = [Path(f"SCR01_Fire_{index:04d}.tga") for index in range(1, 5)]
    sequence = FilePlan(
        source_path=frames[0],
        parsed=_match("SCR01_Fire.tga"),
        specs=None,
        target_screen="SCR01",
        destination_path=show / "Media" / "SCR01" / frames[0].name,
        action=Action.COPY,
        sequence_paths=frames,
        infos=["Image sequence: 4 frames"],
    )
    quiet = format_plan_table([review, warned, sequence], show, verbose=False, width=120)
    quiet.encode("cp1252")
    for line in quiet.splitlines():
        assert len(line) <= 120, line
        assert not line.startswith("    ")
    review_row = _row_containing(quiet, "Screens_Opening")
    assert "_REVIEW\\" in review_row
    assert long_reason not in review_row
    assert "(+1 more)" in review_row
    assert "SCRall" not in quiet
    assert "Use --verbose to see every reason." in quiet
    warn_row = _row_containing(quiet, "SCR01_Opening")
    assert "Color space is bt2020." in warn_row
    assert "(+1 more)" in warn_row
    assert "Audio is 5.1." not in quiet
    sequence_row = _row_containing(quiet, "SCR01_Fire_0001.tga")
    assert "(4 frames)" in sequence_row
    assert "0002" not in quiet
    loud = format_plan_table([warned], show, verbose=True, width=120)
    assert any(line.startswith("    ") and "Audio is 5.1." in line for line in loud.splitlines())
    assert "(+1 more)" not in loud
    assert "Use --verbose" not in loud
    print("PASS  extra reasons stay on the row until --verbose")


def test_plan_table_fits_in_80_columns() -> None:
    from modules.cli_batch import format_plan_table
    from modules.intake import Action, FilePlan

    show = Path("/shows/Demo_20260618")
    frames = [
        Path(f"SCR03_ImageSequence_v01_OpeningNightCut_{index:04d}.tga")
        for index in range(1, 11)
    ]
    sequence = FilePlan(
        source_path=frames[0],
        parsed=_match(frames[0].name),
        specs=None,
        target_screen="SCR03",
        destination_path=show / "Media" / "SCR03" / frames[0].name,
        action=Action.COPY,
        sequence_paths=frames,
        infos=["Image sequence: 10 frames"],
    )
    long_reason = (
        "Date '2026-06-18' is not in YYYYMMDD form, and the screen id is not in this show."
    )
    review = FilePlan(
        source_path=Path("SCR02_WrongDateFormat_v01_20260618.mov"),
        parsed=_match("SCR02_WrongDateFormat_v01_20260618.mov"),
        specs=None,
        target_screen=None,
        destination_path=show / "Media" / "_REVIEW" / "SCR02_WrongDateFormat_v01_20260618.mov",
        action=Action.ROUTE_TO_REVIEW,
        failures=[
            long_reason,
            "Screen 'SCR02' is not in config.",
            "Slug has characters this show does not allow.",
        ],
    )
    table = format_plan_table([sequence, review], show, verbose=False, width=80)
    table.encode("cp1252")
    for line in table.splitlines():
        assert len(line) <= 80, (len(line), line)
    sequence_row = _row_containing(table, "SCR03_Imag")
    assert "(10 frames)" in sequence_row
    assert frames[0].name not in sequence_row
    assert "…" in sequence_row
    assert sequence_row.index("…") < sequence_row.index("(10 frames)")
    review_row = _row_containing(table, "SCR02_Wrong")
    assert "(+2 more)" in review_row
    assert long_reason not in review_row
    assert "…" in review_row
    assert "Use --verbose to see every reason." in table
    assert not any(line.startswith("    ") for line in table.splitlines())
    print("PASS  an 80-column plan table does not wrap")


def test_plan_table_prints_on_a_narrow_console() -> None:
    from modules.cli_batch import print_plan_table
    from modules.intake import Action, FilePlan

    class Narrow:
        encoding = "cp437"

        def __init__(self) -> None:
            self.chunks: list[str] = []

        def write(self, text: str) -> int:
            text.encode("cp437")
            self.chunks.append(text)
            return len(text)

        def flush(self) -> None:
            return None

    show = Path("/shows/Demo_20260618")
    plan = FilePlan(
        source_path=Path("SCR01_Opening_v01_20260618.mov"),
        parsed=_match("SCR01_Opening_v01_20260618.mov"),
        specs=None,
        target_screen="SCR01",
        destination_path=show / "Media" / "SCR01" / "SCR01_Opening_v01_20260618.mov",
        action=Action.ROUTE_TO_REVIEW,
        failures=["Slug uses an em dash — which cp437 cannot store."],
    )
    stream = Narrow()
    with (
        patch("sys.stdout", stream),
        patch(
            "modules.cli_batch.shutil.get_terminal_size",
            return_value=os.terminal_size((80, 24)),
        ),
    ):
        print_plan_table([plan], show, verbose=True)
    written = "".join(stream.chunks)
    written.encode("cp437")
    # An 80-column row truncates this name. The prefix is what still shows.
    assert "SCR01_Opening" in written
    assert "Send to _REVIEW" in written
    assert "cp437" in written
    assert "—" not in written
    print("PASS  the plan table prints on a cp437 console")


def test_json_stderr_is_summary_only() -> None:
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
                code = cap.run(
                    ["intake", "--show", str(show), "--source", str(source), "--dry-run", "--json"]
                )
            assert code == 0, cap.err.getvalue()
            payload = json.loads(cap.out.getvalue())
            assert payload["items"][0]["name"] == name
            err = cap.err.getvalue()
            assert "Dry run" in err or "Nothing was copied" in err
            assert name not in err
            assert "Scanning" not in err
            assert "File" not in err
        finally:
            restore()
    print("PASS  --json keeps the plan off stderr")


def test_json_verbose_prints_the_plan() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        restore = _quiet_data_root(root)
        try:
            show = _write_show(root)
            source = root / "delivery"
            name = "SCR01_Opening_v01_20260618.mov"
            _plant(source / name, b"payload")
            help_cap = _Capture()
            assert help_cap.run(["intake", "--help"]) == 0
            assert "--verbose" in help_cap.out.getvalue()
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
                        "--verbose",
                    ]
                )
            assert code == 0, cap.err.getvalue()
            json.loads(cap.out.getvalue())
            assert name in cap.err.getvalue()
            assert "Destination" in cap.err.getvalue()
        finally:
            restore()
    print("PASS  --verbose puts the plan on stderr when --json is set")


def test_dry_run_and_missing_yes_write_no_intake_log() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        restore = _quiet_data_root(root)
        try:
            show = _write_show(root)
            source = root / "delivery"
            name = "SCR01_Opening_v01_20260618.mov"
            _plant(source / name, b"payload")
            dry = _Capture()
            with _patches()[0], _patches()[1], _patches()[2]:
                dry_code = dry.run(
                    ["intake", "--show", str(show), "--source", str(source), "--dry-run"]
                )
            assert dry_code == 0, dry.out.getvalue()
            assert _intake_logs(show) == []
            assert not (show / "Media" / "_LOGS" / "DeliveryLog.txt").exists()

            held = _Capture()
            with _patches()[0], _patches()[1], _patches()[2]:
                held_code = held.run(
                    ["intake", "--show", str(show), "--source", str(source), "--json"]
                )
            assert held_code == 5, held.out.getvalue() + held.err.getvalue()
            payload = json.loads(held.out.getvalue())
            assert payload["log_path"] is None
            assert payload["exit_code"] == 5
            assert _intake_logs(show) == []
            assert not (show / "Media" / "_LOGS" / "DeliveryLog.txt").exists()
            assert "Plan written" not in held.out.getvalue() + held.err.getvalue()
        finally:
            restore()
    print("PASS  dry-run and exit 5 do not write an intake log")


def test_real_copy_still_writes_intake_log() -> None:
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
                code = cap.run(["intake", "--show", str(show), "--source", str(source), "--yes"])
            assert code == 0, cap.out.getvalue()
            logs = _intake_logs(show)
            assert len(logs) == 1
            assert (show / "Media" / "_LOGS" / "DeliveryLog.txt").is_file()
            human = cap.out.getvalue()
            assert "Log:" in human
            assert "Copy finished" in human
        finally:
            restore()
    print("PASS  a real copy still writes the intake log")


def test_json_copy_stderr_is_one_summary_line() -> None:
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
                    ["intake", "--show", str(show), "--source", str(source), "--yes", "--json"]
                )
            assert code == 0, cap.err.getvalue()
            payload = json.loads(cap.out.getvalue())
            assert payload["log_path"]
            assert Path(payload["log_path"]).is_file()
            content = [line for line in cap.err.getvalue().splitlines() if line.strip()]
            assert content == [line for line in content if "copied" in line]
            assert len(content) == 1, content
            assert "Log:" not in cap.err.getvalue()
            assert "Copy finished" not in cap.err.getvalue()
        finally:
            restore()
    print("PASS  --json copy stderr is the summary line")


def test_skip_rerun_log_path_is_the_file_this_run_wrote() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        restore = _quiet_data_root(root)
        try:
            show = _write_show(root)
            source = root / "delivery"
            name = "SCR01_Opening_v01_20260618.mov"
            _plant(source / name, b"payload-bytes")
            first = _Capture()
            with _patches()[0], _patches()[1], _patches()[2]:
                first_code = first.run(
                    ["intake", "--show", str(show), "--source", str(source), "--yes", "--json"]
                )
            assert first_code == 0, first.err.getvalue()
            first_payload = json.loads(first.out.getvalue())
            first_path = Path(first_payload["log_path"])
            assert first_path.is_file()
            first_text = first_path.read_text(encoding="utf-8")
            assert "OK" in first_text

            second = _Capture()
            with _patches()[0], _patches()[1], _patches()[2]:
                second_code = second.run(
                    ["intake", "--show", str(show), "--source", str(source), "--yes", "--json"]
                )
            assert second_code == 0, second.err.getvalue()
            second_payload = json.loads(second.out.getvalue())
            assert second_payload["results"]["copied"] == 0
            assert second_payload["results"]["skipped"] == 1
            second_path = Path(second_payload["log_path"])
            assert second_path.is_file()
            assert second_path != first_path
            second_text = second_path.read_text(encoding="utf-8")
            assert "SKIP" in second_text
            assert first_path.read_text(encoding="utf-8") == first_text
            logs = _intake_logs(show)
            assert second_path in logs
            assert logs[-1] == second_path or second_path == max(logs, key=lambda path: path.name)
        finally:
            restore()
    print("PASS  a second run's log_path is the log that run wrote")


def test_eof_at_menu_exits_cleanly_with_real_version() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        restore = _quiet_data_root(root)
        try:
            cap = _Capture()
            try:
                with (
                    patch("cli_intake.check_ffprobe_available", return_value=True),
                    patch("builtins.input", side_effect=EOFError),
                ):
                    code = cap.run([])
            except SystemExit as exc:
                code = exc.code if isinstance(exc.code, int) else 1
            text = cap.out.getvalue() + cap.err.getvalue()
            assert code == 0, text
            assert "An unexpected error occurred" not in text
            assert "EOFError" not in text
            assert "Traceback" not in text
            assert "Input ended" in text
            assert f"v{_app_version()}" in text
            assert "v2.0" not in text
        finally:
            restore()
    print("PASS  EOF at the menu exits cleanly and the banner shows version.json")


def test_prefix_validation_message_is_a_sentence() -> None:
    from modules.config import _build_show_config
    from modules.filename_parser import PartialMatch, parse_filename

    legacy = parse_filename("Screens_Opening_v01_20260618.mov")
    assert isinstance(legacy, PartialMatch)
    assert legacy.problems[0] == "'Screens' is not a valid prefix."
    assert all(not problem.strip().endswith("—") for problem in legacy.problems)
    aud = parse_filename("aud_Clip_v01_20260618.mov")
    assert isinstance(aud, PartialMatch)
    assert aud.problems[0] == "'aud' is not a valid prefix."

    configured = parse_filename(
        "Screens_Opening_v01_20260618.mov",
        _build_show_config(_config()),
    )
    assert isinstance(configured, PartialMatch)
    assert configured.problems[0] == "'Screens' is not a valid screen token."
    assert all(not problem.strip().endswith("—") for problem in configured.problems)
    print("PASS  prefix validation messages are complete sentences")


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


def test_held_file_in_table_and_json() -> None:
    """A growing file is a short table label, a summary count, and results.waiting."""
    from modules.cli_batch import format_plan_table
    from modules.file_stability import STILL_BEING_WRITTEN, StabilityResult
    from modules.intake import Action, FilePlan

    show = Path("/shows/Demo_20260618")
    name = "SCR01_OpeningNightTransfer_v01_20260618.mov"
    plan = FilePlan(
        source_path=Path(name),
        parsed=_match(name),
        specs=None,
        target_screen="SCR01",
        destination_path=show / "Media" / "_REVIEW" / name,
        action=Action.HOLD,
        infos=[
            STILL_BEING_WRITTEN,
            "Pixel format yuv422p10le, 10-bit, no alpha channel.",
        ],
    )
    table = format_plan_table([plan], show, verbose=False, width=80)
    table.encode("cp1252")
    for line in table.splitlines():
        assert len(line) <= 80, (len(line), line)
    row = _row_containing(table, "SCR01_Opening")
    assert "Still writing" in row, row
    assert "Still writing…" not in row
    assert "(left in drop)" in row, row
    assert "_REVIEW" not in row
    assert "Still being" in row
    assert "Pixel format" not in row
    assert "(+1 more)" in row

    def unstable(paths, window_sec=None, sleep=None):
        del window_sec, sleep
        return {
            str(path): StabilityResult(False, STILL_BEING_WRITTEN, "size 1 -> 2")
            for path in paths
        }

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        restore = _quiet_data_root(root)
        try:
            real_show = _write_show(root)
            source = root / "delivery"
            clip = "SCR01_Opening_v01_20260618.mov"
            _plant(source / clip, b"still-growing")
            dry = _Capture()
            with (
                _patches()[0],
                _patches()[1],
                _patches()[2],
                patch("modules.intake.assess_stability", side_effect=unstable),
            ):
                dry_code = dry.run(
                    ["intake", "--show", str(real_show), "--source", str(source), "--dry-run"]
                )
            assert dry_code == 0, dry.err.getvalue()
            assert "Still writing" in dry.out.getvalue()
            assert "(left in drop)" in dry.out.getvalue()
            assert "_REVIEW\\" not in dry.out.getvalue()
            assert _intake_logs(real_show) == []

            copied = _Capture()
            with (
                _patches()[0],
                _patches()[1],
                _patches()[2],
                patch("modules.intake.assess_stability", side_effect=unstable),
            ):
                code = copied.run(
                    ["intake", "--show", str(real_show), "--source", str(source), "--yes", "--json"]
                )
            assert code == 0, copied.err.getvalue()
            payload = json.loads(copied.out.getvalue())
            assert payload["exit_code"] == 0
            assert payload["results"]["waiting"] == 1
            assert payload["results"]["failed"] == 0
            assert payload["results"]["copied"] == 0
            assert payload["items"][0]["action"] == "HOLD"
            assert payload["items"][0]["outcome"] == "waiting"
            assert payload["items"][0]["destination"] is None
            assert "still being written" in payload["message"]
            log_path = Path(payload["log_path"])
            assert log_path.is_file()
            assert log_path in _intake_logs(real_show)
            stderr = [line for line in copied.err.getvalue().splitlines() if line.strip()]
            assert len(stderr) == 1, stderr
            assert "1 still being written" in stderr[0]
            assert "Copy finished" not in copied.err.getvalue()
            assert "Log:" not in copied.err.getvalue()
            assert not (real_show / "Media" / "SCR01" / clip).exists()
        finally:
            restore()
    print("PASS  a held file fits the table and is counted in --json")


def test_note_column_leads_with_the_rejection() -> None:
    """Pixel-format info stays behind a rejection so the first note is the one that matters."""
    from modules.cli_batch import format_plan_table
    from modules.intake import Action, FilePlan

    show = Path("/shows/Demo_20260618")
    rejection = "DXV (config id 'dxv') is not in the allowed list for this show."
    picture = "Pixel format rgba, 8-bit, alpha unknown."
    plan = FilePlan(
        source_path=Path("SCR01_Backdrop_v01_20261214.mov"),
        parsed=_match("SCR01_Backdrop_v01_20261214.mov"),
        specs=None,
        target_screen="SCR01",
        destination_path=show / "Media" / "_REVIEW" / "SCR01_Backdrop_v01_20261214.mov",
        action=Action.ROUTE_TO_REVIEW,
        failures=[rejection],
        infos=[picture],
    )
    table = format_plan_table([plan], show, verbose=False, width=80)
    for line in table.splitlines():
        assert len(line) <= 80, (len(line), line)
    row = _row_containing(table, "SCR01_Backdrop")
    assert "DXV" in row, row
    assert "Pixel format" not in row
    assert "(+1 more)" in row
    loud = format_plan_table([plan], show, verbose=True, width=80)
    flat = " ".join(line.strip() for line in loud.splitlines())
    assert picture in flat
    assert rejection in flat
    print("PASS  the note column leads with the rejection")


def test_verbose_notes_wrap_on_word_boundaries() -> None:
    from modules.cli_batch import format_plan_table
    from modules.intake import Action, FilePlan

    show = Path("/shows/Demo_20260618")
    reason = (
        "Variable frame rate: the header says 30 fps but it averages 16.09 fps. "
        "Playback may stutter on the media server."
    )
    name = "SCR01_Opening_v01_20260618.mov"
    plan = FilePlan(
        source_path=Path(name),
        parsed=_match(name),
        specs=None,
        target_screen="SCR01",
        destination_path=show / "Media" / "SCR01" / name,
        action=Action.COPY_WITH_WARNING,
        warnings=[reason],
    )
    table = format_plan_table([plan], show, verbose=True, width=80)
    lines = table.splitlines()
    for line in lines:
        assert len(line) <= 80, (len(line), line)
    assert "ack may" not in table
    note_at = lines[0].index("Note")
    continued = [line for line in lines if line.startswith(" " * note_at) and line[note_at:].strip()]
    assert continued, table
    for line in continued:
        assert line[:note_at].strip() == ""
        assert not line[note_at:].startswith("ack")
    flat = " ".join(line.strip() for line in lines)
    assert reason in flat
    print("PASS  verbose notes wrap on word boundaries")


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
        test_plan_table_is_one_row_per_file,
        test_plan_table_details_and_verbose,
        test_plan_table_fits_in_80_columns,
        test_held_file_in_table_and_json,
        test_note_column_leads_with_the_rejection,
        test_plan_table_prints_on_a_narrow_console,
        test_verbose_notes_wrap_on_word_boundaries,
        test_json_stderr_is_summary_only,
        test_json_verbose_prints_the_plan,
        test_dry_run_and_missing_yes_write_no_intake_log,
        test_real_copy_still_writes_intake_log,
        test_json_copy_stderr_is_one_summary_line,
        test_skip_rerun_log_path_is_the_file_this_run_wrote,
        test_eof_at_menu_exits_cleanly_with_real_version,
        test_prefix_validation_message_is_a_sentence,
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
