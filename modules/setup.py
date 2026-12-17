"""Show setup, folder reconciliation, and config retry loop."""

import json
import os
import re
import subprocess
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from modules.config import (
    ShowConfig,
    ConfigError,
    ConfigNotFoundError,
    ConfigInvalidError,
    FILENAME_SAFE,
    load_config,
    create_starter_config,
    validate_config,
)
from modules.console_ui import (
    print_header,
    print_success,
    print_warning,
    print_error,
    print_path,
    print_blank,
    prompt_yes_no,
)

# Folders inside Media/ that are always valid and never stale
_MANAGED_FOLDERS  = {"_LOGS", "_REVIEW", "_REFERENCE", "_INCOMING"}
# Special on-demand content folders that are valid even if not in config
_SPECIAL_PREFIXES = ("SCRwide", "SCRall", "AUD")


# ---------------------------------------------------------------------------
# Editor helpers
# ---------------------------------------------------------------------------

def find_notepad_pp() -> Path | None:
    """Return the Notepad++ executable path if installed, else None."""
    npp = Path("C:/Program Files/Notepad++/notepad++.exe")
    return npp if npp.exists() else None


def open_in_explorer(path: Path) -> bool:
    """Open a folder in File Explorer, or reveal a file with /select."""
    try:
        resolved = path.resolve()
    except OSError:
        return False

    if not resolved.exists():
        return False

    try:
        if resolved.is_dir():
            os.startfile(str(resolved))
            return True
        subprocess.Popen(["explorer", "/select,", str(resolved)])
        return True
    except OSError:
        return False


def open_with_default_app(file_path: Path) -> bool:
    """Open a file with the OS-registered default application (e.g. Word for .docx)."""
    if not file_path.is_file():
        return False
    try:
        os.startfile(str(file_path.resolve()))
        return True
    except OSError:
        return False


def open_in_editor(file_path: Path) -> bool:
    """Open file_path in Notepad++ (non-blocking) or fall back to os.startfile.

    Always prints the file path to console. Returns True if the open call
    succeeded (does not mean the file was actually edited).
    """
    print_blank()
    print("  Config file location:")
    print_path(str(file_path))
    print_blank()

    npp = find_notepad_pp()
    if npp:
        try:
            subprocess.Popen([str(npp), str(file_path)])
            return True
        except OSError:
            pass  # fall through to os.startfile

    try:
        os.startfile(str(file_path))
        return True
    except OSError as exc:
        print_warning(f"Could not open editor automatically: {exc}")
        print_warning("Please open the file manually using the path shown above.")
        return False


# ---------------------------------------------------------------------------
# Setup mode
# ---------------------------------------------------------------------------

MAX_SHOW_FOLDER_NAME_LENGTH = 120

# Characters Windows refuses in a file or folder name (/ and \ are checked separately).
_WINDOWS_ILLEGAL_CHARS = '<>:"|?*'
_RESERVED_DEVICE_NAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)


class ShowFolderNameError(ConfigError):
    """The requested show folder name is not safe to create."""


def _validated_show_name(show_name: str) -> str:
    name = show_name.strip()
    if not name:
        raise ConfigError("Show name is required.")
    if not FILENAME_SAFE.match(name):
        raise ConfigError(
            f"Show name '{name}' contains invalid characters. "
            "Only letters, digits, hyphens, and underscores are allowed."
        )
    return name


def _validated_show_date(show_date: str) -> date:
    try:
        return date.fromisoformat(show_date)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"Invalid show date: '{show_date}'") from exc


def default_show_folder_name(show_name: str, show_date: str) -> str:
    """Default on-disk folder name: YYYYMMDD_ShowName, so folders sort by date."""
    name = _validated_show_name(show_name)
    parsed = _validated_show_date(show_date)
    return f"{parsed.strftime('%Y%m%d')}_{name}"


def show_folder_name(show_name: str, show_date: str) -> str:
    """Backward-compatible alias for :func:`default_show_folder_name`."""
    return default_show_folder_name(show_name, show_date)


