"""Tests for new-show folder naming (YYYYMMDD_ShowName default + custom names)."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.routes.shows import ShowFolderNameBody, check_show_folder_name
from modules.config import ConfigError
from modules.setup import (
    MAX_SHOW_FOLDER_NAME_LENGTH,
    ShowFolderNameError,
    create_new_show,
    default_show_folder_name,
    resolve_show_folder_name,
    validate_show_folder_name,
)


def _refused(name: str) -> str:
    try:
        validate_show_folder_name(name)
    except ShowFolderNameError as exc:
        return str(exc)
    raise AssertionError(f"{name!r} should have been refused")


def test_default_is_date_first() -> None:
    assert default_show_folder_name("VMTestShow", "2026-12-18") == "20261218_VMTestShow"
    assert default_show_folder_name("  Gala  ", "2027-01-05") == "20270105_Gala"
    assert resolve_show_folder_name("Gala", "2027-01-05") == "20270105_Gala"
    print("PASS  default folder name is YYYYMMDD_ShowName")


def test_default_still_checks_name_and_date() -> None:
    for name, day in (("Bad Name", "2026-12-18"), ("", "2026-12-18"), ("Gala", "2026-13-40")):
        try:
            default_show_folder_name(name, day)
        except ConfigError:
            continue
        raise AssertionError((name, day))
    try:
        resolve_show_folder_name("Bad/Name", "2026-12-18", "Fine Folder")
    except ConfigError:
        pass
    else:
        raise AssertionError("show name must be checked even with a custom folder name")
    print("PASS  show name and date are still checked")


def test_custom_names_allowed() -> None:
    for name in ("Gala 2026", "20261218_Gala", "Gala (Rehearsal) & Show", "v1.2-final", "A"):
        assert validate_show_folder_name(name) == name
    assert validate_show_folder_name("x" * MAX_SHOW_FOLDER_NAME_LENGTH)
    print("PASS  custom folder names with spaces, dots and brackets are allowed")


def test_bad_names_refused_in_plain_english() -> None:
    cases = {
        "": "empty",
        "   ": "empty",
        "..": "'..'",
        "..\\evil": "/ or",
        "../evil": "/ or",
        "a/b": "/ or",
        "a\\b": "/ or",
        "Gala..Show": "'..'",
        "bad:name": ":",
        "what?": "?",
        'say"hi"': '"',
        "a<b>": "<",
        "pipe|name": "|",
        "star*": "*",
        " lead": "start or end",
        "trail ": "start or end",
        ".hidden": "start or end",
        "trail.": "start or end",
        "tab\tname": "control characters",
        "line\nbreak": "control characters",
        "CON": "reserves",
        "con": "reserves",
        "Nul.txt": "reserves",
        "COM1": "reserves",
        "lpt9": "reserves",
        "x" * (MAX_SHOW_FOLDER_NAME_LENGTH + 1): "too long",
    }
    for name, expected in cases.items():
        message = _refused(name)
        assert expected in message, (name, message)
    # Names that only look like device names are fine.
    for ok in ("CONCERT", "COM10", "LPT0", "Console"):
        assert validate_show_folder_name(ok) == ok
    print("PASS  bad folder names refused with plain-English reasons")


def test_create_uses_default_and_custom_names() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        parent = Path(tmp)
        default_root = create_new_show(parent, "VMTestShow", "2026-12-18")
        assert default_root.name == "20261218_VMTestShow"
        cfg = json.loads((default_root / "show_config.json").read_text(encoding="utf-8"))
        assert cfg["show_name"] == "VMTestShow" and cfg["show_date"] == "2026-12-18"
        assert (default_root / "Media" / "_REVIEW").is_dir()

        custom_root = create_new_show(parent, "VMTestShow", "2026-12-18", folder_name="My Show")
        assert custom_root == parent / "My Show"
        assert json.loads((custom_root / "show_config.json").read_text(encoding="utf-8"))[
            "show_name"
        ] == "VMTestShow"

        try:
            create_new_show(parent, "VMTestShow", "2026-12-18", folder_name="My Show")
        except ConfigError as exc:
            assert "already exists" in str(exc)
        else:
            raise AssertionError("duplicate folder should be refused")

        for bad in ("..\\escape", "../escape", "AUX", "bad|name"):
            try:
                create_new_show(parent, "VMTestShow", "2026-12-18", folder_name=bad)
            except ShowFolderNameError:
                continue
            raise AssertionError(bad)
        assert not (parent.parent / "escape").exists()
        assert sorted(p.name for p in parent.iterdir()) == ["20261218_VMTestShow", "My Show"]
    print("PASS  create_new_show uses YYYYMMDD_ShowName or a validated custom name")


def test_folder_name_endpoint() -> None:
    ok = check_show_folder_name(ShowFolderNameBody(show_name="Gala", show_date="2026-12-18"))
    assert ok.valid and ok.default_folder_name == "20261218_Gala" and ok.folder_name == ok.default_folder_name

    custom = check_show_folder_name(
        ShowFolderNameBody(show_name="Gala", show_date="2026-12-18", folder_name="Gala Night")
    )
    assert custom.valid and custom.folder_name == "Gala Night" and custom.default_folder_name == "20261218_Gala"

    bad = check_show_folder_name(
        ShowFolderNameBody(show_name="Gala", show_date="2026-12-18", folder_name="a/b")
    )
    assert not bad.valid and bad.field == "folder_name" and bad.error, bad

    no_name = check_show_folder_name(ShowFolderNameBody(show_name="", show_date="2026-12-18"))
    assert not no_name.valid and no_name.field == "show_name" and no_name.default_folder_name is None

    bad_date = check_show_folder_name(ShowFolderNameBody(show_name="Gala", show_date="nope"))
    assert not bad_date.valid and bad_date.field == "show_date", bad_date
    print("PASS  /api/shows/folder-name reports defaults and plain-English errors")


def main() -> int:
    tests = [
        test_default_is_date_first,
        test_default_still_checks_name_and_date,
        test_custom_names_allowed,
        test_bad_names_refused_in_plain_english,
        test_create_uses_default_and_custom_names,
        test_folder_name_endpoint,
    ]
    failures = 0
    for test in tests:
        try:
            test()
        except Exception as exc:  # noqa: BLE001
            failures += 1
            print(f"FAIL  {test.__name__}: {exc!r}")
    if failures:
        print(f"\n{failures} test(s) failed.")
        return 1
    print("\nAll show folder name tests passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
