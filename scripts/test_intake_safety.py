"""Data-safety tests: no overwrite, identical check, duplicates, lock, copy errors."""

from __future__ import annotations

import errno
import json
import logging
import os
import sys
import tempfile
import threading
import time
from datetime import date
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi import HTTPException

from backend.routes.intake import IntakeExecuteBody, _run_execute, execute_intake
from backend.scan_store import ScanStore
from modules.copy_errors import describe_copy_error
from modules.ffprobe_wrapper import MediaSpecs
from modules.filename_parser import FullMatch, NoMatch, ParsedFilename, PartialMatch
from modules.intake import (
    Action,
    CopyOutcome,
    ExecutionResult,
    FilePlan,
    HASH_ALWAYS_WHEN_SIZE_EQUAL,
    Match,
    PlanRejected,
    atomic_copy,
    build_intake_plan,
    execute_plan,
    files_match,
    plan_file,
    plan_file_flat,
    write_intake_log,
)
from modules.intake_lock import IntakeBusyError, show_intake_lock
from modules.config import load_config
from modules.media_formats import group_image_sequence_paths
import modules.file_stability as file_stability

# The production check waits 2 seconds. These tests use files that are already still.
file_stability.STABILITY_WINDOW_SEC = 0.0


def _base_config(mode: str = "routed", *, screens: list | None = None, stills: bool = False) -> dict:
    data = {
        "schema_version": 2,
        "preset": "pixera",
        "show_name": "Safety Test",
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
        "screens": [
            {"id": "SCR01", "name": "Main", "resolution": "1920x1080"},
        ]
        if screens is None
        else screens,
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
        "intake": {"mode": mode},
        "output_specs": {"mode": "uniform"},
        "delivery": {},
        "filename_convention": {
            "enabled": True,
            "tokens": ["screen", "slug", "version", "date"],
            "formats": {"version": {"prefix": "v"}, "date": "YYYYMMDD"},
        },
    }
    if stills:
        data["expected_media"] = {
            "accept_stills": True,
            "image_extensions": [".png"],
            "allow_image_sequences": True,
        }
    return data


def _specs(*, ok: bool = True, kind: str = "video") -> MediaSpecs:
    return MediaSpecs(
        width=1920,
        height=1080,
        framerate=30.0,
        codec_name="prores" if ok else None,
        codec_tag="apch" if ok else None,
        color_space="bt709",
        color_range="tv",
        audio_sample_rate=48000,
        audio_channels=2,
        duration_seconds=10.0,
        probe_succeeded=ok,
        probe_error=None if ok else "unreadable",
        media_kind=kind,
    )


def _write_show(root: Path, mode: str = "routed", **kwargs) -> tuple[Path, object]:
    show = root / "Show_Safety_20260618"
    show.mkdir(parents=True)
    (show / "show_config.json").write_text(
        json.dumps(_base_config(mode, **kwargs), indent=2),
        encoding="utf-8",
    )
    return show, load_config(show)


def _full_match(name: str) -> FullMatch:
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


def _patch_good(kind: str = "video"):
    return patch("modules.intake.probe_file", return_value=_specs(kind=kind)), patch(
        "modules.intake.parse_filename",
        side_effect=lambda name, config: _full_match(name),
    )


