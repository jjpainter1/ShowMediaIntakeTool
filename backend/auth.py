"""Per-launch token checks for HTTP and WebSocket.

/api/health stays open so a launcher can ask "is this us?" before it has
the token. Everything else under /api requires X-SMIT-Token when auth is on.
"""

from __future__ import annotations

from fastapi import WebSocket
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from backend.instance import instance
from backend.runtime import tokens_match

ALLOWED_ORIGINS = {
    "http://localhost:1420",
    "http://localhost:5173",
    "http://tauri.localhost",
    "https://tauri.localhost",
    "tauri://localhost",
}

AUTH_MISMATCH_MESSAGE = (
    "The app and its backend no longer match. "
    "Close every Show Media Intake window and open the app again."
)


def _open_path(path: str) -> bool:
    return path == "/api/health" or path.startswith("/api/health/")


class TokenMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        if not instance.auth_required:
            return await call_next(request)
        if request.method == "OPTIONS" or _open_path(request.url.path):
            return await call_next(request)
        provided = request.headers.get("x-smit-token", "")
        if not tokens_match(instance.token, provided):
            return JSONResponse(status_code=401, content={"detail": AUTH_MISMATCH_MESSAGE})
        return await call_next(request)


def websocket_refusal_code(websocket: WebSocket, payload: dict) -> int | None:
    """Return a private close code, or None when the first message may proceed.

    A missing Origin is allowed so local tools can connect. A present Origin
    must be on the same list as CORS. The token travels in the first message,
    not the URL.
    """
    origin = websocket.headers.get("origin")
    if origin and origin not in ALLOWED_ORIGINS:
        return 4403
    if not instance.auth_required:
        return None
    token = payload.get("token")
    if not isinstance(token, str) or not tokens_match(instance.token, token):
        return 4401
    return None
