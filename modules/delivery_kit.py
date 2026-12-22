"""Client Delivery Kit: bundle the delivery spec, test patterns, and extra files into one flat .zip."""

from __future__ import annotations

import base64
import binascii
import os
import re
import uuid
import zipfile
from datetime import datetime
from pathlib import Path

from modules.config import ConfigInvalidError, ConfigNotFoundError, load_config
from modules.spec_generator import SpecGenerationError, generate_spec
from modules.test_pattern_export import PatternExportError, resolve_output_folder

# Delivery kits are written directly in the show folder, next to the delivery spec .docx.
DELIVERY_KIT_SUFFIX = "_DeliveryKit_"
MAX_UPLOAD_BYTES = 500 * 1024 * 1024
MAX_UPLOAD_TOTAL_BYTES = 1024 * 1024 * 1024
MAX_PATH_LENGTH = 240

_INVALID_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} | {
    f"LPT{i}" for i in range(1, 10)
}


class DeliveryKitError(Exception):
    """The delivery kit could not be previewed or built. The message is plain English."""

    def __init__(self, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts).astimezone().isoformat(timespec="seconds")


def _file_entry(path: Path) -> dict:
    stat = path.stat()
    return {
        "path": str(path),
        "filename": path.name,
        "size": stat.st_size,
        "mtime": _iso(stat.st_mtime),
    }


def _require_show_root(show_root: Path) -> Path:
    root = show_root.resolve()
    if not root.is_dir():
        raise DeliveryKitError("Show folder not found.", status_code=404)
    if not (root / "show_config.json").is_file():
        raise DeliveryKitError("That folder does not contain show_config.json.", status_code=404)
    return root


def _show_name(show_root: Path) -> str:
    try:
        return load_config(show_root).show_name
    except (ConfigNotFoundError, ConfigInvalidError):
        return show_root.name


def list_spec_docs(show_root: Path) -> list[Path]:
    docs = [
        f
        for f in show_root.iterdir()
        if f.is_file() and f.suffix.lower() == ".docx" and not f.name.startswith("~$")
    ]
    return sorted(docs, key=lambda f: f.name.lower())


def list_patterns(show_root: Path) -> list[Path]:
    try:
        folder = resolve_output_folder(show_root)
    except PatternExportError:
        return []
    if not folder.is_dir():
        return []
    return sorted(
        (f for f in folder.iterdir() if f.is_file() and f.suffix.lower() == ".png"),
        key=lambda f: f.name.lower(),
    )


def sanitize_filename_part(text: str) -> str:
    cleaned = _INVALID_CHARS_RE.sub("_", str(text)).strip().rstrip(" .")
    return cleaned


def default_zip_filename(show_name: str, version: str = "v1", initials: str = "") -> str:
    name = sanitize_filename_part(show_name) or "Show"
    ver = sanitize_filename_part(version) or "v1"
    ini = sanitize_filename_part(initials)
    base = f"{name}{DELIVERY_KIT_SUFFIX}{ver}"
    if ini:
        base += f"_{ini}"
    return base + ".zip"


def validate_zip_filename(name: object) -> str:
    if not isinstance(name, str) or not name.strip():
        raise DeliveryKitError("Enter a file name for the delivery kit .zip.")
    candidate = name.strip()
    if "/" in candidate or "\\" in candidate or ".." in candidate or ":" in candidate:
        raise DeliveryKitError(
            "The delivery kit file name must be a single file name, without folders or path characters."
        )
    if not candidate.lower().endswith(".zip"):
        candidate += ".zip"
    if _INVALID_CHARS_RE.search(candidate):
        raise DeliveryKitError('The delivery kit file name cannot contain any of < > : " / \\ | ? *')
    if candidate.lower() == ".zip" or candidate.startswith("."):
        raise DeliveryKitError("Enter a file name for the delivery kit .zip.")
    stem = candidate.split(".")[0].strip().upper()
    if stem in _RESERVED_NAMES:
        raise DeliveryKitError(f"{stem} is a reserved Windows name. Choose another file name.")
    candidate = candidate.rstrip(" .")
    if not candidate.lower().endswith(".zip"):
        raise DeliveryKitError("The delivery kit file name must end in .zip.")
    return candidate


