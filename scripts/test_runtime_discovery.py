"""Runtime file, port choice, token, and single-instance tests (v2.2.2 item E)."""

from __future__ import annotations

import os
import socket
import sys
import tempfile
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


def main() -> int:
    tests = [
        test_runtime_file_round_trip,
        test_stale_runtime_dead_pid_and_wrong_instance,
        test_choose_listen_socket_avoids_a_busy_port,
        test_classify_listener,
        test_token_comparison,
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
