"""Intake scan and execute endpoints."""

from __future__ import annotations

import asyncio
import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel

from backend.auth import websocket_refusal_code
from backend.scan_store import SCAN_EXPIRED_MESSAGE, ScanNotFoundError, scan_store
from backend.serializers import (
    execution_result_to_dict,
    intake_scan_result_to_dict,
)
from modules.config import ConfigInvalidError, ConfigNotFoundError, load_config
from modules.intake import (
    PlanRejected,
    append_to_delivery_log,
    build_intake_plan,
    CopyProgressEvent,
    execute_plan,
    write_intake_log,
)
from modules.copy_errors import describe_copy_error
from modules.intake_lock import IntakeBusyError
from modules.logsetup import log_file_path
from modules.setup import open_in_editor

router = APIRouter(prefix="/intake", tags=["intake"])

_scan_executor = ThreadPoolExecutor(max_workers=2)
_execute_executor = ThreadPoolExecutor(max_workers=1)
_executing: set[str] = set()
_executing_guard = threading.Lock()


class IntakeScanBody(BaseModel):
    show_path: str
    source_path: str


class IntakeExecuteBody(BaseModel):
    show_path: str
    source_path: str
    scan_id: str


class OpenLogBody(BaseModel):
    log_path: str


def _resolve_show_root(path: str) -> Path:
    show_root = Path(path)
    if not show_root.is_dir():
        raise HTTPException(status_code=404, detail="Show folder not found.")
    return show_root


def _resolve_source(path: str) -> Path:
    source = Path(path)
    if not source.is_dir():
        raise HTTPException(status_code=400, detail="Source folder not found.")
    return source


def _load_show_config(show_root: Path):
    try:
        return load_config(show_root)
    except (ConfigInvalidError, ConfigNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _run_scan(
    show_root: Path,
    source: Path,
    loop: asyncio.AbstractEventLoop | None = None,
    progress_queue: asyncio.Queue | None = None,
):
    config = _load_show_config(show_root)

    def on_progress(current: int, total: int, filename: str) -> None:
        if loop is not None and progress_queue is not None:
            loop.call_soon_threadsafe(
                progress_queue.put_nowait,
                {
                    "type": "progress",
                    "current": current,
                    "total": total,
                    "filename": filename,
                },
            )

    plans, stale = build_intake_plan(
        source, config, show_root, progress=on_progress
    )
    return plans, stale, config


def _paths_match(stored: str, actual: Path) -> bool:
    return os.path.normcase(os.path.abspath(stored)) == os.path.normcase(os.path.abspath(str(actual)))


def _show_key(show_root: Path) -> str:
    return os.path.normcase(str(show_root.resolve()))


def _begin_execute(show_root: Path) -> str:
    key = _show_key(show_root)
    with _executing_guard:
        if key in _executing:
            raise IntakeBusyError(
                "Another copy is already running into this show. "
                "Wait for it to finish, then scan again."
            )
        _executing.add(key)
    return key


def _end_execute(key: str) -> None:
    with _executing_guard:
        _executing.discard(key)


def _load_stored_scan(show_root: Path, source: Path, scan_id: str):
    stored = scan_store.get(scan_id)
    if (
        stored is None
        or not _paths_match(stored.show_path, show_root)
        or not _paths_match(stored.source_path, source)
    ):
        raise ScanNotFoundError(SCAN_EXPIRED_MESSAGE)
    return stored


def _detail_log_path() -> str:
    path = log_file_path()
    return "" if path is None else str(path)


def _run_execute(
    show_root: Path,
    source: Path,
    scan_id: str,
    loop: asyncio.AbstractEventLoop | None = None,
    progress_queue: asyncio.Queue | None = None,
):
    stored = _load_stored_scan(show_root, source, scan_id)
    plans = stored.plans
    stale = stored.stale
    key = _begin_execute(show_root)
    try:
        config = _load_show_config(show_root)
        conflicts_count = sum(1 for plan in plans if plan.version_conflict)

        def on_progress(event: CopyProgressEvent) -> None:
            if loop is not None and progress_queue is not None:
                loop.call_soon_threadsafe(
                    progress_queue.put_nowait,
                    {
                        "type": "progress",
                        "current": event.files_done,
                        "total": event.files_total,
                        "filename": event.filename,
                        "status": event.status,
                        "bytes_copied": event.bytes_copied,
                        "bytes_total": event.bytes_total,
                        "job_bytes_copied": event.job_bytes_copied,
                        "job_bytes_total": event.job_bytes_total,
                        "message": event.message,
                    },
                )

        result = execute_plan(plans, show_root, progress=on_progress, who="GUI")
        log_path = write_intake_log(
            show_root, plans, stale, result, source, config, proceeded=True
        )
        append_to_delivery_log(show_root, source, result, conflicts_count, log_path)
        return result, log_path
    finally:
        _end_execute(key)


@router.post("/scan")
def scan_intake(body: IntakeScanBody) -> dict:
    """Build an intake plan without copying files."""
    show_root = _resolve_show_root(body.show_path)
    source = _resolve_source(body.source_path)
    try:
        plans, stale, config = _run_scan(
            show_root, source
        )
    except OSError as exc:
        raise HTTPException(status_code=400, detail=f"Scan failed: {exc}") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    scan_id = scan_store.put(str(show_root), str(source), plans, stale)
    return intake_scan_result_to_dict(
        plans,
        stale,
        show_root,
        source,
        intake_mode=config.intake.mode,
        scan_id=scan_id,
    )


def _execute_http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, ScanNotFoundError):
        return HTTPException(
            status_code=409,
            detail={"code": "scan_expired", "message": str(exc)},
        )
    if isinstance(exc, IntakeBusyError):
        return HTTPException(
            status_code=409,
            detail={"code": "intake_busy", "message": str(exc)},
        )
    if isinstance(exc, PlanRejected):
        return HTTPException(
            status_code=400,
            detail={"code": "plan_rejected", "message": str(exc)},
        )
    if isinstance(exc, OSError):
        return HTTPException(status_code=400, detail=describe_copy_error(exc))
    raise exc