def _plant(path: Path, data: bytes, *, mtime: float | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    if mtime is not None:
        os.utime(path, (mtime, mtime))


def _old_mtime() -> float:
    return time.time() - 10 * 24 * 60 * 60


def test_review_collision_rename_is_used() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        show, config = _write_show(Path(tmp))
        source_root = show / "delivery"
        source = source_root / "Bad.mov"
        _plant(source, b"new-bytes-here!!")
        existing = show / "Media" / "_REVIEW" / "Bad.mov"
        _plant(existing, b"old-bytes")
        with patch("modules.intake.probe_file", return_value=_specs(ok=False)):
            plans, _stale = build_intake_plan(source_root, config, show)
        plan = plans[0]
        assert plan.action is Action.ROUTE_TO_REVIEW
        assert plan.destination_path.name == "Bad_2.mov"
        assert any("saved as" in warning and "Nothing is overwritten" in warning for warning in plan.warnings)
        result = execute_plan(plans, show)
        assert existing.read_bytes() == b"old-bytes"
        assert plan.destination_path.read_bytes() == b"new-bytes-here!!"
        assert result.items[0].outcome == "routed_to_review"
        assert result.items[0].destination == plan.destination_path
    print("PASS  review collision rename is used")


def test_screen_conflict_leaves_existing_file_untouched() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        show, config = _write_show(Path(tmp))
        source_root = show / "delivery"
        name = "SCR01_Opening_v01_20260618.mov"
        source = source_root / name
        _plant(source, b"incoming-bytes")
        existing = show / "Media" / "SCR01" / name
        _plant(existing, b"already-there")
        probe, parser = _patch_good()
        with probe, parser:
            plans, _stale = build_intake_plan(source_root, config, show)
        plan = plans[0]
        assert plan.action is Action.ROUTE_TO_REVIEW
        assert any("untouched" in failure for failure in plan.failures)
        result = execute_plan(plans, show)
        assert existing.read_bytes() == b"already-there"
        assert plan.destination_path.read_bytes() == b"incoming-bytes"
        assert plan.destination_path.parent.name == "_REVIEW"
        assert result.items[0].outcome == "routed_to_review"
    print("PASS  screen conflict leaves the existing file untouched")


def _assert_review_not_overwritten(show: Path, source: Path, plan: FilePlan) -> None:
    existing = show / "Media" / "_REVIEW" / source.name
    before = existing.read_bytes()
    assert plan.destination_path != existing
    assert plan.destination_path.name.endswith("_2" + source.suffix) or "_2" in plan.destination_path.stem
    result = execute_plan([plan], show)
    assert existing.read_bytes() == before
    assert plan.destination_path.read_bytes() == source.read_bytes()
    assert result.copy_failures == []
    assert not list(existing.parent.glob("*.smit-part"))


def test_probe_failure_path_does_not_overwrite_review() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)

        show, config = _write_show(root / "partial")
        source = show / "delivery" / "SCR01_bad.mov"
        _plant(source, b"partial-new")
        _plant(show / "Media" / "_REVIEW" / source.name, b"old")
        parsed = PartialMatch("SCR01", source.name, ["Slug is missing"])
        with patch("modules.intake.parse_filename", return_value=parsed), patch(
            "modules.intake.probe_file", return_value=_specs(ok=False)
        ):
            plan = plan_file(source, config, show)
        _assert_review_not_overwritten(show, source, plan)

        show, config = _write_show(root / "full")
        source = show / "delivery" / "SCR01_Opening_v01_20260618.mov"
        _plant(source, b"full-new")
        _plant(show / "Media" / "_REVIEW" / source.name, b"old")
        with patch("modules.intake.probe_file", return_value=_specs(ok=False)):
            plan = plan_file(source, config, show)
        _assert_review_not_overwritten(show, source, plan)

        show, config = _write_show(root / "flat-empty", mode="flat", screens=[])
        source = show / "delivery" / "Clip.mov"
        _plant(source, b"flat-empty-new")
        _plant(show / "Media" / "_REVIEW" / source.name, b"old")
        with patch("modules.intake.probe_file", side_effect=AssertionError("should not probe")):
            plan = plan_file_flat(source, config, show)
        _assert_review_not_overwritten(show, source, plan)

        show, config = _write_show(root / "flat-probe", mode="flat")
        source = show / "delivery" / "SCR01_Opening_v01_20260618.mov"
        _plant(source, b"flat-probe-new")
        _plant(show / "Media" / "_REVIEW" / source.name, b"old")
        with patch("modules.intake.probe_file", return_value=_specs(ok=False)):
            plan = plan_file_flat(source, config, show)
        _assert_review_not_overwritten(show, source, plan)
    print("PASS  probe-failure paths do not overwrite _REVIEW")


def test_sequence_rename_keeps_frame_pattern() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        show, config = _write_show(Path(tmp), stills=True)
        source_root = show / "delivery"
        frames = []
        for index in (1, 2, 3):
            path = source_root / f"shot_{index:04d}.png"
            _plant(path, f"frame-{index}".encode())
            frames.append(path)
        existing = show / "Media" / "_REVIEW" / "shot_0001.png"
        _plant(existing, b"old-frame")
        with patch("modules.intake.probe_file", return_value=_specs(ok=False, kind="image")):
            plans, _stale = build_intake_plan(source_root, config, show)
        assert len(plans) == 1
        names = [item.destination.name for item in plans[0].copy_items]
        assert names == ["shot_2_0001.png", "shot_2_0002.png", "shot_2_0003.png"]
        execute_plan(plans, show)
        assert existing.read_bytes() == b"old-frame"
        review = existing.parent
        groups, singles = group_image_sequence_paths(list(review.iterdir()))
        assert len(groups) == 1
        assert sorted(path.name for path in groups[0]) == names
        assert any(path.name == "shot_0001.png" for path in singles)
    print("PASS  sequence rename keeps the frame pattern")


def test_two_plans_never_share_a_review_name() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        show, config = _write_show(Path(tmp))
        source_root = show / "delivery"
        first = source_root / "Final" / "Opening.mov"
        second = source_root / "Old" / "Opening.mov"
        _plant(first, b"final-bytes")
        _plant(second, b"old-folder-bytes")
        existing = show / "Media" / "_REVIEW" / "Opening.mov"
        _plant(existing, b"already")
        with patch("modules.intake.probe_file", return_value=_specs(ok=False)):
            plans, _stale = build_intake_plan(source_root, config, show)
        destinations = {plan.destination_path for plan in plans}
        assert len(destinations) == 2
        result = execute_plan(plans, show)
        assert existing.read_bytes() == b"already"
        written = {path.read_bytes() for path in destinations}
        assert written == {b"final-bytes", b"old-folder-bytes"}
        assert all(item.outcome == "routed_to_review" for item in result.items)
    print("PASS  two plans never share a review name")


