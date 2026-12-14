"""Startup and health endpoints."""

from __future__ import annotations

from fastapi import APIRouter

from backend.instance import APP_ID, instance
from backend.runtime import new_instance_id, read_app_version
from modules.ffprobe_wrapper import check_ffprobe_available
from modules.paths import get_user_data_root

router = APIRouter(tags=["health"])


def ensure_instance() -> None:
    """Give a dev uvicorn process an id. serve.py sets this before listening."""
    if not instance.instance_id:
        instance.instance_id = new_instance_id()
    if not instance.app_version:
        instance.app_version = read_app_version()


@router.get("/health")
def health() -> dict:
    """Return readiness info. Unauthenticated so a launcher can probe it."""
    ensure_instance()
    try:
        user_data = str(get_user_data_root())
    except OSError:
        user_data = ""
    return {
        "status": "ok",
        "phase": 6,
        "api_features": ["pick_delivery_source", "config_editor", "spec_generator"],
        "ffprobe_available": check_ffprobe_available(),
        "user_data_root": user_data,
        "app": APP_ID,
        "app_version": instance.app_version,
        "instance_id": instance.instance_id,
        "auth_required": instance.auth_required,
    }