@router.post("/execute")
def execute_intake(body: IntakeExecuteBody) -> dict:
    """Execute the scan this backend stored. Client-sent plans are not accepted."""
    show_root = _resolve_show_root(body.show_path)
    source = _resolve_source(body.source_path)
    try:
        result, log_path = _run_execute(show_root, source, body.scan_id)
    except (ScanNotFoundError, IntakeBusyError, PlanRejected, OSError) as exc:
        raise _execute_http_error(exc) from exc
    return {
        "show_path": str(show_root),
        "source_path": str(source),
        "result": execution_result_to_dict(result),
        "intake_log_path": str(log_path),
        "detail_log_path": _detail_log_path(),
    }


@router.post("/open-log")
def open_intake_log(body: OpenLogBody) -> dict:
    """Open the detailed intake log in the system text editor."""
    log_path = Path(body.log_path)
    if not log_path.is_file():
        raise HTTPException(status_code=404, detail="Intake log not found.")
    opened = open_in_editor(log_path)
    return {"opened": opened, "log_path": str(log_path)}


async def _drain_progress_queue(
    websocket: WebSocket,
    queue: asyncio.Queue,
    done: asyncio.Event,
) -> None:
    while not done.is_set() or not queue.empty():
        try:
            message = queue.get_nowait()
        except asyncio.QueueEmpty:
            await asyncio.sleep(0.05)
            continue
        await websocket.send_json(message)