def test_atomic_copy_refuses_to_overwrite() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        source = folder / "new.mov"
        dest = folder / "old.mov"
        _plant(source, b"new-contents")
        _plant(dest, b"keep-me")
        outcome = atomic_copy(source, dest)
        assert not outcome
        assert "nothing was overwritten" in outcome.reason
        assert dest.read_bytes() == b"keep-me"
        assert list(folder.glob("*.smit-part")) == []
    print("PASS  atomic copy refuses to overwrite")


def test_destination_appears_after_scan() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        show, config = _write_show(Path(tmp))
        source_root = show / "delivery"
        name = "SCR01_Opening_v01_20260618.mov"
        source = source_root / name
        _plant(source, b"incoming")
        probe, parser = _patch_good()
        with probe, parser:
            plans, _stale = build_intake_plan(source_root, config, show)
        dest = plans[0].destination_path
        _plant(dest, b"appeared-later")
        result = execute_plan(plans, show)
        assert dest.read_bytes() == b"appeared-later"
        assert result.copied == []
        assert result.copy_failures
        assert "appeared" in result.copy_failures[0][1]
        assert "Nothing was overwritten" in result.copy_failures[0][1]
    print("PASS  a destination that appears after the scan is not overwritten")


def test_same_size_different_bytes_not_skipped() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        show, config = _write_show(Path(tmp))
        source_root = show / "delivery"
        name = "SCR01_Opening_v01_20260618.mov"
        source = source_root / name
        _plant(source, b"aaaa")
        existing = show / "Media" / "SCR01" / name
        _plant(existing, b"bbbb", mtime=_old_mtime())
        probe, parser = _patch_good()
        with probe, parser:
            plans, _stale = build_intake_plan(source_root, config, show)
        plan = plans[0]
        assert plan.action is not Action.SKIP_IDENTICAL
        assert any("contents are different" in failure for failure in plan.failures)
        execute_plan(plans, show)
        assert existing.read_bytes() == b"bbbb"
        assert (show / "Media" / "_REVIEW" / name).read_bytes() == b"aaaa"
    print("PASS  same size and different bytes is not a skip")


def test_faithful_redelivery_is_quick_skip() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        show, config = _write_show(Path(tmp))
        source_root = show / "delivery"
        name = "SCR01_Opening_v01_20260618.mov"
        source = source_root / name
        _plant(source, b"same-bytes")
        dest = show / "Media" / "SCR01" / name
        dest.parent.mkdir(parents=True)
        assert atomic_copy(source, dest)
        probe, parser = _patch_good()
        with probe, parser, patch("modules.intake._hash_file", side_effect=AssertionError("hashed")):
            plans, _stale = build_intake_plan(source_root, config, show)
        plan = plans[0]
        assert plan.action is Action.SKIP_IDENTICAL
        assert any("same size and modified time" in info for info in plan.infos)
        result = execute_plan(plans, show)
        assert result.skipped
        assert dest.read_bytes() == b"same-bytes"
    print("PASS  a faithful re-delivery skips without hashing")


def test_same_bytes_different_mtime_is_hash_skip() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        show, config = _write_show(Path(tmp))
        source_root = show / "delivery"
        name = "SCR01_Opening_v01_20260618.mov"
        source = source_root / name
        _plant(source, b"same-bytes")
        dest = show / "Media" / "SCR01" / name
        dest.parent.mkdir(parents=True)
        assert atomic_copy(source, dest)
        os.utime(dest, (_old_mtime(), _old_mtime()))
        probe, parser = _patch_good()
        with probe, parser:
            plans, _stale = build_intake_plan(source_root, config, show)
        plan = plans[0]
        assert plan.action is Action.SKIP_IDENTICAL
        assert any("checked by content" in info for info in plan.infos)
    print("PASS  same bytes and a different time is a content skip")


def test_hash_always_flag_catches_same_size_same_mtime_edit() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        source = folder / "a.bin"
        dest = folder / "b.bin"
        _plant(source, b"aaaa")
        _plant(dest, b"bbbb")
        stamp = _old_mtime()
        os.utime(source, (stamp, stamp))
        os.utime(dest, (stamp, stamp))
        import modules.intake as intake

        assert files_match(source, dest) is Match.QUICK_IDENTICAL
        intake.HASH_ALWAYS_WHEN_SIZE_EQUAL = True
        try:
            assert files_match(source, dest) is Match.DIFFERENT
        finally:
            intake.HASH_ALWAYS_WHEN_SIZE_EQUAL = False
        assert HASH_ALWAYS_WHEN_SIZE_EQUAL is False
    print("PASS  the always-hash flag catches a same-size same-time edit")