def validate_show_folder_name(folder_name: str) -> str:
    """Return folder_name if it is safe to create as a single folder, else raise.

    The same rules apply on every OS so a show folder made on Linux still opens
    on a Windows media server. Errors are plain English for the operator.
    """
    if folder_name is None or not str(folder_name).strip():
        raise ShowFolderNameError("Folder name can't be empty.")
    name = str(folder_name)
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in name):
        raise ShowFolderNameError(
            "Folder name can't contain control characters such as tabs or line breaks."
        )
    if "/" in name or "\\" in name:
        raise ShowFolderNameError(
            "Folder name can't contain / or \\. Enter a single folder name, not a path."
        )
    if ".." in name:
        raise ShowFolderNameError("Folder name can't contain '..'.")
    bad = sorted({ch for ch in name if ch in _WINDOWS_ILLEGAL_CHARS})
    if bad:
        raise ShowFolderNameError(
            "Folder name can't contain these characters: " + " ".join(bad)
        )
    if name != name.strip(" ."):
        raise ShowFolderNameError("Folder name can't start or end with a space or a dot.")
    stem = name.split(".", 1)[0].strip().upper()
    if stem in _RESERVED_DEVICE_NAMES:
        raise ShowFolderNameError(
            f"'{name}' can't be used because Windows reserves the name {stem} for devices."
        )
    if len(name) > MAX_SHOW_FOLDER_NAME_LENGTH:
        raise ShowFolderNameError(
            f"Folder name is too long ({len(name)} characters). "
            f"Keep it to {MAX_SHOW_FOLDER_NAME_LENGTH} characters or fewer."
        )
    return name


def resolve_show_folder_name(
    show_name: str, show_date: str, folder_name: str | None = None
) -> str:
    """Folder name to create: the operator's custom name, or YYYYMMDD_ShowName.

    Show name and date are always checked, even when a custom folder name is
    given, because they still go into show_config.json.
    """
    default = default_show_folder_name(show_name, show_date)
    if folder_name is None:
        return default
    return validate_show_folder_name(folder_name)


def _finalize_starter_config(config_path: Path, show_name: str, show_date: str) -> None:
    """Replace template placeholders so the starter config passes validation."""
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return

    data["show_name"] = show_name.strip()
    data["show_date"] = show_date

    for screen in data.get("screens", []):
        if isinstance(screen, dict):
            if str(screen.get("name", "")).startswith("REPLACE"):
                screen["name"] = ""
            res = str(screen.get("resolution", "") or "")
            if res.startswith("REPLACE") or (res and not re.fullmatch(r"\d+x\d+", res)):
                screen["resolution"] = ""

    from modules.fsutil import atomic_write_text

    atomic_write_text(
        config_path,
        json.dumps(data, indent=2, ensure_ascii=False),
    )


def create_new_show(
    parent_path: Path,
    show_name: str,
    show_date: str,
    folder_name: str | None = None,
) -> Path:
    """Create a new show folder with Media skeleton and starter config.

    folder_name defaults to YYYYMMDD_ShowName; a custom name is validated by
    :func:`validate_show_folder_name` first.
    """
    if not parent_path.is_dir():
        raise ConfigError(f"Parent folder not found: {parent_path}")

    resolved_name = resolve_show_folder_name(show_name, show_date, folder_name)
    show_root = parent_path / resolved_name
    try:
        if show_root.resolve().parent != parent_path.resolve():
            raise ShowFolderNameError(
                "Folder name must create a folder directly inside the parent folder."
            )
    except OSError as exc:
        raise ShowFolderNameError(f"Folder name '{resolved_name}' is not a valid folder name.") from exc
    if show_root.exists():
        raise ConfigError(
            f"A show folder with this name already exists at: {show_root}"
        )

    for subdir in ("Media", "Media/_LOGS", "Media/_REVIEW", "Media/_REFERENCE", "Media/_INCOMING"):
        (show_root / subdir).mkdir(parents=True)

    config_path = create_starter_config(show_root)
    _finalize_starter_config(config_path, show_name, show_date)
    try:
        validate_config(json.loads(config_path.read_text(encoding="utf-8")))
    except ConfigInvalidError as exc:
        raise ConfigError(str(exc)) from exc
    return show_root