@router.websocket("/scan/ws")
async def scan_progress_ws(websocket: WebSocket) -> None:
    """Scan source folder with live progress events."""
    await websocket.accept()
    refused = False
    try:
        raw = await websocket.receive_text()
        payload = json.loads(raw) if raw else {}
        refusal = websocket_refusal_code(websocket, payload)
        if refusal is not None:
            await websocket.close(code=refusal)
            refused = True
            return
        show_path = payload.get("show_path", "")
        source_path = payload.get("source_path", "")
        if not show_path or not source_path:
            await websocket.send_json(
                {"type": "error", "message": "show_path and source_path are required."}
            )
            return

        show_root = _resolve_show_root(show_path)
        source = _resolve_source(source_path)

        await websocket.send_json({"type": "started", "message": "Scan started"})

        loop = asyncio.get_running_loop()
        queue: asyncio.Queue = asyncio.Queue()
        done = asyncio.Event()

        async def run_scan() -> tuple:
            return await loop.run_in_executor(
                _scan_executor,
                lambda: _run_scan(
                    show_root, source, loop, queue
                ),
            )

        drain_task = asyncio.create_task(_drain_progress_queue(websocket, queue, done))
        try:
            plans, stale, config = await run_scan()
        except HTTPException as exc:
            await websocket.send_json({"type": "error", "message": exc.detail})
            return
        except ValueError as exc:
            await websocket.send_json({"type": "error", "message": str(exc)})
            return
        except OSError as exc:
            await websocket.send_json({"type": "error", "message": f"Scan failed: {exc}"})
            return
        finally:
            done.set()
            await drain_task

        scan_id = scan_store.put(str(show_root), str(source), plans, stale)
        result = intake_scan_result_to_dict(
            plans,
            stale,
            show_root,
            source,
            intake_mode=config.intake.mode,
            scan_id=scan_id,
        )
        await websocket.send_json({"type": "complete", **result})
    except WebSocketDisconnect:
        return
    except json.JSONDecodeError:
        await websocket.send_json({"type": "error", "message": "Invalid JSON payload"})
    except Exception as exc:  # noqa: BLE001 — log the traceback; the client gets one sentence
        from modules.logsetup import user_message_for_unexpected

        await websocket.send_json(
            {"type": "error", "message": user_message_for_unexpected(exc, "scanning")}
        )
    finally:
        if not refused:
            await websocket.close()


@router.websocket("/execute/ws")
async def execute_progress_ws(websocket: WebSocket) -> None:
    """Execute an intake plan with live progress events."""
    await websocket.accept()
    refused = False
    try:
        raw = await websocket.receive_text()
        payload = json.loads(raw) if raw else {}
        refusal = websocket_refusal_code(websocket, payload)
        if refusal is not None:
            await websocket.close(code=refusal)
            refused = True
            return
        show_path = payload.get("show_path", "")
        source_path = payload.get("source_path", "")
        scan_id = payload.get("scan_id", "")
        if not show_path or not source_path or not scan_id:
            await websocket.send_json(
                {
                    "type": "error",
                    "code": "scan_expired",
                    "message": "show_path, source_path, and scan_id are required. Run the scan again.",
                }
            )
            return

        show_root = _resolve_show_root(show_path)
        source = _resolve_source(source_path)
        try:
            _load_stored_scan(show_root, source, scan_id)
        except ScanNotFoundError as exc:
            await websocket.send_json(
                {"type": "error", "code": "scan_expired", "message": str(exc)}
            )
            return

        await websocket.send_json({"type": "started", "message": "Copy started"})

        loop = asyncio.get_running_loop()
        queue: asyncio.Queue = asyncio.Queue()
        done = asyncio.Event()

        async def run_execute() -> tuple:
            return await loop.run_in_executor(
                _execute_executor,
                lambda: _run_execute(
                    show_root, source, scan_id, loop, queue
                ),
            )

        drain_task = asyncio.create_task(_drain_progress_queue(websocket, queue, done))
        try:
            result, log_path = await run_execute()
        except HTTPException as exc:
            detail = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
            await websocket.send_json({"type": "error", "message": detail})
            return
        except ScanNotFoundError as exc:
            await websocket.send_json(
                {"type": "error", "code": "scan_expired", "message": str(exc)}
            )
            return
        except IntakeBusyError as exc:
            await websocket.send_json(
                {"type": "error", "code": "intake_busy", "message": str(exc)}
            )
            return
        except PlanRejected as exc:
            await websocket.send_json(
                {"type": "error", "code": "plan_rejected", "message": str(exc)}
            )
            return
        except OSError as exc:
            await websocket.send_json(
                {"type": "error", "message": describe_copy_error(exc)}
            )
            return
        finally:
            done.set()
            await drain_task

        await websocket.send_json(
            {
                "type": "complete",
                "show_path": str(show_root),
                "source_path": str(source),
                "result": execution_result_to_dict(result),
                "intake_log_path": str(log_path),
                "detail_log_path": _detail_log_path(),
            }
        )
    except WebSocketDisconnect:
        return
    except json.JSONDecodeError:
        await websocket.send_json({"type": "error", "message": "Invalid JSON payload"})
    except Exception as exc:  # noqa: BLE001 — log the traceback; the client gets one sentence
        from modules.logsetup import user_message_for_unexpected

        await websocket.send_json(
            {"type": "error", "message": user_message_for_unexpected(exc, "copying")}
        )
    finally:
        if not refused:
            await websocket.close()