def _sequence_delivery(show: Path) -> tuple[Path, list[Path]]:
    source_root = show / "delivery"
    frames = []
    for index in (1, 2, 3):
        path = source_root / f"SCR01_Shot_v01_20260618_{index:04d}.png"
        _plant(path, f"frame-{index}-bytes".encode())
        frames.append(path)
    return source_root, frames


def test_sequence_every_frame_compared() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        show, config = _write_show(Path(tmp), stills=True)
        source_root, frames = _sequence_delivery(show)
        screen = show / "Media" / "SCR01"
        import shutil

        screen.mkdir(parents=True)
        shutil.copy2(frames[0], screen / frames[0].name)
        _plant(screen / frames[1].name, b"frame-2-BYTES", mtime=_old_mtime())
        probe, parser = _patch_good(kind="image")
        with probe, parser:
            plans, _stale = build_intake_plan(source_root, config, show)
        assert len(plans) == 1
        assert plans[0].action is not Action.SKIP_IDENTICAL
        assert any("contents are different" in failure for failure in plans[0].failures)
        before = (screen / frames[0].name).read_bytes()
        execute_plan(plans, show)
        assert (screen / frames[0].name).read_bytes() == before
        assert (screen / frames[1].name).read_bytes() == b"frame-2-BYTES"
    print("PASS  every sequence frame is compared")


def test_sequence_partial_presence_copies_only_missing() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        show, config = _write_show(Path(tmp), stills=True)
        source_root, frames = _sequence_delivery(show)
        screen = show / "Media" / "SCR01"
        import shutil

        screen.mkdir(parents=True)
        shutil.copy2(frames[0], screen / frames[0].name)
        before = (screen / frames[0].name).read_bytes()
        probe, parser = _patch_good(kind="image")
        with probe, parser:
            plans, _stale = build_intake_plan(source_root, config, show)
        plan = plans[0]
        assert plan.action in (Action.COPY, Action.COPY_WITH_WARNING)
        assert any("1 of 3 frames" in info for info in plan.infos)
        skips = [item for item in plan.copy_items if item.skip]
        copies = [item for item in plan.copy_items if not item.skip]
        assert len(skips) == 1 and len(copies) == 2
        execute_plan(plans, show)
        assert (screen / frames[0].name).read_bytes() == before
        assert (screen / frames[1].name).read_bytes() == frames[1].read_bytes()
        assert (screen / frames[2].name).read_bytes() == frames[2].read_bytes()
    print("PASS  a partial sequence copies only the missing frames")


def _duplicate_delivery(show: Path, name: str, left: bytes, right: bytes) -> Path:
    source_root = show / "delivery"
    _plant(source_root / "Final" / name, left)
    _plant(source_root / "Old" / name, right)
    return source_root


def test_duplicate_names_in_subfolders_all_route_to_review() -> None:
    name = "SCR01_Opening_v01_20260618.mov"
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for mode in ("routed", "flat"):
            show, config = _write_show(root / mode, mode=mode)
            source_root = _duplicate_delivery(show, name, b"final-copy", b"old-copy")
            probe, parser = _patch_good()
            with probe, parser:
                plans, _stale = build_intake_plan(source_root, config, show)
            assert len(plans) == 2
            assert all(plan.action is Action.ROUTE_TO_REVIEW for plan in plans)
            assert all(
                any("Duplicate filename" in failure and "_REVIEW" in failure for failure in plan.failures)
                for plan in plans
            )
            result = execute_plan(plans, show)
            landing = show / "Media" / ("SCR01" if mode == "routed" else "_INCOMING")
            assert not (landing / name).exists()
            written = sorted(path.read_bytes() for path in (show / "Media" / "_REVIEW").glob("*.mov"))
            assert written == [b"final-copy", b"old-copy"]
            assert {item.outcome for item in result.items} == {"routed_to_review"}
    print("PASS  duplicate names in subfolders all go to _REVIEW")


def test_two_duplicate_groups_name_only_their_own_folders() -> None:
    """LowerThird in a\\ and b\\ must not mention OpeningVideo's v1\\ and v2\\."""
    lower = "SCR01_LowerThird_v01_20260618.mov"
    opening = "SCR01_OpeningVideo_v01_20260618.mov"
    with tempfile.TemporaryDirectory() as tmp:
        show, config = _write_show(Path(tmp))
        source_root = show / "delivery"
        _plant(source_root / "a" / lower, b"lower-a")
        _plant(source_root / "b" / lower, b"lower-b")
        _plant(source_root / "v1" / opening, b"open-1")
        _plant(source_root / "v2" / opening, b"open-2")
        probe, parser = _patch_good()
        with probe, parser:
            plans, _stale = build_intake_plan(source_root, config, show)
        assert len(plans) == 4
        assert all(plan.action is Action.ROUTE_TO_REVIEW for plan in plans)
        for plan in plans:
            text = " ".join(plan.failures)
            parent = plan.source_path.parent.name
            if plan.source_path.name == lower:
                other = "b\\" if parent == "a" else "a\\"
                assert other in text
                assert f"{parent}\\" not in text
                assert "v1\\" not in text and "v2\\" not in text
            elif plan.source_path.name == opening:
                other = "v2\\" if parent == "v1" else "v1\\"
                assert other in text
                assert f"{parent}\\" not in text
                assert "a\\" not in text and "b\\" not in text
            else:
                raise AssertionError(plan.source_path.name)
    print("PASS  each duplicate filename names only its own folders")


