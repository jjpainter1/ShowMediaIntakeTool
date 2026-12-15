"""Totals and "can I proceed?" rules for an intake plan and its result.

The rules live here so every front end shows the same numbers. The desktop app
only displays what these functions return, and the totals can never be
Infinity or NaN because nothing here divides.

A "file" is one file on disk, so a 240-frame image sequence counts as 240
files. A "plan" is one row in the intake plan, so the same sequence is one plan.
"""

from __future__ import annotations

import logging
from pathlib import Path

from modules.intake import (
    Action,
    CopyItem,
    ExecutionResult,
    FilePlan,
    _path_size,
    _source_paths_for_plan,
)

_LOGGER = logging.getLogger("smit")

PLAN_BUCKETS = ("copy", "review", "skip", "hold")
RESULT_BUCKETS = ("copied", "review", "skipped", "waiting", "failed")


def _empty_bucket(*, with_plans: bool) -> dict[str, int]:
    bucket = {"files": 0, "bytes": 0}
    if with_plans:
        bucket["plans"] = 0
    return bucket


def plan_items(plan: FilePlan) -> list[CopyItem]:
    """The files a plan covers. Reads the plan; never changes it."""
    if plan.copy_items:
        return list(plan.copy_items)
    skip = plan.action == Action.SKIP_IDENTICAL
    return [CopyItem(src, plan.destination_path, skip=skip) for src in _source_paths_for_plan(plan)]


def summarize_plans(plans: list[FilePlan]) -> dict:
    """Counts and bytes per outcome, plus whether Proceed with Copy makes sense.

    A review file is copied into _REVIEW, so it counts as something to proceed
    with. Files that are identical (skip) or still being written (hold) do not.
    """
    buckets = {name: _empty_bucket(with_plans=True) for name in PLAN_BUCKETS}
    for plan in plans:
        if plan.action == Action.HOLD:
            plan_bucket = "hold"
        elif plan.action == Action.SKIP_IDENTICAL:
            plan_bucket = "skip"
        elif plan.action == Action.ROUTE_TO_REVIEW:
            plan_bucket = "review"
        else:
            plan_bucket = "copy"
        buckets[plan_bucket]["plans"] += 1
        for item in plan_items(plan):
            # A partly delivered sequence has some frames that are already there.
            bucket = "skip" if item.skip and plan_bucket in ("copy", "review") else plan_bucket
            buckets[bucket]["files"] += 1
            buckets[bucket]["bytes"] += _path_size(item.source)

    will_copy = buckets["copy"]["files"] + buckets["review"]["files"]
    return {
        **buckets,
        "plans_total": len(plans),
        "can_proceed": will_copy > 0,
        "proceed_blocked_reason": None if will_copy > 0 else _blocked_reason(buckets, len(plans)),
    }


def _blocked_reason(buckets: dict[str, dict[str, int]], plan_count: int) -> str:
    if plan_count == 0:
        return "Nothing to copy. No media files were found in the source folder."
    skipped = buckets["skip"]["files"]
    waiting = buckets["hold"]["files"]
    parts = []
    if skipped:
        parts.append(f"{_files(skipped)} already in the show folder")
    if waiting:
        parts.append(f"{_files(waiting)} still being written")
    if not parts:
        return "Nothing to copy. No files in this plan can be copied."
    return "Nothing to copy: " + " and ".join(parts) + "."


def _files(count: int) -> str:
    return f"{count:,} file" + ("" if count == 1 else "s")


def summarize_result(result: ExecutionResult) -> dict:
    """Counts and bytes of what an intake run did, from the per-file outcomes."""
    buckets = {name: _empty_bucket(with_plans=False) for name in RESULT_BUCKETS}
    names = {
        "copied": "copied",
        "routed_to_review": "review",
        "skipped": "skipped",
        "waiting": "waiting",
        "failed": "failed",
    }
    for item in result.items:
        key = names.get(item.outcome)
        if key is None:
            _LOGGER.warning("Unknown intake outcome %r left out of the summary", item.outcome)
            continue
        buckets[key]["files"] += 1
        buckets[key]["bytes"] += _item_bytes(item.source, item.destination, item.outcome)
    return buckets


def _item_bytes(source: Path, destination: Path, outcome: str) -> int:
    """Size on disk. Prefer the delivered file; fall back to the source."""
    if outcome in ("copied", "routed_to_review", "skipped"):
        size = _path_size(destination)
        if size:
            return size
    return _path_size(source)
