"""Runtime file, port choice, and listener classification.

The GUI and the launcher treat runtime.json as a hint. They still check
/api/health and that the recorded PID is alive before trusting it.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import socket
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from backend.instance import APP_ID
from modules.fsutil import atomic_write_text
from modules.paths import get_user_data_root

RUNTIME_NAME = "runtime.json"
LOCK_NAME = "backend.lock"


def version_path() -> Path:
    return Path(__file__).resolve().parent.parent / "version.json"


def read_app_version() -> str:
    try:
        data = json.loads(version_path().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeError):
        return ""
    if not isinstance(data, dict):
        return ""
    return str(data.get("app_version") or "")


def preferred_port() -> int:
    override = os.environ.get("SMIT_PORT", "").strip()
    if override:
        return int(override)
    try:
        data = json.loads(version_path().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeError, ValueError):
        return 18080
    if isinstance(data, dict) and data.get("backend_port") is not None:
        return int(data["backend_port"])
    return 18080


def runtime_path() -> Path:
    return get_user_data_root() / RUNTIME_NAME


def install_root() -> Path:
    return Path(__file__).resolve().parent.parent


def pid_alive(pid: int) -> bool:
    """True when pid is still a running process.

    On Windows, signal 0 is CTRL_C_EVENT. os.kill(pid, 0) sends Ctrl+C to
    that console group (and, for a process that is not its own group, to
    the caller). Ask the process handle instead.
    """
    if pid <= 0:
        return False
    if os.name == "nt":
        return _pid_alive_windows(pid)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _pid_alive_windows(pid: int) -> bool:
    import ctypes
    from ctypes import wintypes

    process_query = 0x1000
    still_active = 259
    error_access_denied = 5
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel.GetExitCodeProcess.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL

    handle = kernel.OpenProcess(process_query, False, pid)
    if not handle:
        return ctypes.get_last_error() == error_access_denied
    try:
        code = wintypes.DWORD()
        if not kernel.GetExitCodeProcess(handle, ctypes.byref(code)):
            return False
        return code.value == still_active
    finally:
        kernel.CloseHandle(handle)


def write_runtime(info: dict) -> None:
    atomic_write_text(runtime_path(), json.dumps(info, indent=2) + "\n")


def read_runtime() -> dict | None:
    path = runtime_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeError):
        return None
    return data if isinstance(data, dict) else None


def delete_runtime_if_match(instance_id: str) -> None:
    current = read_runtime()
    if not current or current.get("instance_id") != instance_id:
        return
    try:
        runtime_path().unlink()
    except OSError:
        pass


def new_instance_id() -> str:
    return uuid.uuid4().hex


def tokens_match(expected: str, provided: str) -> bool:
    """Compare tokens without leaking the secret through an early exit on length."""
    if not expected:
        return False
    left = hashlib.sha256(expected.encode("utf-8")).digest()
    right = hashlib.sha256((provided or "").encode("utf-8")).digest()
    return hmac.compare_digest(left, right)


def classify_listener(health: object) -> str:
    """ours, older, or foreign. Never a reason to kill the listener."""
    if not isinstance(health, dict):
        return "foreign"
    if health.get("app") == APP_ID:
        return "ours"
    if "app" not in health and health.get("api_features"):
        return "older"
    return "foreign"


def runtime_is_stale(data: dict | None, health: object) -> bool:
    """True when the file must be ignored (dead PID, or health is not this instance)."""
    if not isinstance(data, dict):
        return True
    try:
        pid = int(data.get("pid") or 0)
    except (TypeError, ValueError):
        return True
    if not pid_alive(pid):
        return True
    if not isinstance(health, dict):
        return True
    if health.get("app") != APP_ID:
        return True
    if not data.get("instance_id") or health.get("instance_id") != data.get("instance_id"):
        return True
    return False


def _exclusive(sock: socket.socket) -> None:
    if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)  # type: ignore[attr-defined]
        return
    # Leave SO_REUSEADDR off so another process cannot share this port.
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 0)


def choose_listen_socket(preferred: int, host: str = "127.0.0.1") -> socket.socket:
    """Bind the preferred port, or a free one if that port is already taken.

    The caller owns the socket. This never closes a socket it did not create,
    and it never signals the process that already holds the preferred port.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    _exclusive(sock)
    try:
        sock.bind((host, preferred))
    except OSError:
        sock.close()
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        _exclusive(sock)
        sock.bind((host, 0))
    sock.listen(128)
    return sock


def probe_health(port: int, timeout: float = 0.4) -> dict | None:
    url = f"http://127.0.0.1:{port}/api/health"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except (OSError, urllib.error.URLError, json.JSONDecodeError, UnicodeError, TimeoutError):
        return None
    return data if isinstance(data, dict) else None