def test_sequences_in_different_folders_do_not_merge() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        files = []
        for folder in ("A", "B"):
            for index in (1, 2):
                path = root / folder / f"shot_{index:04d}.png"
                _plant(path, b"x")
                files.append(path)
        groups, singles = group_image_sequence_paths(files)
        assert singles == []
        assert len(groups) == 2
        parents = {group[0].parent.name for group in groups}
        assert parents == {"A", "B"}
    print("PASS  sequences in different folders do not merge")


def test_preflight_rejects_destination_outside_media() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        show, _config = _write_show(Path(tmp))
        source = show / "delivery" / "Clip.mov"
        _plant(source, b"secret")
        outside = Path(tmp) / "outside" / "Clip.mov"
        plan = FilePlan(
            source_path=source,
            parsed=NoMatch(source.name, []),
            specs=None,
            target_screen=None,
            destination_path=outside,
            action=Action.COPY,
        )
        try:
            execute_plan([plan], show)
            raise AssertionError("outside destination was copied")
        except PlanRejected as exc:
            assert "Media" in str(exc)
        assert not outside.exists()
        assert source.read_bytes() == b"secret"
    print("PASS  a destination outside Media is refused")


def test_source_changed_after_scan_is_not_copied() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        show, config = _write_show(Path(tmp))
        source_root = show / "delivery"
        name = "SCR01_Opening_v01_20260618.mov"
        source = source_root / name
        _plant(source, b"original")
        probe, parser = _patch_good()
        with probe, parser:
            plans, _stale = build_intake_plan(source_root, config, show)
        _plant(source, b"changed-after-scan", mtime=_old_mtime())
        result = execute_plan(plans, show)
        assert not plans[0].destination_path.exists()
        assert result.copied == []
        assert "changed after the scan" in result.copy_failures[0][1]
    print("PASS  a source that changed after the scan is not copied")


def test_sequence_failed_as_a_unit() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        show, config = _write_show(Path(tmp), stills=True)
        source_root, frames = _sequence_delivery(show)
        probe, parser = _patch_good(kind="image")
        with probe, parser:
            plans, _stale = build_intake_plan(source_root, config, show)
        _plant(frames[1], b"changed-frame", mtime=_old_mtime())
        result = execute_plan(plans, show)
        screen = show / "Media" / "SCR01"
        for frame in frames:
            assert not (screen / frame.name).exists()
        assert result.copied == []
        assert "changed after the scan" in result.copy_failures[0][1]
    print("PASS  a sequence is failed as a unit")


def test_scan_store_expiry_and_unknown_id() -> None:
    clock = {"now": 1_000.0}
    store = ScanStore(ttl_seconds=10, max_scans=2, clock=lambda: clock["now"])
    first = store.put("/show", "/source", [], [])
    clock["now"] += 11
    assert store.get(first) is None
    assert store.get("missing") is None
    clock["now"] = 0
    oldest = store.put("/show", "/source", [], [])
    clock["now"] = 1
    store.put("/show", "/source", [], [])
    clock["now"] = 2
    newest = store.put("/show", "/source", [], [])
    assert store.get(oldest) is None
    assert store.get(newest) is not None
    print("PASS  scan store drops expired and unknown ids")


def test_write_intake_log_survives_unrelated_destination() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        show, config = _write_show(Path(tmp))
        source = show / "delivery"
        source.mkdir()
        clip = source / "Clip.mov"
        _plant(clip, b"x")
        outside = Path(tmp) / "not-the-show" / "Clip.mov"
        plan = FilePlan(
            source_path=clip,
            parsed=NoMatch(clip.name, []),
            specs=None,
            target_screen=None,
            destination_path=outside,
            action=Action.COPY,
        )
        log_path = write_intake_log(
            show, [plan], [], ExecutionResult(), source, config, proceeded=False
        )
        text = log_path.read_text(encoding="utf-8")
        assert "Clip.mov" in text
        assert str(outside.parent) in text
    print("PASS  the intake log survives a destination outside the show")


def test_second_execute_while_locked_raises_busy() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        show, config = _write_show(Path(tmp))
        source_root = show / "delivery"
        name = "SCR01_Opening_v01_20260618.mov"
        source = source_root / name
        _plant(source, b"payload")
        probe, parser = _patch_good()
        with probe, parser:
            plans, _stale = build_intake_plan(source_root, config, show)
        held = threading.Event()
        release = threading.Event()

        def holder() -> None:
            with show_intake_lock(show, "CLI"):
                held.set()
                release.wait(5)

        thread = threading.Thread(target=holder)
        thread.start()
        assert held.wait(2)
        try:
            execute_plan(plans, show, who="GUI")
            raise AssertionError("second execute was allowed")
        except IntakeBusyError as exc:
            assert "CLI" in str(exc)
        finally:
            release.set()
            thread.join(2)
        assert not plans[0].destination_path.exists()
    print("PASS  a second execute while locked is rejected")