def _latest_spec_doc(root: Path, docs: list[Path]) -> Path | None:
    """Newest delivery spec: highest _DeliverySpec_vN version, legacy counted as v0.

    Falls back to the most recently modified .docx when no delivery spec is found.
    """
    if not docs:
        return None
    from modules.spec_generator import newest_spec_doc

    newest = newest_spec_doc(root, _show_name(root))
    if newest is not None:
        resolved = newest.resolve()
        for doc in docs:
            if doc.resolve() == resolved:
                return doc
    return max(docs, key=lambda f: f.stat().st_mtime)


def preview_delivery_kit(show_root: Path) -> dict:
    root = _require_show_root(show_root)
    show_name = _show_name(root)
    docs = list_spec_docs(root)
    latest = _latest_spec_doc(root, docs)
    spec_docs = []
    for doc in docs:
        entry = _file_entry(doc)
        entry["latest"] = doc == latest
        spec_docs.append(entry)
    kits = sorted(
        (
            f
            for f in root.iterdir()
            if f.is_file() and f.suffix.lower() == ".zip" and DELIVERY_KIT_SUFFIX in f.stem
        ),
        key=lambda f: f.stat().st_mtime,
        reverse=True,
    )
    try:
        pattern_folder = str(resolve_output_folder(root))
    except PatternExportError:
        pattern_folder = ""
    return {
        "show_name": show_name,
        "show_path": str(root),
        "spec_docs": spec_docs,
        "patterns": [_file_entry(p) for p in list_patterns(root)],
        "pattern_folder": pattern_folder,
        "kits": [_file_entry(k) for k in kits],
        "default_zip_filename": default_zip_filename(show_name),
    }


def _inside(path: Path, root: Path) -> bool:
    try:
        return path.resolve().is_relative_to(root)
    except (OSError, ValueError):
        return False


def _resolve_show_file(raw: object, root: Path, *, suffix: str, label: str) -> Path:
    if not isinstance(raw, str) or not raw.strip():
        raise DeliveryKitError(f"A {label} path is empty.")
    candidate = Path(raw.strip())
    if not candidate.is_absolute():
        candidate = root / candidate
    if not _inside(candidate, root):
        raise DeliveryKitError(f"The {label} '{candidate.name}' is outside the show folder.")
    resolved = candidate.resolve()
    if resolved.suffix.lower() != suffix:
        raise DeliveryKitError(f"The {label} '{resolved.name}' must be a {suffix} file.")
    if not resolved.is_file():
        raise DeliveryKitError(f"The {label} '{resolved.name}' was not found.")
    return resolved


def _pick_spec_doc(
    root: Path,
    spec_doc_path: str | None,
    generate_if_missing: bool,
) -> Path:
    if spec_doc_path:
        return _resolve_show_file(spec_doc_path, root, suffix=".docx", label="delivery spec")
    docs = list_spec_docs(root)
    latest = _latest_spec_doc(root, docs)
    if latest is not None:
        return latest
    if generate_if_missing:
        try:
            return generate_spec(root, load_config(root)).resolve()
        except (ConfigNotFoundError, ConfigInvalidError) as exc:
            raise DeliveryKitError(str(exc)) from exc
        except SpecGenerationError as exc:
            raise DeliveryKitError(str(exc), status_code=exc.status_code) from exc
    raise DeliveryKitError(
        "No delivery spec .docx was found in the show folder. Generate the spec document first."
    )


def _unique_name(name: str, used: set[str]) -> str:
    if name.lower() not in used:
        used.add(name.lower())
        return name
    stem, dot, ext = name.rpartition(".")
    if not dot:
        stem, ext = name, ""
    n = 2
    while True:
        candidate = f"{stem}_{n}.{ext}" if dot else f"{stem}_{n}"
        if candidate.lower() not in used:
            used.add(candidate.lower())
            return candidate
        n += 1


def _safe_upload_name(raw: object) -> str:
    if not isinstance(raw, str):
        raise DeliveryKitError("An added file is missing its file name.")
    base = raw.replace("\\", "/").rsplit("/", 1)[-1].strip()
    base = sanitize_filename_part(base)
    if not base:
        raise DeliveryKitError("An added file has an invalid file name.")
    return base


