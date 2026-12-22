"""Show setup, folder reconciliation, and config retry loop."""

import json
import os
import re
import sys
import subprocess
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from modules.config import (
    ShowConfig,
    ConfigError,
    ConfigNotFoundError,
    ConfigInvalidError,
    SHOW_NAME_SAFE,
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
    """Open a folder in the file manager, or reveal a file (Windows /select)."""
    try:
        resolved = path.resolve()
    except OSError:
        return False

    if not resolved.exists():
        return False

    if sys.platform == "win32":
        return _open_in_windows_explorer(resolved)

    target = resolved if resolved.is_dir() else resolved.parent
    try:
        if sys.platform == "darwin":
            subprocess.Popen(["open", str(target)])
        else:
            subprocess.Popen(
                ["xdg-open", str(target)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        return True
    except OSError:
        return False


def _allow_set_foreground() -> None:
    """Let the next window take the foreground on Windows (ASFW_ANY)."""
    try:
        import ctypes

        ctypes.windll.user32.AllowSetForegroundWindow(0xFFFFFFFF)  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001  (foreground is best effort)
        pass


_EXPLORER_FOREGROUND_SCRIPT = r"""
$ErrorActionPreference = 'SilentlyContinue'
Add-Type -Namespace SmitWin -Name Native -MemberDefinition @'
[DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
[DllImport("user32.dll")] public static extern bool BringWindowToTop(IntPtr hWnd);
[DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
[DllImport("user32.dll")] public static extern bool IsIconic(IntPtr hWnd);
[DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
[DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr hWnd, IntPtr after, int x, int y, int cx, int cy, uint flags);
'@
$want = [string]$env:SMIT_EXPLORER_FOLDER
$want = $want.TrimEnd('\', '/').ToLowerInvariant()
for ($i = 0; $i -lt 16; $i++) {
  $shell = New-Object -ComObject Shell.Application
  foreach ($w in @($shell.Windows())) {
    $path = $null
    try { $path = $w.Document.Folder.Self.Path } catch {}
    if (-not $path) { continue }
    if ($path.TrimEnd('\', '/').ToLowerInvariant() -ne $want) { continue }
    $hwnd = [IntPtr][int64]$w.HWND
    if ([SmitWin.Native]::IsIconic($hwnd)) { [void][SmitWin.Native]::ShowWindow($hwnd, 9) }
    [void][SmitWin.Native]::BringWindowToTop($hwnd)
    [void][SmitWin.Native]::SetForegroundWindow($hwnd)
    if ([SmitWin.Native]::GetForegroundWindow() -eq $hwnd) { exit 0 }
    $flags = 0x0001 -bor 0x0002 -bor 0x0040
    [void][SmitWin.Native]::SetWindowPos($hwnd, [IntPtr](-1), 0, 0, 0, 0, $flags)
    [void][SmitWin.Native]::SetWindowPos($hwnd, [IntPtr](-2), 0, 0, 0, 0, $flags)
    if ([SmitWin.Native]::GetForegroundWindow() -eq $hwnd) { exit 0 }
  }
  Start-Sleep -Milliseconds 250
}
exit 1
"""


def _explorer_foreground_command() -> list[str]:
    """PowerShell command that raises the Explorer window named in SMIT_EXPLORER_FOLDER."""
    return [
        "powershell.exe",
        "-NoProfile",
        "-NonInteractive",
        "-ExecutionPolicy",
        "Bypass",
        "-WindowStyle",
        "Hidden",
        "-Command",
        _EXPLORER_FOREGROUND_SCRIPT,
    ]


def _bring_explorer_to_front(folder: Path) -> None:
    """Run the foreground helper in the background with a hard timeout."""
    import os

    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    env = dict(os.environ)
    env["SMIT_EXPLORER_FOLDER"] = str(folder)
    try:
        subprocess.run(
            _explorer_foreground_command(),
            timeout=10,
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags,
            env=env,
        )
    except (OSError, subprocess.TimeoutExpired):
        pass


def _open_in_windows_explorer(resolved: Path) -> bool:
    """Open Explorer and bring its window to the front without blocking."""
    _allow_set_foreground()
    try:
        if resolved.is_dir():
            subprocess.Popen(["explorer.exe", str(resolved)])
            folder = resolved
        else:
            subprocess.Popen(["explorer.exe", "/select,", str(resolved)])
            folder = resolved.parent
    except OSError:
        return False
    try:
        import threading

        threading.Thread(
            target=_bring_explorer_to_front_safe,
            args=(folder,),
            name="smit-explorer-foreground",
            daemon=True,
        ).start()
    except RuntimeError:
        pass
    return True


def _bring_explorer_to_front_safe(folder: Path) -> None:
    try:
        _bring_explorer_to_front(folder)
    except Exception:  # noqa: BLE001  (foreground is best effort)
        pass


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

def show_folder_name(show_name: str, show_date: str) -> str:
    """Build the on-disk folder name: ShowName_YYYY-MM-DD."""
    name = show_name.strip()
    if not name:
        raise ConfigError("Show name is required.")
    if not SHOW_NAME_SAFE.match(name):
        raise ConfigError(
            f"Show name '{name}' contains invalid characters. "
            "Only letters, digits, spaces, hyphens, and underscores are allowed."
        )
    try:
        parsed = date.fromisoformat(show_date)
    except ValueError as exc:
        raise ConfigError(f"Invalid show date: '{show_date}'") from exc
    return f"{name}_{parsed.isoformat()}"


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


_FOLDER_ILLEGAL = set('<>:"|?*')
_WINDOWS_RESERVED = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def folder_name_problem(folder_name: str) -> str | None:
    """Return a plain-language problem for a custom show folder name, or None when it is safe."""
    name = folder_name.strip()
    if not name:
        return "Folder name is required."
    if "/" in name or "\\" in name:
        return "Folder name can't contain / or \\."
    if ".." in name or name == ".":
        return "Folder name can't be . or contain .."
    bad = sorted({ch for ch in name if ch in _FOLDER_ILLEGAL or ord(ch) < 32})
    if bad:
        return "Folder name cannot contain any of these characters: < > : " + chr(34) + " | ? *"
    if name.endswith("."):
        return "Folder name can't end with a dot."
    if name.split(".")[0].strip().upper() in _WINDOWS_RESERVED:
        return f"Folder name '{name}' is reserved by Windows."
    return None


def create_new_show(
    parent_path: Path,
    show_name: str,
    show_date: str,
    folder_name: str | None = None,
) -> Path:
    """Create a new show folder with Media skeleton and starter config."""
    if not parent_path.is_dir():
        raise ConfigError(f"Parent folder not found: {parent_path}")

    if folder_name is not None and folder_name.strip():
        problem = folder_name_problem(folder_name)
        if problem:
            raise ConfigError(problem)
        folder_name = folder_name.strip()
    else:
        folder_name = show_folder_name(show_name, show_date)
    show_root = parent_path / folder_name
    if show_root.exists():
        raise ConfigError(
            f"A show folder with this name already exists at: {show_root}"
        )

    for subdir in ("Media", "Media/_LOGS", "Media/_REVIEW", "Media/_REFERENCE", "Media/_INCOMING"):
        (show_root / subdir).mkdir(parents=True)

    config_path = create_starter_config(show_root)
    _finalize_starter_config(config_path, show_name, show_date)
    try:
        from modules.user_prefs import apply_preferences_to_new_show

        apply_preferences_to_new_show(config_path)
    except OSError:
        pass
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