def test_busy_message_while_locked_does_not_read_the_lock_byte() -> None:
    """Hold the real lock and read the note. A planted file is not enough:
    only a held lock makes Windows reject a read that reaches the lock byte.
    """
    from modules.intake_lock import LOCK_REGION_OFFSET, _busy_message, _lock_path

    with tempfile.TemporaryDirectory() as tmp:
        show, _config = _write_show(Path(tmp))
        held = threading.Event()
        release = threading.Event()

        def holder() -> None:
            with show_intake_lock(show, "CLI"):
                held.set()
                release.wait(5)

        thread = threading.Thread(target=holder)
        thread.start()
        assert held.wait(2)
        reads: list[tuple[int, int]] = []
        real_open = Path.open

        def tracing_open(self, mode="r", buffering=-1, *args, **kwargs):
            handle = real_open(self, mode, buffering, *args, **kwargs)
            text_mode = str(mode)
            if not str(self).endswith(".intake.lock") or "b" not in text_mode or "+" in text_mode:
                return handle
            assert buffering == 0, buffering

            class _Probe:
                def read(self, size=-1):
                    pos = handle.tell()
                    requested = size if isinstance(size, int) else -1
                    reads.append((pos, requested))
                    assert requested > 0, requested
                    assert pos + requested <= LOCK_REGION_OFFSET, (pos, requested)
                    return handle.read(size)

                def close(self):
                    handle.close()

                def tell(self):
                    return handle.tell()

            return _Probe()

        try:
            with patch("pathlib.Path.open", tracing_open):
                message = _busy_message(_lock_path(show))
            assert "CLI" in message
            assert "started" in message
            assert reads, "the reader never opened the lock note"
        finally:
            release.set()
            thread.join(2)
    print("PASS  the busy message is read while the lock is held, and stops before the lock byte")


def test_busy_message_reads_note_beside_the_lock_byte() -> None:
    """The Windows lock must not cover the JSON note, or the second process
    cannot read who started the copy and falls back to the generic sentence.
    """
    from modules.intake_lock import LOCK_REGION_OFFSET, _busy_message

    assert LOCK_REGION_OFFSET >= 4096
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / ".intake.lock"
        payload = json.dumps(
            {"who": "GUI", "started_at": "2026-12-14T15:04:00", "pid": 99}
        ).encode("utf-8")

        def plant(prefix: bytes) -> None:
            note = prefix + payload + b"\n"
            assert len(note) < LOCK_REGION_OFFSET
            buf = bytearray(LOCK_REGION_OFFSET + 1)
            buf[: len(note)] = note
            buf[LOCK_REGION_OFFSET] = 1
            path.write_bytes(buf)

        # Clean layout, then the Windows append-mode layout: a leading NUL
        # in front of the JSON, with NUL padding out to the lock byte.
        for prefix in (b"", b"\x00"):
            plant(prefix)
            message = _busy_message(path)
            assert "GUI" in message, prefix
            assert "3:04 PM" in message, prefix
            assert "already running" in message
    print("PASS  the busy message can be read beside the lock byte")


def test_lock_released_after_exception() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        show, _config = _write_show(Path(tmp))
        try:
            with show_intake_lock(show, "GUI"):
                raise RuntimeError("copy crashed")
        except RuntimeError:
            pass
        with show_intake_lock(show, "CLI"):
            pass
    print("PASS  the show lock is released after an exception")


def test_tmp_cleanup_scope() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        show, config = _write_show(Path(tmp))
        source_root = show / "delivery"
        name = "SCR01_Opening_v01_20260618.mov"
        source = source_root / name
        _plant(source, b"payload")
        probe, parser = _patch_good()
        with probe, parser:
            plans, _stale = build_intake_plan(source_root, config, show)
        screen = plans[0].destination_path.parent
        review = show / "Media" / "_REVIEW"
        review.mkdir(parents=True, exist_ok=True)
        _plant(screen / "clip.mov.abcd1234.smit-part", b"part")
        _plant(screen / "old.mov.tmp", b"legacy")
        _plant(screen / "keep.tmp", b"keep")
        _plant(screen / "notes.tmp", b"notes")
        _plant(review / "other.mov.deadbeef.smit-part", b"elsewhere")
        execute_plan(plans, show)
        assert not (screen / "clip.mov.abcd1234.smit-part").exists()
        assert not (screen / "old.mov.tmp").exists()
        assert (screen / "keep.tmp").read_bytes() == b"keep"
        assert (screen / "notes.tmp").read_bytes() == b"notes"
        assert (review / "other.mov.deadbeef.smit-part").read_bytes() == b"elsewhere"
    print("PASS  temp cleanup stays inside the destination folders")


