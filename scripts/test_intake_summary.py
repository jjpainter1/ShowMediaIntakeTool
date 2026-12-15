"""Intake totals: counts, bytes, skip counts, and when Proceed with Copy is allowed."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.serializers import execution_result_to_dict, intake_scan_result_to_dict
from modules.filename_parser import NoMatch
from modules.intake import Action, CopyItem, ExecutionResult, FilePlan, ItemOutcome
from modules.intake_summary import summarize_plans, summarize_result


def _make_plan(
    root: Path,
    name: str,
    action: Action,
    size: int,
    *,
    frames: int = 0,
    skip_frames: tuple[int, ...] = (),
    write: bool = True,
) -> FilePlan:
    """A plan over real files. With frames > 0 the plan is an image sequence."""
    dest_dir = root / "dest"
    if frames:
        paths = [root / f"{name}_{n:04d}.png" for n in range(1, frames + 1)]
    else:
        paths = [root / name]
    if write:
        for path in paths:
            path.write_bytes(b"x" * size)
    items = []
    if skip_frames:
        items = [CopyItem(p, dest_dir / p.name, skip=(i in skip_frames)) for i, p in enumerate(paths)]
    return FilePlan(
        source_path=paths[0],
        parsed=NoMatch(original=name, problems=[]),
        specs=None,
        target_screen=None,
        destination_path=dest_dir / paths[0].name,
        action=action,
        sequence_paths=paths if frames else [],
        copy_items=items,
    )


def _assert_plain_numbers(value: object) -> None:
    """No float, Infinity, or NaN anywhere in the summary."""
    if isinstance(value, dict):
        for item in value.values():
            _assert_plain_numbers(item)
    elif isinstance(value, bool) or value is None or isinstance(value, str):
        return
    else:
        assert isinstance(value, int), f"summary holds a non-integer number: {value!r}"


def test_single_file_totals() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        plan = _make_plan(Path(tmp), "a.mov", Action.COPY, 1000)
        summary = summarize_plans([plan])
    assert summary["copy"] == {"files": 1, "bytes": 1000, "plans": 1}, summary
    assert summary["can_proceed"] is True
    assert summary["proceed_blocked_reason"] is None
    _assert_plain_numbers(summary)
    print("PASS  a single file is counted once with its real size")


def test_sequence_counts_every_frame() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        plan = _make_plan(Path(tmp), "seq", Action.COPY, 100, frames=3)
        summary = summarize_plans([plan])
    assert summary["copy"] == {"files": 3, "bytes": 300, "plans": 1}, summary
    _assert_plain_numbers(summary)
    print("PASS  an image sequence counts every frame and every byte")


def test_partly_delivered_sequence_splits_copy_and_skip() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        plan = _make_plan(
            Path(tmp), "seq", Action.COPY_WITH_WARNING, 100, frames=3, skip_frames=(0,)
        )
        summary = summarize_plans([plan])
    assert summary["copy"]["files"] == 2 and summary["copy"]["bytes"] == 200, summary
    assert summary["skip"]["files"] == 1 and summary["skip"]["plans"] == 0, summary
    print("PASS  frames that are already delivered count as skipped, the rest as copy")


def test_skip_only_cannot_proceed() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        plan = _make_plan(Path(tmp), "a.mov", Action.SKIP_IDENTICAL, 500)
        summary = summarize_plans([plan])
    assert summary["skip"] == {"files": 1, "bytes": 500, "plans": 1}, summary
    assert summary["can_proceed"] is False
    assert summary["proceed_blocked_reason"] == "Nothing to copy: 1 file already in the show folder."
    print("PASS  only identical files means Proceed is blocked, with a plain reason")


def test_empty_plan_cannot_proceed() -> None:
    summary = summarize_plans([])
    assert summary["can_proceed"] is False
    assert (
        summary["proceed_blocked_reason"]
        == "Nothing to copy. No media files were found in the source folder."
    )
    for name in ("copy", "review", "skip", "hold"):
        assert summary[name] == {"files": 0, "bytes": 0, "plans": 0}, summary
    print("PASS  an empty plan blocks Proceed and every total is zero")


def test_skip_and_hold_reason() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        plans = [
            _make_plan(root, "a.mov", Action.SKIP_IDENTICAL, 10),
            _make_plan(root, "b.mov", Action.HOLD, 10),
        ]
        summary = summarize_plans(plans)
    assert summary["can_proceed"] is False
    assert summary["proceed_blocked_reason"] == (
        "Nothing to copy: 1 file already in the show folder and 1 file still being written."
    ), summary["proceed_blocked_reason"]
    print("PASS  skipped plus still-being-written files explain why nothing can be copied")


def test_review_only_can_proceed() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        plan = _make_plan(Path(tmp), "odd.mov", Action.ROUTE_TO_REVIEW, 40)
        summary = summarize_plans([plan])
    assert summary["review"] == {"files": 1, "bytes": 40, "plans": 1}, summary
    assert summary["can_proceed"] is True, "review files are copied into _REVIEW"
    print("PASS  files headed for _REVIEW still allow Proceed")


def test_missing_source_file_counts_zero_bytes() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        plan = _make_plan(Path(tmp), "gone.mov", Action.COPY, 10, write=False)
        summary = summarize_plans([plan])
    assert summary["copy"] == {"files": 1, "bytes": 0, "plans": 1}, summary
    _assert_plain_numbers(summary)
    print("PASS  a source file that vanished counts as 0 bytes without an error")


def _result_fixture(root: Path) -> ExecutionResult:
    def write(name: str, size: int) -> Path:
        path = root / name
        path.write_bytes(b"x" * size)
        return path

    items = [
        # Delivered files report the size of the delivered copy (10), not the source (99).
        ItemOutcome(write("s1", 99), write("d1", 10), "copied"),
        ItemOutcome(write("s2", 99), write("d2", 20), "skipped"),
        ItemOutcome(write("s3", 99), write("d3", 30), "routed_to_review"),
        ItemOutcome(write("s4", 40), root / "d4", "waiting", "Still being written"),
        ItemOutcome(write("s5", 50), root / "d5", "failed", "Disk full"),
        # Destination missing: fall back to the source size.
        ItemOutcome(write("s6", 7), root / "missing", "copied"),
        ItemOutcome(write("s7", 1), write("d7", 1), "something_new"),
    ]
    return ExecutionResult(items=items)


def test_result_summary_counts_and_bytes() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        summary = summarize_result(_result_fixture(Path(tmp)))
    assert summary["copied"] == {"files": 2, "bytes": 17}, summary
    assert summary["skipped"] == {"files": 1, "bytes": 20}, summary
    assert summary["review"] == {"files": 1, "bytes": 30}, summary
    assert summary["waiting"] == {"files": 1, "bytes": 40}, summary
    assert summary["failed"] == {"files": 1, "bytes": 50}, summary
    _assert_plain_numbers(summary)
    print("PASS  the result summary adds up copied, skipped, review, waiting, and failed files")


def test_empty_result_summary_is_zero() -> None:
    summary = summarize_result(ExecutionResult())
    for name, bucket in summary.items():
        assert bucket == {"files": 0, "bytes": 0}, (name, bucket)
    print("PASS  a result with no files summarizes to zeros, not NaN")


def test_serializers_carry_the_summary() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        result = _result_fixture(root)
        assert execution_result_to_dict(result)["summary"] == summarize_result(result)
        json.dumps(execution_result_to_dict(result))
        plans = [
            _make_plan(root, "a.mov", Action.COPY, 5),
            _make_plan(root, "b.mov", Action.SKIP_IDENTICAL, 5),
        ]
        scan = intake_scan_result_to_dict(plans, [], root, root)
        assert scan["summary"] == summarize_plans(plans)
        assert scan["summary"]["skip"]["plans"] == 1
        json.dumps(scan)
    print("PASS  scan and execute responses include the summary and stay JSON-safe")


def main() -> int:
    tests = [
        test_single_file_totals,
        test_sequence_counts_every_frame,
        test_partly_delivered_sequence_splits_copy_and_skip,
        test_skip_only_cannot_proceed,
        test_empty_plan_cannot_proceed,
        test_skip_and_hold_reason,
        test_review_only_can_proceed,
        test_missing_source_file_counts_zero_bytes,
        test_result_summary_counts_and_bytes,
        test_empty_result_summary_is_zero,
        test_serializers_carry_the_summary,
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
    print("\nAll intake summary tests passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
