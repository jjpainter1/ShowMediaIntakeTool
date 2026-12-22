"""API smoke test against a private backend.

This used to assume a server already listening on port 18080 and assert
phase == 2. Health is phase 6 now, and production requires a token, so the
script starts its own backend on a free port and talks to that. It does not
touch port 18080. Registered in scripts/run-tests.ps1.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _free_port() -> int:
    for _ in range(8):
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        probe.bind(("127.0.0.1", 0))
        port = int(probe.getsockname()[1])
        probe.close()
        if port != 18080:
            return port
    raise AssertionError("could not reserve a test port")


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
            if isinstance(data, dict) and data.get("port") and data.get("token"):
                return data
        time.sleep(0.05)
    raise AssertionError(f"runtime.json did not appear in {path.parent}")


def _request(port: int, path: str, token: str | None, method: str = "GET", body: dict | None = None):
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}",
        data=data,
        method=method,
    )
    if body is not None:
        request.add_header("Content-Type", "application/json")
    if token is not None:
        request.add_header("X-SMIT-Token", token)
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            raw = response.read().decode("utf-8")
            parsed = json.loads(raw) if raw else {}
            return response.status, parsed
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        try:
            parsed = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            parsed = {"detail": raw}
        return exc.code, parsed


def _stop(proc: subprocess.Popen, recorded_pid: int | None = None) -> None:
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
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(recorded_pid)],
            capture_output=True,
            check=False,
        )
    if proc.stderr is not None:
        proc.stderr.read()
    if proc.stdout is not None:
        proc.stdout.read()


def test_current_api_on_a_private_port() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        local = Path(tmp)
        port = _free_port()
        env = os.environ.copy()
        env["LOCALAPPDATA"] = str(local)
        env["SMIT_PORT"] = str(port)
        env["PYTHONPATH"] = str(ROOT)
        kwargs: dict = {}
        if os.name == "nt":
            kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
        proc = subprocess.Popen(
            [sys.executable, "-m", "backend.serve"],
            cwd=str(ROOT),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            **kwargs,
        )
        parent = None
        v1_root = None
        recorded_pid: int | None = None
        try:
            info = _wait_for_runtime(local)
            recorded_pid = int(info["pid"])
            assert info["port"] == port
            assert port != 18080
            token = info["token"]

            status, health = _request(port, "/api/health", None)
            assert status == 200 and health["status"] == "ok", health
            assert health.get("phase") == 6, health
            assert health.get("app") == "ShowMediaIntakeTool"

            status, recent = _request(port, "/api/recent-shows", token)
            assert status == 200 and isinstance(recent, list), recent

            parent = Path(tempfile.mkdtemp())
            status, created = _request(
                port,
                "/api/shows/create",
                token,
                method="POST",
                body={
                    "parent_path": str(parent),
                    "show_name": "TestShow",
                    "show_date": "2026-06-15",
                },
            )
            assert status == 200, created
            show_path = created["path"]

            quoted = urllib.parse.quote(show_path)
            status, loaded = _request(port, f"/api/shows/load?path={quoted}", token)
            assert status == 200 and loaded["show_name"] == "TestShow", loaded

            status, dash = _request(port, f"/api/shows/dashboard?path={quoted}", token)
            assert status == 200 and "screens" in dash, dash

            status, log = _request(port, f"/api/shows/delivery-log?path={quoted}", token)
            assert status == 200 and log["lines"] == [], log

            cfg = json.loads(Path(show_path, "show_config.json").read_text(encoding="utf-8"))
            cfg["screens"] = []
            Path(show_path, "show_config.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")
            status, empty_dash = _request(port, f"/api/shows/dashboard?path={quoted}", token)
            assert status == 200 and empty_dash["screens"] == {}, empty_dash

            status, cfg = _request(port, f"/api/shows/config?path={quoted}", token)
            assert status == 200 and cfg["show_name"] == "TestShow", cfg

            cfg["operator"]["name"] = "Test Operator"
            status, saved = _request(
                port,
                "/api/shows/config",
                token,
                method="PUT",
                body={"path": show_path, "config": cfg},
            )
            assert status == 200, saved

            v1_root = Path(tempfile.mkdtemp())
            folder = Path(show_path).name
            shutil.copytree(parent / folder, v1_root / "v1show")
            v1_cfg = v1_root / "v1show" / "show_config.json"
            data = json.loads(v1_cfg.read_text(encoding="utf-8"))
            data.pop("schema_version", None)
            data.pop("preset", None)
            v1_cfg.write_text(json.dumps(data, indent=2), encoding="utf-8")

            v1_path = str(v1_root / "v1show")
            status, _body = _request(
                port,
                f"/api/shows/load?path={urllib.parse.quote(v1_path)}",
                token,
            )
            assert status == 409

            status, mig = _request(
                port,
                f"/api/shows/migrate?path={urllib.parse.quote(v1_path)}",
                token,
                method="POST",
            )
            assert status == 200 and Path(mig["backup_path"]).exists(), mig
        finally:
            _stop(proc, recorded_pid)
            if parent is not None:
                shutil.rmtree(parent, ignore_errors=True)
            if v1_root is not None:
                shutil.rmtree(v1_root, ignore_errors=True)
    print("PASS  current API smoke (phase 6, token, create, config, migrate)")


def test_custom_folder_name() -> None:
    from modules.config import ConfigError, load_config
    from modules.setup import create_new_show

    parent = Path(tempfile.mkdtemp())
    root = create_new_show(parent, "Demo Show", "2026-12-21", "My Custom Folder")
    assert root == parent / "My Custom Folder", root
    assert load_config(root).show_name == "Demo Show"
    auto = create_new_show(parent, "Demo Show", "2026-12-21")
    assert auto == parent / "Demo Show_2026-12-21", auto
    blank = create_new_show(parent, "Other Show", "2026-12-21", "   ")
    assert blank == parent / "Other Show_2026-12-21", blank
    for bad in ("../evil", "a/b", "foo:bar", "a" + chr(92) + "b", "ends."):
        try:
            create_new_show(parent, "Demo Show", "2026-12-21", bad)
        except ConfigError:
            pass
        else:
            raise AssertionError(f"folder name {bad!r} should be rejected")
    assert not (parent.parent / "evil").exists()
    print("PASS  custom folder name on create, unsafe folder names refused")


def main() -> int:
    try:
        test_current_api_on_a_private_port()
        test_custom_folder_name()
    except Exception as exc:  # noqa: BLE001
        print(f"FAIL  test_current_api_on_a_private_port: {exc}")
        return 1
    print("\nAll API tests passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
