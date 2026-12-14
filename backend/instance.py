"""Process-wide identity for this backend. Set by backend.serve before it listens."""

from __future__ import annotations

import os

APP_ID = "ShowMediaIntakeTool"


def env_auth_required() -> bool:
    """Dev uvicorn sets SMIT_AUTH=off. Production serve forces auth on."""
    raw = os.environ.get("SMIT_AUTH", "on").strip().lower()
    return raw not in {"off", "0", "false", "no"}


class Instance:
    def __init__(self) -> None:
        self.instance_id = ""
        self.token = ""
        self.auth_required = env_auth_required()
        self.app_version = ""


instance = Instance()
