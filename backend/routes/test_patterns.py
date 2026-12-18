"""Test pattern check, export planning, and PNG upload endpoints.

Python owns all rules, path resolution, PNG validation, and atomic writes.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from backend.test_pattern_store import (
    MAX_PLAN_ITEMS,
    PLAN_EXPIRED_MESSAGE,
    PlannedPatternItem,
    plan_store,
)
from modules.logsetup import unexpected_error_message
from modules.test_pattern_export import (
    MAX_PNG_UPLOAD_BYTES,
    VALID_ON_EXISTS,
    PatternExportError,
    next_versioned_filename,
    resolve_output_folder,
    verify_target_file_inside_folder,
    write_pattern_png,
)
from modules.test_patterns import check

router = APIRouter(prefix="/test-patterns", tags=["test-patterns"])
_log = logging.getLogger("smit.testpatterns")


class CheckBody(BaseModel):
    """The editor's current, possibly unsaved values.

    Fields are untyped on purpose: bad values get the plain-English messages
    from modules.test_patterns instead of a generic request error.
    """

    show_name: Any = ""
    screens: Any = None
    test_patterns: Any = None


class PlanBody(BaseModel):
    """Request to plan a test-pattern PNG export for a show."""

    path: str = Field(..., min_length=1)
    show_name: Any = ""
    screens: Any = None
    test_patterns: Any = None
    screen_ids: list[str] | None = None
    on_exists: str = "ask"


def _resolve_show_root(path: str) -> Path:
    show_root = Path(path)
    if not show_root.is_dir():
        raise HTTPException(status_code=404, detail="Show folder not found.")
    return show_root


@router.post("/check")
def check_test_patterns(body: CheckBody) -> dict:
    """Validate and resolve test pattern settings for each screen. No disk writes."""
    try:
        return check(
            {
                "show_name": body.show_name,
                "screens": [] if body.screens is None else body.screens,
                "test_patterns": body.test_patterns,
            }
        )
    except Exception as exc:
        _log.exception("Test pattern check failed")
        raise HTTPException(
            status_code=400,
            detail=unexpected_error_message("checking the test pattern settings"),
        ) from exc


@router.post("/plan")
def plan_test_patterns(body: PlanBody) -> dict:
    """Re-validate screens, check existing files, and store an export plan."""
    on_exists = body.on_exists if isinstance(body.on_exists, str) else "ask"
    if on_exists not in VALID_ON_EXISTS:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid on_exists mode '{on_exists}'. Use ask, replace, skip, or version.",
        )

    show_root = _resolve_show_root(body.path)
    try:
        output_folder = resolve_output_folder(show_root)
    except PatternExportError as exc:
        _log.warning("Plan rejected for %s: %s", show_root, exc)
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    try:
        checked = check(
            {
                "show_name": body.show_name,
                "screens": [] if body.screens is None else body.screens,
                "test_patterns": body.test_patterns,
            }
        )
    except Exception as exc:
        _log.exception("Test pattern plan check failed")
        raise HTTPException(
            status_code=400,
            detail=unexpected_error_message("planning the test pattern export"),
        ) from exc

    selected_ids = set(body.screen_ids) if body.screen_ids is not None else None
    screen_results = checked["screens"]
    if selected_ids is not None:
        screen_results = [s for s in screen_results if s.get("id") in selected_ids]

    if len(screen_results) > MAX_PLAN_ITEMS:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot plan more than {MAX_PLAN_ITEMS} screens in one export.",
        )

    planned_items: list[PlannedPatternItem] = []
    response_items: list[dict] = []
    existing_files: list[str] = []
    errors: list[dict] = []

    for item_index, screen in enumerate(screen_results):
        screen_id = str(screen.get("id") or f"Screen {item_index + 1}")
        canvas = screen.get("canvas")
        filename = screen.get("filename")
        screen_errors = list(screen.get("errors") or [])

        if screen_errors or not canvas or not filename:
            msg = (
                screen_errors[0]["message"]
                if screen_errors
                else f"{screen_id} cannot be exported because its canvas or file name is invalid."
            )
            errors.append({"screen_id": screen_id, "message": msg})
            planned_items.append(
                PlannedPatternItem(
                    index=item_index,
                    screen_id=screen_id,
                    label=screen_id,
                    width=int(canvas["width"]) if canvas else 0,
                    height=int(canvas["height"]) if canvas else 0,
                    filename=filename or "",
                    target_path="",
                    exists=False,
                    action="error",
                    error=msg,
                )
            )
            response_items.append(
                {
                    "index": item_index,
                    "screen_id": screen_id,
                    "canvas": canvas,
                    "filename": filename,
                    "exists": False,
                    "action": "error",
                    "error": msg,
                    "render": screen.get("render"),
                    "resolved": screen,
                }
            )
            continue

        try:
            target = verify_target_file_inside_folder(output_folder, filename)
        except PatternExportError as exc:
            msg = str(exc)
            errors.append({"screen_id": screen_id, "message": msg})
            planned_items.append(
                PlannedPatternItem(
                    index=item_index,
                    screen_id=screen_id,
                    label=screen_id,
                    width=int(canvas["width"]),
                    height=int(canvas["height"]),
                    filename=filename,
                    target_path="",
                    exists=False,
                    action="error",
                    error=msg,
                )
            )
            response_items.append(
                {
                    "index": item_index,
                    "screen_id": screen_id,
                    "canvas": canvas,
                    "filename": filename,
                    "exists": False,
                    "action": "error",
                    "error": msg,
                    "render": screen.get("render"),
                    "resolved": screen,
                }
            )
            continue

        exists = target.exists()
        final_filename = filename
        final_target = target
        action = "write"

        if exists:
            existing_files.append(filename)
            if on_exists == "ask":
                action = "ask"
            elif on_exists == "replace":
                action = "replace"
            elif on_exists == "skip":
                action = "skip"
            elif on_exists == "version":
                try:
                    final_filename = next_versioned_filename(output_folder, filename)
                    final_target = verify_target_file_inside_folder(output_folder, final_filename)
                    action = "version"
                except PatternExportError as exc:
                    msg = str(exc)
                    errors.append({"screen_id": screen_id, "message": msg})
                    action = "error"

        planned_items.append(
            PlannedPatternItem(
                index=item_index,
                screen_id=screen_id,
                label=screen_id,
                width=int(canvas["width"]),
                height=int(canvas["height"]),
                filename=final_filename,
                target_path=str(final_target),
                exists=exists,
                action=action,
                error=errors[-1]["message"] if action == "error" and errors else None,
            )
        )
        response_items.append(
            {
                "index": item_index,
                "screen_id": screen_id,
                "canvas": canvas,
                "filename": final_filename,
                "exists": exists,
                "action": action,
                "error": planned_items[-1].error,
                "render": screen.get("render"),
                "resolved": screen,
            }
        )

    needs_decision = on_exists == "ask" and len(existing_files) > 0
    plan_id: str | None = None
    if not needs_decision:
        stored = plan_store.put(str(show_root.resolve()), str(output_folder), planned_items)
        plan_id = stored.plan_id

    return {
        "plan_id": plan_id,
        "folder": str(output_folder),
        "needs_decision": needs_decision,
        "existing_files": existing_files,
        "items": response_items,
        "errors": errors,
        "warnings": checked["warnings"],
    }


@router.put("/plan/{plan_id}/items/{index}")
async def upload_test_pattern_png(plan_id: str, index: int, request: Request) -> dict:
    """Validate and atomically write a rendered PNG for a planned screen."""
    try:
        plan, item = plan_store.claim_item(plan_id, index)
    except KeyError as exc:
        msg = exc.args[0] if exc.args else PLAN_EXPIRED_MESSAGE
        _log.warning("Upload rejected (plan missing/expired): %s", msg)
        raise HTTPException(status_code=404, detail=msg) from exc
    except IndexError as exc:
        msg = "That screen index is not part of this export plan. Nothing was saved."
        _log.warning("Upload rejected: %s", msg)
        raise HTTPException(status_code=404, detail=msg) from exc
    except ValueError as exc:
        msg = str(exc)
        _log.warning("Upload rejected for item %s: %s", index, msg)
        raise HTTPException(status_code=400, detail=msg) from exc

    if item.action == "ask":
        msg = f"{item.filename} already exists and overwrite was not confirmed. Nothing was saved."
        _log.warning("Upload rejected (unconfirmed overwrite): %s", msg)
        raise HTTPException(status_code=409, detail=msg)

    # Stream raw request body with strict byte cap so huge uploads never blow memory.
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > MAX_PNG_UPLOAD_BYTES:
            msg = "The uploaded PNG is larger than the 512 MB limit. Nothing was saved."
            _log.warning("Upload rejected (size cap): %s", msg)
            raise HTTPException(status_code=413, detail=msg)
        chunks.append(chunk)
    data = b"".join(chunks)

    try:
        # Re-verify output folder stays inside show root right before writing.
        output_folder = resolve_output_folder(Path(plan.show_path))
        result = write_pattern_png(
            output_folder,
            item.filename,
            data,
            item.width,
            item.height,
            item.label,
            allow_overwrite=(item.action == "replace"),
        )
    except PatternExportError as exc:
        msg = str(exc)
        _log.warning("PNG upload refused for %s: %s", item.screen_id, msg)
        raise HTTPException(status_code=400, detail=msg) from exc
    except Exception as exc:
        _log.exception("Unexpected error saving PNG for %s", item.screen_id)
        raise HTTPException(
            status_code=500,
            detail=unexpected_error_message("saving the test pattern PNG"),
        ) from exc

    plan_store.mark_written(plan_id, index)
    return result