def setup_new_show(show_root: Path) -> bool:
    """Run first-time setup for a new show project root.

    Creates the Media folder skeleton and starter config, then opens the
    config in an editor so the operator can fill it in.

    Returns True if the starter config was created (caller should then
    load and validate), False if the operator declined.
    """
    if not show_root.exists() or not show_root.is_dir():
        print_error(f"Show root does not exist or is not a folder: {show_root}")
        return False

    print_blank()
    print_warning("No show_config.json found in this folder.")
    if not prompt_yes_no("Create a starter config here?", default="N"):
        return False

    # Create base Media structure (no screen folders yet — those come from config)
    for subdir in ("Media", "Media/_LOGS", "Media/_REVIEW", "Media/_REFERENCE", "Media/_INCOMING"):
        (show_root / subdir).mkdir(parents=True, exist_ok=True)

    config_path = create_starter_config(show_root)
    print_success("Starter config created.")

    open_in_editor(config_path)
    input("  Edit and save the config, then press Enter to continue...")
    print_blank()

    return True


# ---------------------------------------------------------------------------
# Folder reconciliation
# ---------------------------------------------------------------------------

def ensure_media_structure(show_root: Path, config: ShowConfig) -> list[str]:
    """Create any missing Media subfolders. Returns a list of created folder names."""
    created: list[str] = []

    base_dirs = [
        show_root / "Media",
        show_root / "Media" / "_LOGS",
        show_root / "Media" / "_REVIEW",
        show_root / "Media" / "_INCOMING",
        show_root / "Media" / "_REFERENCE",
    ]
    for d in base_dirs:
        if not d.exists():
            d.mkdir(parents=True, exist_ok=True)
            created.append(d.name)

    for screen in config.screens:
        screen_dir = show_root / "Media" / screen.id
        if not screen_dir.exists():
            screen_dir.mkdir(parents=True, exist_ok=True)
            created.append(screen.id)

    return created


@dataclass
class StaleFolder:
    """A Media subfolder not accounted for by the current config."""
    name:       str
    path:       Path
    file_count: int


def detect_stale_folders(show_root: Path, config: ShowConfig) -> list[StaleFolder]:
    """Return Media subfolders that are not managed, not in config, and not special prefixes."""
    media_dir = show_root / "Media"
    if not media_dir.exists():
        return []

    config_screen_ids = {s.id for s in config.screens}
    stale: list[StaleFolder] = []

    for entry in sorted(media_dir.iterdir()):
        if not entry.is_dir():
            continue
        name = entry.name
        if name in _MANAGED_FOLDERS:
            continue
        if name in config_screen_ids:
            continue
        if any(name == sp or name.startswith(sp + "-") for sp in _SPECIAL_PREFIXES):
            continue
        file_count = sum(1 for f in entry.rglob("*") if f.is_file())
        stale.append(StaleFolder(name=name, path=entry, file_count=file_count))

    return stale


# ---------------------------------------------------------------------------
# Config load with retry loop
# ---------------------------------------------------------------------------

def load_config_with_retry(show_root: Path) -> ShowConfig | None:
    """Attempt to load and validate the show config, retrying after editor on failure.

    Returns the validated ShowConfig, or None if the user aborts with Ctrl+C.
    Loops until the config is valid.
    """
    config_path = show_root / "show_config.json"

    while True:
        try:
            return load_config(show_root)
        except ConfigNotFoundError:
            print_error("show_config.json not found. Run setup first.")
            return None
        except ConfigInvalidError as exc:
            print_blank()
            print_error(f"Config validation failed: {exc}")
            print_blank()
            try:
                input("  Fix the error, save, then press Enter to retry (Ctrl+C to abort)...")
            except KeyboardInterrupt:
                print_blank()
                return None
            except EOFError:
                print_blank()
                print_error(
                    "Input ended before the config was fixed. "
                    "Edit show_config.json, then start the tool again."
                )
                raise SystemExit(1)
            open_in_editor(config_path)
            print_blank()
        except ConfigError as exc:
            print_error(f"Config error: {exc}")
            return None