def build_delivery_kit(
    show_root: Path,
    *,
    zip_filename: str | None = None,
    version: str = "v1",
    initials: str = "",
    include_spec_doc: bool = True,
    spec_doc_path: str | None = None,
    generate_spec_if_missing: bool = False,
    include_pattern_paths: list[str] | None = None,
    extra_file_paths: list[str] | None = None,
    extra_uploads: list[dict] | None = None,
    overwrite: bool = True,
) -> dict:
    root = _require_show_root(show_root)
    if zip_filename is None or (isinstance(zip_filename, str) and not zip_filename.strip()):
        zip_filename = default_zip_filename(_show_name(root), version, initials)
    zip_filename = validate_zip_filename(zip_filename)
    final_path = root / zip_filename
    if len(str(final_path)) > MAX_PATH_LENGTH:
        raise DeliveryKitError(
            "That file name would make the path too long for Windows. Use a shorter file name."
        )
    if final_path.exists() and not overwrite:
        raise DeliveryKitError(f"{zip_filename} already exists.", status_code=409)

    entries: list[tuple[str, Path | bytes]] = []
    if include_spec_doc:
        spec = _pick_spec_doc(root, spec_doc_path, generate_spec_if_missing)
        entries.append((spec.name, spec))

    if include_pattern_paths is None:
        patterns = list_patterns(root)
    else:
        patterns = [
            _resolve_show_file(p, root, suffix=".png", label="test pattern")
            for p in include_pattern_paths
        ]
    for pattern in patterns:
        entries.append((pattern.name, pattern))

    for raw in extra_file_paths or []:
        if not isinstance(raw, str) or not raw.strip():
            raise DeliveryKitError("An extra file path is empty.")
        extra = Path(raw.strip())
        if not extra.is_absolute():
            raise DeliveryKitError(f"The extra file path '{raw}' must be a full path.")
        if extra.is_dir():
            raise DeliveryKitError(f"'{extra.name}' is a folder. Add individual files instead.")
        if not extra.is_file():
            raise DeliveryKitError(f"The extra file '{extra.name}' was not found.")
        entries.append((_safe_upload_name(extra.name), extra))

    total_upload = 0
    for upload in extra_uploads or []:
        if not isinstance(upload, dict):
            raise DeliveryKitError("An added file could not be read.")
        name = _safe_upload_name(upload.get("filename"))
        content = upload.get("content_base64")
        if not isinstance(content, str):
            raise DeliveryKitError(f"The added file '{name}' could not be read.")
        if "," in content[:100] and content.lstrip().startswith("data:"):
            content = content.split(",", 1)[1]
        try:
            data = base64.b64decode(content, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise DeliveryKitError(f"The added file '{name}' could not be decoded.") from exc
        if len(data) > MAX_UPLOAD_BYTES:
            raise DeliveryKitError(f"The added file '{name}' is larger than 500 MB.")
        total_upload += len(data)
        if total_upload > MAX_UPLOAD_TOTAL_BYTES:
            raise DeliveryKitError("The added files are larger than 1 GB in total.")
        entries.append((name, data))

    final_resolved = final_path.resolve()
    entries = [
        (name, src)
        for name, src in entries
        if not (isinstance(src, Path) and src.resolve() == final_resolved)
    ]
    if not entries:
        raise DeliveryKitError(
            "Select at least one file (the spec document, a test pattern, or an extra file) to build the delivery kit."
        )

    used: set[str] = set()
    included: list[str] = []
    tmp_path = root / f".{zip_filename}.{uuid.uuid4().hex}.part"
    try:
        with zipfile.ZipFile(tmp_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for name, src in entries:
                arcname = _unique_name(name, used)
                if isinstance(src, Path):
                    zf.write(src, arcname)
                else:
                    zf.writestr(arcname, src)
                included.append(arcname)
        os.replace(tmp_path, final_path)
    except DeliveryKitError:
        raise
    except (OSError, zipfile.BadZipFile) as exc:
        raise DeliveryKitError(
            "The delivery kit .zip could not be saved. Check that the show folder is writable and try again.",
            status_code=500,
        ) from exc
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass

    return {
        "zip_path": str(final_path),
        "zip_filename": zip_filename,
        "file_count": len(included),
        "total_bytes": final_path.stat().st_size,
        "included_files": included,
    }
