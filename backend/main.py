"""FastAPI sidecar for Show Media Intake Tool v2."""

from __future__ import annotations

import sys
from pathlib import Path

# Project root on path so `modules` imports work when running uvicorn.
_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.auth import ALLOWED_ORIGINS, TokenMiddleware
from backend.instance import instance
from backend.routes import (
    codecs,
    health,
    intake,
    preferences,
    presets,
    shows,
    spec,
    system,
    test_patterns,
    delivery_kit,
)
from backend.runtime import new_instance_id, read_app_version

app = FastAPI(
    title="Show Media Intake Tool API",
    version="2.0.0",
    description="Python backend for the Tauri desktop app.",
)

# Token middleware is added first so CORS stays outermost and 401 responses
# still carry the allow-origin headers the webview needs.
app.add_middleware(TokenMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=sorted(ALLOWED_ORIGINS),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router, prefix="/api")
app.include_router(shows.router, prefix="/api")
app.include_router(intake.router, prefix="/api")
app.include_router(presets.router, prefix="/api")
app.include_router(preferences.router, prefix="/api")
app.include_router(codecs.router, prefix="/api")
app.include_router(spec.router, prefix="/api")
app.include_router(system.router, prefix="/api")
app.include_router(test_patterns.router, prefix="/api")
app.include_router(delivery_kit.router, prefix="/api")


@app.on_event("startup")
def _ensure_user_data() -> None:
    from modules.logsetup import configure_logging
    from modules.paths import get_user_data_root

    try:
        get_user_data_root()
    except OSError:
        pass
    configure_logging()
    if not instance.instance_id:
        instance.instance_id = new_instance_id()
    if not instance.app_version:
        instance.app_version = read_app_version()
