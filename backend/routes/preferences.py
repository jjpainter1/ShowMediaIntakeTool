"""Per-machine user preferences (contact defaults for new shows)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from modules.user_prefs import MAX_PREF_LENGTH, load_preferences, save_preferences

router = APIRouter(prefix="/preferences", tags=["preferences"])


class PreferencesBody(BaseModel):
    company_name: str = Field(default="", max_length=MAX_PREF_LENGTH)
    operator_name: str = Field(default="", max_length=MAX_PREF_LENGTH)
    operator_email: str = Field(default="", max_length=MAX_PREF_LENGTH)


@router.get("")
def get_preferences() -> dict:
    """Return the saved contact defaults (empty strings when none are saved)."""
    return load_preferences()


@router.put("")
def put_preferences(body: PreferencesBody) -> dict:
    """Save the contact defaults used to pre-fill new shows."""
    try:
        return save_preferences(body.model_dump())
    except OSError as exc:
        raise HTTPException(
            status_code=500,
            detail="Could not save preferences. Check that the user settings folder is writable.",
        ) from exc
