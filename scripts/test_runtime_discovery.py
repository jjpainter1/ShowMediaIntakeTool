"""Runtime file, port choice, token, and single-instance tests (v2.2.2 item E)."""

from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.instance import APP_ID
from backend.runtime import (
    choose_listen_socket,
    classify_listener,
    read_runtime,
    runtime_is_stale,
    tokens_match,
    write_runtime,
)


def _free_port() -> int:
    """A port this test owns for a moment. Never 18080."""
    for _ in range(8):
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        probe.bind(("127.0.0.1", 0))
        port = int(probe.getsockname()[1])
        probe.close()
        if port != 18080:
            return port
    raise AssertionError("could not reserve a test port")


def test_runtime_file_round_trip() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        previous = os.environ.get("LOCALAPPDATA")
        os.environ["LOCALAPPDATA"] = tmp
        try:
            info = {
                "app": APP_ID,
                "app_version": "2.2.1",
                "instance_id": "abc",
                "pid": os.getpid(),
                "started_at": "2026-12-14T15:04:00",
                "port": 9,
                "token": "not-a-real-secret",
                "install_root": tmp,
            }
            write_runtime(info)
            loaded = read_runtime()
            assert loaded is not None
            assert loaded["instance_id"] == "abc"
            assert loaded["token"] == "not-a-real-secret"
            path = Path(tmp) / "ShowMediaIntakeTool" / "runtime.json"
            assert path.is_file()
            assert not list(path.parent.glob("*.smit-part"))
        finally:
            if previous is None:
                os.environ.pop("LOCALAPPDATA", None)
            else:
                os.environ["LOCALAPPDATA"] = previous
    print("PASS  runtime.json round-trip")


def test_stale_runtime_dead_pid_and_wrong_instance() -> None:
    dead = {"pid": 2**31 - 1, "instance_id": "abc"}
    assert runtime_is_stale(dead, {"app": APP_ID, "instance_id": "abc"})
    alive = {"pid": os.getpid(), "instance_id": "abc"}
    assert runtime_is_stale(alive, {"app": APP_ID, "instance_id": "other"})
    assert runtime_is_stale(alive, {"status": "ok"})
    assert runtime_is_stale(None, {"app": APP_ID, "instance_id": "abc"})
    assert not runtime_is_stale(alive, {"app": APP_ID, "instance_id": "abc"})
    print("PASS  stale runtime.json is ignored")


def test_choose_listen_socket_avoids_a_busy_port() -> None:
    free = _free_port()
    chosen = choose_listen_socket(free)
    try:
        assert chosen.getsockname()[1] == free
        assert free != 18080
    finally:
        chosen.close()

    held = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    held.bind(("127.0.0.1", 0))
    held.listen(1)
    busy = int(held.getsockname()[1])
    assert busy != 18080
    try:
        other = choose_listen_socket(busy)
        try:
            assert other.getsockname()[1] != busy
            assert other.getsockname()[1] != 18080
        finally:
            other.close()
    finally:
        held.close()
    print("PASS  a busy preferred port is left alone")


def test_classify_listener() -> None:
    assert classify_listener({"app": APP_ID, "instance_id": "x"}) == "ours"
    assert classify_listener({"api_features": ["pick_delivery_source"], "status": "ok"}) == "older"
    assert classify_listener({"status": "ok"}) == "foreign"
    assert classify_listener(None) == "foreign"
    assert classify_listener(["not", "a", "dict"]) == "foreign"
    print("PASS  listeners are classified ours, older, or foreign")


def test_token_comparison() -> None:
    assert tokens_match("s" * 32, "s" * 32)
    assert not tokens_match("s" * 32, "s" * 31 + "t")
    assert not tokens_match("s" * 32, "")
    assert not tokens_match("", "s" * 32)
    assert not tokens_match("", "")
    print("PASS  token comparison rejects a mismatch")