def test_concurrent_copies_to_same_destination() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        show, config = _write_show(Path(tmp))
        left = show / "a" / "SCR01_Opening_v01_20260618.mov"
        right = show / "b" / "SCR01_Opening_v01_20260618.mov"
        _plant(left, b"aaaa-source")
        _plant(right, b"bbbb-source")
        probe, parser = _patch_good()
        with probe, parser:
            plan_left = plan_file(left, config, show)
            plan_right = plan_file(right, config, show)
        dest = plan_left.destination_path
        assert dest == plan_right.destination_path
        import modules.intake as intake

        real = intake.atomic_copy

        def slow(source: Path, destination: Path, **kwargs) -> CopyOutcome:
            time.sleep(0.4)
            return real(source, destination, **kwargs)

        barrier = threading.Barrier(2)
        outcomes: list[object] = []

        def run(plan: FilePlan) -> None:
            try:
                barrier.wait(3)
                outcomes.append(execute_plan([plan], show))
            except IntakeBusyError:
                outcomes.append("busy")
            except Exception as exc:  # noqa: BLE001
                outcomes.append(exc)

        with patch("modules.intake.atomic_copy", slow):
            threads = [
                threading.Thread(target=run, args=(plan_left,)),
                threading.Thread(target=run, args=(plan_right,)),
            ]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(5)
        assert outcomes.count("busy") == 1, outcomes
        assert dest.read_bytes() in {b"aaaa-source", b"bbbb-source"}
        assert list(dest.parent.glob("*.smit-part")) == []
    print("PASS  concurrent copies cannot both write the same destination")


def test_route_rejects_second_execute_immediately() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        show, _config = _write_show(Path(tmp))
        source = show / "delivery"
        source.mkdir()
        from backend.scan_store import scan_store

        scan_id = scan_store.put(str(show), str(source), [], [])
        started = threading.Event()
        release = threading.Event()
        calls = {"n": 0}

        def slow(*_args, **_kwargs) -> ExecutionResult:
            calls["n"] += 1
            started.set()
            assert release.wait(5)
            return ExecutionResult()

        errors: list[BaseException] = []

        def second() -> None:
            started_at = time.monotonic()
            try:
                _run_execute(show, source, scan_id)
            except IntakeBusyError as exc:
                errors.append(exc)
                errors.append(time.monotonic() - started_at)  # type: ignore[arg-type]

        with patch("backend.routes.intake.execute_plan", slow):
            first = threading.Thread(target=_run_execute, args=(show, source, scan_id))
            first.start()
            assert started.wait(2)
            other = threading.Thread(target=second)
            other.start()
            other.join(2)
            release.set()
            first.join(3)
        assert calls["n"] == 1
        assert isinstance(errors[0], IntakeBusyError)
        assert errors[1] < 1.0
    print("PASS  the route rejects a second execute immediately")


def test_unknown_scan_id_is_a_readable_conflict() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        show, _config = _write_show(Path(tmp))
        source = show / "delivery"
        source.mkdir()
        try:
            execute_intake(
                IntakeExecuteBody(
                    show_path=str(show),
                    source_path=str(source),
                    scan_id="not-a-real-scan",
                )
            )
            raise AssertionError("unknown scan was executed")
        except HTTPException as exc:
            assert exc.status_code == 409
            assert isinstance(exc.detail, dict)
            assert exc.detail["code"] == "scan_expired"
            assert "Run the scan again" in exc.detail["message"]
            assert "Traceback" not in exc.detail["message"]
    print("PASS  an unknown scan id is a readable 409")


def test_copy_error_sentences() -> None:
    cases: list[tuple[BaseException, str]] = [
        (OSError(errno.ENOSPC, "No space left on device"), "enough free space"),
        (PermissionError(errno.EACCES, "denied"), "denied access"),
        (FileNotFoundError(errno.ENOENT, "gone"), "disappeared"),
        (FileExistsError(errno.EEXIST, "exists"), "nothing was overwritten"),
        (RuntimeError("boom"), "Unexpected error (RuntimeError)"),
    ]
    busy = OSError(0, "busy")
    busy.winerror = 32  # type: ignore[attr-defined]
    sharing = OSError(0, "sharing")
    sharing.winerror = 33  # type: ignore[attr-defined]
    network = OSError(0, "network")
    network.winerror = 53  # type: ignore[attr-defined]
    disk = OSError(0, "disk")
    disk.winerror = 112  # type: ignore[attr-defined]
    cases.extend(
        [
            (busy, "in use"),
            (sharing, "in use"),
            (network, "network"),
            (disk, "enough free space"),
        ]
    )
    for exc, needle in cases:
        sentence = describe_copy_error(exc)
        assert needle in sentence, sentence
        assert "Errno" not in sentence
        assert "Traceback" not in sentence
        if not sentence.startswith("Unexpected error"):
            assert type(exc).__name__ not in sentence
    print("PASS  copy errors are plain sentences")


