"""Per-machine user preferences (preferences.json in the user data folder).

Stores the contact details that new shows are pre-filled with:
company_name, operator_name, and operator_email. The file lives next to
.recent_shows.json under %LOCALAPPDATA%\\ShowMediaIntakeTool\\ on Windows.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from modules.paths import get_user_data_root

_FILENAME = "preferences.json"
PREF_KEYS = ("company_name", "operator_name", "operator_email")
MAX_PREF_LENGTH = 200

_LOGGER = logging.getLogger("smit.config")


def preferences_path() -> Path:
    """Return the preferences.json path inside the user data folder."""
    return get_user_data_root() / _FILENAME


def _clean(value: object) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())[:MAX_PREF_LENGTH]


def empty_preferences() -> dict[str, str]:
    return {key: "" for key in PREF_KEYS}


def load_preferences() -> dict[str, str]:
    """Return saved preferences. Missing or unreadable files give empty values."""
    prefs = empty_preferences()
    try:
        file = preferences_path()
    except OSError:
        return prefs
    if not file.is_file():
        return prefs
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        _LOGGER.warning("Could not read user preferences: %s", file)
        return prefs
    if not isinstance(data, dict):
        return prefs
    for key in PREF_KEYS:
        prefs[key] = _clean(data.get(key))
    return prefs


def save_preferences(values: dict) -> dict[str, str]:
    """Write the known preference keys and return what was saved."""
    prefs = empty_preferences()
    for key in PREF_KEYS:
        prefs[key] = _clean(values.get(key))
    from modules.fsutil import atomic_write_text

    atomic_write_text(preferences_path(), json.dumps(prefs, indent=2, ensure_ascii=False))
    return prefs


def apply_preferences_to_new_show(config_path: Path) -> None:
    """Pre-fill operator contact fields in a new show from saved preferences."""
    prefs = load_preferences()
    if not any(prefs.values()):
        return
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return
    operator = data.get("operator")
    if not isinstance(operator, dict):
        operator = {}
        data["operator"] = operator
    mapping = {
        "company_name": prefs["company_name"],
        "name": prefs["operator_name"],
        "email": prefs["operator_email"],
    }
    for field, value in mapping.items():
        if value:
            operator[field] = value
    from modules.fsutil import atomic_write_text

    atomic_write_text(config_path, json.dumps(data, indent=2, ensure_ascii=False))