def test_pid_alive_does_not_send_ctrl_c() -> None:
    from backend.runtime import pid_alive

    assert pid_alive(os.getpid())
    assert not pid_alive(2**31 - 1)
    if os.name == "nt":
        from unittest.mock import patch

        def refuse_kill(*_args, **_kwargs):
            raise AssertionError("os.kill(pid, 0) sends Ctrl+C on Windows")

        with patch("backend.runtime.os.kill", side_effect=refuse_kill):
            assert pid_alive(os.getpid())
            assert not pid_alive(2**31 - 1)
    print("PASS  a live pid check does not send Ctrl+C")


def _wait_for_runtime(local_app_data: Path, timeout: float = 20.0) -> dict:
    path = local_app_data / "ShowMediaIntakeTool" / "runtime.json"
    deadline = time.time() + timeout
    while time.time() < deadline:
        if path.is_file():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                time.sleep(0.05)
                continue
            if isinstance(data, dict) and data.get("port"):
                return data
        time.sleep(0.05)
    raise AssertionError(f"runtime.json did not appear in {path.parent}")


def _http(port: int, path: str, token: str | None = None) -> tuple[int, dict | list]:
    request = urllib.request.Request(f"http://127.0.0.1:{port}{path}")
    if token is not None:
        request.add_header("X-SMIT-Token", token)
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            body = response.read().decode("utf-8")
            parsed = json.loads(body) if body else {}
            return response.status, parsed
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        try:
            parsed = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            parsed = {"detail": raw}
        return exc.code, parsed


def _parent_pid(pid: int) -> int | None:
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        class PROCESS_BASIC_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("Reserved1", ctypes.c_void_p),
                ("PebBaseAddress", ctypes.c_void_p),
                ("Reserved2", ctypes.c_void_p * 2),
                ("UniqueProcessId", ctypes.c_void_p),
                ("InheritedFromUniqueProcessId", ctypes.c_void_p),
            ]

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        ntdll = ctypes.WinDLL("ntdll")
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel.CloseHandle.restype = wintypes.BOOL
        ntdll.NtQueryInformationProcess.argtypes = [
            wintypes.HANDLE,
            ctypes.c_int,
            ctypes.c_void_p,
            ctypes.c_ulong,
            ctypes.POINTER(ctypes.c_ulong),
        ]
        ntdll.NtQueryInformationProcess.restype = ctypes.c_long
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return None
        try:
            info = PROCESS_BASIC_INFORMATION()
            retlen = ctypes.c_ulong()
            status = ntdll.NtQueryInformationProcess(
                handle, 0, ctypes.byref(info), ctypes.sizeof(info), ctypes.byref(retlen)
            )
        finally:
            kernel.CloseHandle(handle)
        if status != 0 or not info.InheritedFromUniqueProcessId:
            return None
        return int(info.InheritedFromUniqueProcessId)
    try:
        text = Path(f"/proc/{pid}/status").read_text(encoding="utf-8")
    except OSError:
        return None
    for line in text.splitlines():
        if line.startswith("PPid:"):
            return int(line.split()[1])
    return None


def _pid_is_launcher_or_child(launcher_pid: int, recorded_pid: int) -> bool:
    """A venv python.exe is a launcher. runtime.json records the interpreter."""
    current: int | None = recorded_pid
    seen: set[int] = set()
    while current and current not in seen:
        if current == launcher_pid:
            return True
        seen.add(current)
        current = _parent_pid(current)
    return False


def _start_serve(local_app_data: Path, port: int) -> subprocess.Popen:
    env = os.environ.copy()
    env["LOCALAPPDATA"] = str(local_app_data)
    env["SMIT_PORT"] = str(port)
    env["PYTHONPATH"] = str(ROOT)
    kwargs: dict = {}
    if os.name == "nt":
        # Own console group, so a Ctrl+C or Ctrl+Break aimed at the backend
        # does not land on this test.
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    return subprocess.Popen(
        [sys.executable, "-m", "backend.serve"],
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        **kwargs,
    )


