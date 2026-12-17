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
            assert Path(show_path).name == "20260615_TestShow", show_path

            status, folder = _request(
                port,
                "/api/shows/folder-name",
                token,
                method="POST",
                body={"show_name": "TestShow", "show_date": "2026-06-15"},
            )
            assert status == 200 and folder["default_folder_name"] == "20260615_TestShow", folder
            assert folder["valid"] is True, folder

            status, folder = _request(
                port,
                "/api/shows/folder-name",
                token,
                method="POST",
                body={"show_name": "TestShow", "show_date": "2026-06-15", "folder_name": "CON"},
            )
            assert status == 200 and folder["valid"] is False, folder
            assert folder["field"] == "folder_name" and "reserves" in folder["error"], folder

            status, custom = _request(
                port,
                "/api/shows/create",
                token,
                method="POST",
                body={
                    "parent_path": str(parent),
                    "show_name": "TestShow",
                    "show_date": "2026-06-15",
                    "folder_name": "Custom Show (B)",
                },
            )
            assert status == 200 and Path(custom["path"]).name == "Custom Show (B)", custom

            for bad in ("..\\escape", "a/b", "AUX", "bad:name", " lead"):
                status, refused = _request(
                    port,
                    "/api/shows/create",
                    token,
                    method="POST",
                    body={
                        "parent_path": str(parent),
                        "show_name": "TestShow",
                        "show_date": "2026-06-15",
                        "folder_name": bad,
                    },
                )
                assert status == 400, (bad, status, refused)
                assert "Folder name" in refused["detail"] or "reserves" in refused["detail"], refused
            assert not (parent.parent / "escape").exists()

            quoted_show = urllib.parse.quote(show_path)
            status, spec = _request(port, f"/api/spec/status?path={quoted_show}", token)
            assert status == 200 and spec["exists"] is False, spec
            assert spec["filename"] == "TestShow_DeliverySpec.docx", spec
            assert spec["size_bytes"] is None and spec["modified_at"] is None, spec
            Path(spec["path"]).write_bytes(b"placeholder")
            status, spec = _request(port, f"/api/spec/status?path={quoted_show}", token)
            assert status == 200 and spec["exists"] is True and spec["size_bytes"] == 11, spec
            assert "T" in spec["modified_at"], spec

            status, missing = _request(
                port, f"/api/spec/status?path={urllib.parse.quote(str(parent / 'nope'))}", token
            )
            assert status == 404, missing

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
    print(
        "PASS  current API smoke (phase 6, token, create, folder names, spec status, config, migrate)"
    )


def main() -> int:
    try:
        test_current_api_on_a_private_port()
    except Exception as exc:  # noqa: BLE001
        print(f"FAIL  test_current_api_on_a_private_port: {exc}")
        return 1
    print("\nAll API tests passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
