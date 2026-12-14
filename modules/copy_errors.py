"""Plain-language copy failure sentences. Tracebacks stay in the log."""

from __future__ import annotations

import errno

_IN_USE_WINERRORS = {32, 33}
_NETWORK_WINERRORS = {53, 64, 67, 1231}


def describe_copy_error(exc: BaseException) -> str:
    """Return one sentence an operator can act on. No errno text, no traceback."""
    if isinstance(exc, FileExistsError):
        return "A file with this name appeared after the scan, so nothing was overwritten."

    winerror = getattr(exc, "winerror", None)
    err = getattr(exc, "errno", None)

    if err == errno.ENOSPC or winerror == 112:
        return "There isn't enough free space on the destination drive."
    if winerror in _IN_USE_WINERRORS:
        return "The file is in use by another program."
    if winerror in _NETWORK_WINERRORS:
        return "The network location became unavailable."
    if isinstance(exc, FileNotFoundError) or err == errno.ENOENT:
        return "The source file disappeared (is it still syncing?)."
    if isinstance(exc, PermissionError) or winerror == 5 or err in (errno.EACCES, errno.EPERM):
        return "Windows denied access to the file or folder."
    return f"Unexpected error ({type(exc).__name__}). Details are in the log."