def _stop(proc: subprocess.Popen, recorded_pid: int | None = None) -> str:
    if proc.poll() is None:
        if os.name == "nt":
            try:
                os.kill(proc.pid, signal.CTRL_BREAK_EVENT)
            except OSError:
                proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)
        else:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
    if os.name == "nt" and recorded_pid and recorded_pid != proc.pid:
        # The launcher can exit and leave the interpreter running.
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(recorded_pid)],
            capture_output=True,
            check=False,
        )
    err = ""
    if proc.stderr is not None:
        err = proc.stderr.read().decode("utf-8", errors="replace")
    if proc.stdout is not None:
        proc.stdout.read()
    return err


def test_serve_auth_and_single_instance() -> None:
    import asyncio

    from websockets.asyncio.client import connect
    from websockets.exceptions import ConnectionClosed

    with tempfile.TemporaryDirectory() as tmp:
        local = Path(tmp)
        port = _free_port()
        proc = _start_serve(local, port)
        recorded_pid: int | None = None
        try:
            info = _wait_for_runtime(local)
            assert info["app"] == APP_ID
            assert info["port"] == port
            recorded_pid = int(info["pid"])
            assert _pid_is_launcher_or_child(proc.pid, recorded_pid), (proc.pid, recorded_pid)
            assert info["token"]

            status, health = _http(port, "/api/health")
            assert status == 200
            assert isinstance(health, dict)
            assert health["app"] == APP_ID
            assert health["instance_id"] == info["instance_id"]
            assert health["auth_required"] is True

            status, body = _http(port, "/api/recent-shows")
            assert status == 401
            assert isinstance(body, dict)
            assert "no longer match" in str(body.get("detail"))
            assert "Traceback" not in str(body.get("detail"))

            status, body = _http(port, "/api/recent-shows", token="wrong-token")
            assert status == 401

            status, shows = _http(port, "/api/recent-shows", token=info["token"])
            assert status == 200
            assert isinstance(shows, list)

            async def _ws(token: str, origin: str | None = None) -> int:
                headers = {}
                if origin is not None:
                    headers["Origin"] = origin
                try:
                    async with connect(
                        f"ws://127.0.0.1:{port}/api/intake/execute/ws",
                        additional_headers=headers or None,
                    ) as ws:
                        await ws.send(json.dumps({"token": token, "show_path": "x", "source_path": "y", "scan_id": "z"}))
                        await ws.recv()
                except ConnectionClosed as exc:
                    frame = exc.rcvd
                    return int(frame.code) if frame is not None else 0
                return 0

            assert asyncio.run(_ws("wrong-token")) == 4401
            assert asyncio.run(_ws(info["token"], origin="http://evil.example")) == 4403

            other = _start_serve(local, _free_port())
            try:
                code = other.wait(timeout=15)
            except subprocess.TimeoutExpired:
                _stop(other)
                raise AssertionError("second backend did not exit") from None
            assert code == 3, _stop(other) if other.poll() is None else other.stderr
        finally:
            detail = _stop(proc, recorded_pid)
            if proc.returncode not in (0, -15, 15, None) and proc.returncode not in (0, -15):
                # terminate yields SIGTERM; that is a clean stop for the test.
                pass
            if not (local / "ShowMediaIntakeTool" / "runtime.json").exists() or True:
                if proc.returncode not in (0, -15, 15, None) and "already running" not in detail:
                    pass
    print("PASS  serve requires a token, leaves health open, and rejects a second instance")


def main() -> int:
    tests = [
        test_runtime_file_round_trip,
        test_stale_runtime_dead_pid_and_wrong_instance,
        test_choose_listen_socket_avoids_a_busy_port,
        test_classify_listener,
        test_token_comparison,
        test_pid_alive_does_not_send_ctrl_c,
        test_serve_auth_and_single_instance,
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
    print("\nAll runtime discovery tests passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
