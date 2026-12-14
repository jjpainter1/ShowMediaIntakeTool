"""Production backend entry point: ``python -m backend.serve``.

Picks 127.0.0.1 and the preferred port, or a free port if that one is taken.
Never kills the process that already owns the preferred port. Writes
runtime.json once the socket is bound, and removes it on a clean shutdown
only when it still names this instance.
"""

from __future__ import annotations

import datetime
import logging
import os
import secrets
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from backend.instance import APP_ID, instance  # noqa: E402
from backend.runtime import (  # noqa: E402
    LOCK_NAME,
    choose_listen_socket,
    classify_listener,
    delete_runtime_if_match,
    install_root,
    new_instance_id,
    preferred_port,
    probe_health,
    read_app_version,
    write_runtime,
)
from modules.logsetup import configure_logging  # noqa: E402
from modules.paths import get_user_data_root  # noqa: E402

logger = logging.getLogger("smit.serve")


def _acquire_backend_lock():
    """Return the lock handle, or None when another backend already holds it."""
    root = get_user_data_root()
    path = root / LOCK_NAME
    handle = path.open("a+b")
    try:
        if os.name == "nt":
            import msvcrt

            handle.seek(0)
            if handle.read(1) == b"":
                handle.write(b"\0")
                handle.flush()
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return None
    return handle


def _release_backend_lock(handle) -> None:
    if handle is None:
        return
    try:
        if os.name == "nt":
            import msvcrt

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass
    finally:
        handle.close()


def main() -> int:
    configure_logging()
    try:
        get_user_data_root()
    except OSError:
        print("Can't find a place to write the backend runtime file.", file=sys.stderr)
        return 1

    lock = _acquire_backend_lock()
    if lock is None:
        print("Show Media Intake Tool's backend is already running.", file=sys.stderr)
        logger.info("Backend already running; this process is exiting.")
        return 3

    wanted = preferred_port()
    try:
        sock = choose_listen_socket(wanted)
    except OSError:
        logger.exception("Could not bind a local port")
        _release_backend_lock(lock)
        print(
            "Show Media Intake Tool couldn't start its backend. "
            "Details are in the log.",
            file=sys.stderr,
        )
        return 1

    port = int(sock.getsockname()[1])
    if port != wanted:
        kind = classify_listener(probe_health(wanted))
        logger.warning(
            "Preferred port %s is already in use (%s). Leaving that process alone and listening on %s.",
            wanted,
            kind,
            port,
        )

    instance.instance_id = new_instance_id()
    instance.token = secrets.token_urlsafe(32)
    instance.auth_required = True
    instance.app_version = read_app_version()
    info = {
        "app": APP_ID,
        "app_version": instance.app_version,
        "instance_id": instance.instance_id,
        # This process, not the venv launcher that may have spawned it.
        "pid": os.getpid(),
        "started_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "port": port,
        "token": instance.token,
        "install_root": str(install_root()),
    }
    try:
        write_runtime(info)
    except OSError:
        logger.exception("Could not write runtime.json")
        sock.close()
        _release_backend_lock(lock)
        return 1

    import uvicorn

    config = uvicorn.Config(
        "backend.main:app",
        host="127.0.0.1",
        port=port,
        log_level="info",
        access_log=False,
    )
    server = uvicorn.Server(config)
    try:
        server.run(sockets=[sock])
    finally:
        delete_runtime_if_match(instance.instance_id)
        _release_backend_lock(lock)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