def test_failed_copy_logs_exception() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        source = folder / "source.mov"
        dest = folder / "dest.mov"
        _plant(source, b"data")
        logger = logging.getLogger("smit.intake")
        records: list[logging.LogRecord] = []

        class _Capture(logging.Handler):
            def emit(self, record: logging.LogRecord) -> None:
                records.append(record)

        handler = _Capture(level=logging.ERROR)
        logger.addHandler(handler)
        logger.setLevel(logging.ERROR)
        try:
            real_open = Path.open

            def boom(self: Path, mode: str = "r", *args, **kwargs):
                handle = real_open(self, mode, *args, **kwargs)
                if "smit-part" in self.name and "w" in mode:
                    def fail_write(*_a, **_k):
                        raise OSError(errno.ENOSPC, "No space left on device")

                    handle.write = fail_write  # type: ignore[method-assign]
                return handle

            with patch("pathlib.Path.open", boom):
                outcome = atomic_copy(source, dest)
        finally:
            logger.removeHandler(handler)
        assert not outcome
        assert "enough free space" in outcome.reason
        assert records
        assert any(str(source) in record.getMessage() and str(dest) in record.getMessage() for record in records)
        assert not dest.exists()
    print("PASS  a failed copy logs the exception")


def test_failed_copy_leaves_no_part_file() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        source = folder / "source.mov"
        dest = folder / "dest.mov"
        _plant(source, b"data")
        real_open = Path.open

        def boom(self: Path, mode: str = "r", *args, **kwargs):
            handle = real_open(self, mode, *args, **kwargs)
            if "smit-part" in self.name and "w" in mode:
                def fail_write(*_a, **_k):
                    raise PermissionError(errno.EACCES, "denied")

                handle.write = fail_write  # type: ignore[method-assign]
            return handle

        with patch("pathlib.Path.open", boom):
            outcome = atomic_copy(source, dest)
        assert not outcome
        assert list(folder.glob("*.smit-part")) == []
        assert not dest.exists()
    print("PASS  a failed copy leaves no part file")


def test_execute_continues_after_one_failure() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        show, config = _write_show(Path(tmp))
        source_root = show / "delivery"
        first = source_root / "SCR01_Opening_v01_20260618.mov"
        second = source_root / "SCR01_Closing_v01_20260618.mov"
        _plant(first, b"first")
        _plant(second, b"second")
        probe, parser = _patch_good()
        with probe, parser:
            plans, _stale = build_intake_plan(source_root, config, show)
        import modules.intake as intake

        real = intake.atomic_copy

        def maybe(source: Path, destination: Path, **kwargs) -> CopyOutcome:
            if source.name.startswith("SCR01_Opening"):
                return CopyOutcome(False, "Windows denied access to the file or folder.", "denied")
            return real(source, destination, **kwargs)

        with patch("modules.intake.atomic_copy", maybe):
            result = execute_plan(plans, show)
        assert len(result.copy_failures) == 1
        assert "denied access" in result.copy_failures[0][1]
        assert len(result.copied) == 1
        assert (show / "Media" / "SCR01" / second.name).read_bytes() == b"second"
        assert not (show / "Media" / "SCR01" / first.name).exists()
    print("PASS  one failed copy does not stop the rest of the delivery")


def main() -> int:
    tests = [
        test_review_collision_rename_is_used,
        test_screen_conflict_leaves_existing_file_untouched,
        test_probe_failure_path_does_not_overwrite_review,
        test_sequence_rename_keeps_frame_pattern,
        test_two_plans_never_share_a_review_name,
        test_atomic_copy_refuses_to_overwrite,
        test_destination_appears_after_scan,
        test_same_size_different_bytes_not_skipped,
        test_faithful_redelivery_is_quick_skip,
        test_same_bytes_different_mtime_is_hash_skip,
        test_hash_always_flag_catches_same_size_same_mtime_edit,
        test_sequence_every_frame_compared,
        test_sequence_partial_presence_copies_only_missing,
        test_duplicate_names_in_subfolders_all_route_to_review,
        test_two_duplicate_groups_name_only_their_own_folders,
        test_sequences_in_different_folders_do_not_merge,
        test_preflight_rejects_destination_outside_media,
        test_source_changed_after_scan_is_not_copied,
        test_sequence_failed_as_a_unit,
        test_scan_store_expiry_and_unknown_id,
        test_write_intake_log_survives_unrelated_destination,
        test_second_execute_while_locked_raises_busy,
        test_busy_message_while_locked_does_not_read_the_lock_byte,
        test_busy_message_reads_note_beside_the_lock_byte,
        test_lock_released_after_exception,
        test_tmp_cleanup_scope,
        test_concurrent_copies_to_same_destination,
        test_route_rejects_second_execute_immediately,
        test_unknown_scan_id_is_a_readable_conflict,
        test_copy_error_sentences,
        test_failed_copy_logs_exception,
        test_failed_copy_leaves_no_part_file,
        test_execute_continues_after_one_failure,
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
    print("\nAll intake safety tests passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
