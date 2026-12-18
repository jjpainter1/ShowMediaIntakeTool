"""Test pattern settings check. Python owns the rules; nothing is written."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from modules.logsetup import unexpected_error_message
from modules.test_patterns import check

router = APIRouter(prefix="/test-patterns", tags=["test-patterns"])
_log = logging.getLogger("smit.testpatterns")


class CheckBody(BaseModel):
    """The editor's current, possibly unsaved values.

    Fields are untyped on purpose: bad values get the plain-English messages
    from modules.test_patterns instead of a generic request error.
    """

    show_name: Any = ""
    screens: Any = None
    test_patterns: Any = None


@router.post("/check")
def check_test_patterns(body: CheckBody) -> dict:
    """Validate and resolve test pattern settings for each screen. No disk writes."""
    try:
        return check(
            {
                "show_name": body.show_name,
                "screens": [] if body.screens is None else body.screens,
                "test_patterns": body.test_patterns,
            }
        )
    except Exception as exc:
        _log.exception("Test pattern check failed")
        raise HTTPException(
            status_code=400,
            detail=unexpected_error_message("checking the test pattern settings"),
        ) from exc
