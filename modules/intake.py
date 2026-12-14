"""Intake mode: two-phase plan + execute workflow."""

import hashlib
import logging
import os
import re
import secrets
import shutil
import time
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum, auto
from collections.abc import Callable
from pathlib import Path

from modules.config import (
    ShowConfig,
    effective_specs_for_screen,
    find_screen,
    is_flat_intake,
    resolution_scan_error,
    strictness_level,
)
from modules.console_ui import (
    format_filesize,
    print_blank,
    print_error,
    print_header,
    print_info,
    print_subheader,
    print_success,
    print_warning,
    prompt_yes_no,
    pick_folder,
    prompt_menu,
    prompt_path_input,
)
from modules.filename_parser import (
    FullMatch,
    NoMatch,
    ParseResult,
    ParsedFilename,
    PartialMatch,
    is_valid_screen_prefix,
    parse_filename,
)
from modules.ffprobe_wrapper import MediaSpecs, probe_file
from modules.file_stability import (
    LEFT_IN_DROP,
    STILL_BEING_WRITTEN,
    StabilityResult,
    assess_stability,
    is_partial_or_temp,
)
from modules.media_validation import (
    codec_flavor_message,
    codec_rejection_message,
    identify_codec,
    picture_info_line,
)
from modules.media_formats import (
    _SEQUENCE_FRAME_RE,
    is_recognized_still_extension,
    is_still_media_kind,
    normalize_extension,
    partition_image_sequences,
    strip_sequence_frame_suffix,
)
from modules.setup import StaleFolder, detect_stale_folders, ensure_media_structure

from modules.copy_errors import describe_copy_error
from modules.intake_lock import IntakeBusyError

from colorama import Fore, Style

logger = logging.getLogger("smit.intake")

# Same size and modified time counts as identical. Hash only when the times differ.
# Tests flip this to show the quick-path limit (a same-mtime edit of equal size).
HASH_ALWAYS_WHEN_SIZE_EQUAL = False
_MTIME_TOLERANCE_NS = 2_000_000_000


# ---------------------------------------------------------------------------
# Enums + data classes
# ---------------------------------------------------------------------------

# Flat intake lands validated files here until the operator assigns them in Pixera.
FLAT_INTAKE_FOLDER = "_INCOMING"


class Action(Enum):
    """Planned action for a single source file during intake."""
    COPY              = auto()
    COPY_WITH_WARNING = auto()
    ROUTE_TO_REVIEW   = auto()
    SKIP_IDENTICAL    = auto()
    # File is still growing. Not copied, not a failure, not sent to _REVIEW.
    HOLD              = auto()


@dataclass
class ConflictInfo:
    """Details about existing versions of the same slug already in the destination folder."""
    existing_versions: list[ParsedFilename]
    incoming_version:  int


class Match(Enum):
    """How two files compared."""
    QUICK_IDENTICAL = auto()
    HASH_IDENTICAL = auto()
    DIFFERENT = auto()


@dataclass
class CopyItem:
    """One file to copy. The destination is final — execute does not rename again."""
    source: Path
    destination: Path
    skip: bool = False
    note: str | None = None


@dataclass
class FilePlan:
    """Proposed action and routing for a single source file."""
    source_path:      Path
    parsed:           ParseResult
    specs:            MediaSpecs | None   # None for NoMatch (ffprobe not run)
    target_screen:    str | None          # SCR## for single-screen files, else None
    destination_path: Path
    action:           Action
    warnings:         list[str] = field(default_factory=list)
    failures:         list[str] = field(default_factory=list)
    infos:            list[str] = field(default_factory=list)
    version_conflict: ConflictInfo | None = None
    sequence_paths:   list[Path] = field(default_factory=list)
    media_kind:       str = "video"
    copy_items:       list[CopyItem] = field(default_factory=list)
    # str(source) -> (size, mtime_ns) captured when the plan was built. None if unreadable.
    source_sigs:      dict[str, tuple[int, int] | None] = field(default_factory=dict)


@dataclass
class ItemOutcome:
    """What happened to one source file during execute."""
    source: Path
    destination: Path
    outcome: str  # copied | skipped | routed_to_review | failed | waiting
    reason: str | None = None


@dataclass
class CopyOutcome:
    """Result of one atomic copy. Truth value stays ``ok`` so older tests keep working."""
    ok: bool
    reason: str = ""
    detail: str = ""

    def __bool__(self) -> bool:
        return self.ok


@dataclass
class ExecutionResult:
    """Tally of outcomes after executing an intake plan."""
    copied:           list[Path] = field(default_factory=list)
    skipped:          list[Path] = field(default_factory=list)
    routed_to_review: list[Path] = field(default_factory=list)
    copy_failures:    list[tuple[Path, str]] = field(default_factory=list)
    # Sources left behind because they were still being written. Not a failure.
    waiting:          list[Path] = field(default_factory=list)
    items:            list[ItemOutcome] = field(default_factory=list)


class PlanRejected(Exception):
    """The whole execute was refused before any file was copied."""


# ---------------------------------------------------------------------------
# 7A: Source discovery
# ---------------------------------------------------------------------------

def walk_source(source: Path) -> list[Path]:
    """Recursively find delivery files under source.

    Hidden paths stay out, as before. Partial download names (.tmp, .part,
    .crdownload, ~$ prefixes, .dropbox.cache) are also left out. They are not
    counted and do not change the exit code. The log names each ignored file.
    """
    files: list[Path] = []
    for path in source.rglob("*"):
        if not path.is_file():
            continue
        if is_partial_or_temp(path):
            logger.info("Ignored incomplete download name=%s path=%s", path.name, path)
            continue
        if any(part.startswith(".") for part in path.parts):
            continue
        files.append(path)
    return sorted(files)


def _source_paths_for_plan(plan: FilePlan) -> list[Path]:
    if plan.sequence_paths:
        return list(plan.sequence_paths)
    return [plan.source_path]


def _path_size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _plan_total_bytes(plan: FilePlan) -> int:
    return sum(_path_size(path) for path in _source_paths_for_plan(plan))


def _validate_delivery_extension(
    source_path: Path,
    config: ShowConfig,
    warnings: list[str],
    failures: list[str],
    *,
    flat_mode: bool = False,
) -> None:
    ext = source_path.suffix
    if config.expected_media.is_allowed_extension(ext):
        return
    normalized = normalize_extension(ext)
    if is_recognized_still_extension(normalized) and not config.expected_media.accept_stills:
        message = (
            "Still images are not enabled — turn on "
            "'Accept still images' in Expected Specs"
        )
    elif is_recognized_still_extension(normalized):
        message = (
            f"Still image extension '{ext}' is not in the accepted formats list "
            f"(Expected Specs → Still images)"
        )
    elif config.expected_media.is_video_extension(ext):
        message = f"Video extension '{ext}' is not in the accepted delivery formats"
    else:
        message = f"Extension '{ext}' is not an accepted delivery format"
    _apply_validation_level(
        strictness_level(config, "codec"),
        message,
        warnings,
        failures,
        flat_mode=flat_mode,
    )


def _validate_still_image_specs(
    specs: MediaSpecs,
    config: ShowConfig,
    warnings: list[str],
    failures: list[str],
    *,
    parsed: ParsedFilename | None = None,
    target_screen_id: str | None = None,
    flat_mode: bool = False,
) -> None:
    """Validate resolution only for still images and image sequences."""
    strictness = config.validation_strictness

    def _apply(level: str, message: str) -> None:
        if level == "ignore":
            return
        if flat_mode:
            if level in ("strict", "warn", "info"):
                warnings.append(message)
            return
        if level == "strict":
            failures.append(message)
        else:
            warnings.append(message)

    if target_screen_id is not None:
        screen_cfg = find_screen(config, target_screen_id)
        if screen_cfg is None:
            _apply(strictness["screen_id"], f"Screen '{target_screen_id}' is not in config")
        elif screen_cfg.size and specs.width and specs.height:
            expected_w, expected_h = screen_cfg.size
            if specs.width != expected_w or specs.height != expected_h:
                _apply(
                    strictness["resolution"],
                    f"Resolution is {specs.width}x{specs.height}, "
                    f"{target_screen_id} expects {screen_cfg.resolution}",
                )
    elif parsed is not None and parsed.screen_prefix:
        prefix = parsed.screen_prefix
        if re.match(r"^SCR\d{2}$", prefix):
            screen_cfg = find_screen(config, prefix)
            if screen_cfg is None:
                _apply(strictness["screen_id"], f"Screen '{prefix}' is not in config")
            elif screen_cfg.size and specs.width and specs.height:
                expected_w, expected_h = screen_cfg.size
                if specs.width != expected_w or specs.height != expected_h:
                    _apply(
                        strictness["resolution"],
                        f"Resolution is {specs.width}x{specs.height}, expected {screen_cfg.resolution}",
                    )
        elif prefix == "SCRall" and specs.width and specs.height:
            match = any(
                s.size == (specs.width, specs.height)
                for s in config.screens
                if s.size
            )
            if not match:
                _apply(
                    strictness["resolution"],
                    f"Resolution {specs.width}x{specs.height} does not match any configured screen",
                )
    elif flat_mode and specs.width and specs.height:
        if not _screens_matching_resolution(specs, config):
            _apply(
                strictness["resolution"],
                f"Resolution {specs.width}x{specs.height} does not match any configured screen",
            )


# ---------------------------------------------------------------------------
# 7B: Per-file planning
# ---------------------------------------------------------------------------

def plan_file(
    source_path: Path,
    config: ShowConfig,
    show_root: Path,
    *,
    parse_filename_as: str | None = None,
    reserved: set[str] | None = None,
    resolve: bool = True,
) -> FilePlan:
    """Determine the action and destination for a single source file."""
    if reserved is None:
        reserved = set()

    def finish(plan: FilePlan) -> FilePlan:
        if not resolve:
            return plan
        return _finish_plan(plan, show_root, reserved)

    filename = source_path.name
    parse_name = parse_filename_as or filename
    parsed = parse_filename(parse_name, config)
    review_path = show_root / "Media" / "_REVIEW" / filename
    warnings: list[str] = []
    failures: list[str] = []
    infos: list[str] = []

    _validate_delivery_extension(source_path, config, warnings, failures)
    validate_filename(parsed, config, warnings, failures)

    if isinstance(parsed, NoMatch):
        specs = probe_file(source_path, config)
        if specs.probe_succeeded:
            validate_file_specs(specs, config, warnings, failures, infos=infos)
        else:
            failures.append(f"Could not read file metadata: {specs.probe_error}")
        plan = FilePlan(
            source_path=source_path,
            parsed=parsed,
            specs=specs if specs.probe_succeeded else None,
            target_screen=None,
            destination_path=review_path,
            action=Action.ROUTE_TO_REVIEW,
            failures=failures,
            warnings=warnings,
            infos=infos,
        )
        return finish(plan)

    if isinstance(parsed, PartialMatch):
        screen_prefix = parsed.screen_prefix
    else:
        screen_prefix = parsed.parsed.screen_prefix

    screen_routable = is_valid_screen_prefix(screen_prefix, config)
    screen_cfg = find_screen(config, screen_prefix)
    dest_path = (
        _dest_folder(screen_prefix, show_root) / filename
        if screen_routable
        else review_path
    )
    target_screen = screen_prefix if screen_cfg else None

    if isinstance(parsed, PartialMatch):
        specs = probe_file(source_path, config)
        if not specs.probe_succeeded:
            failures.append(f"Could not read file metadata: {specs.probe_error}")
            return finish(FilePlan(
                source_path=source_path,
                parsed=parsed,
                specs=specs,
                target_screen=None,
                destination_path=review_path,
                action=Action.ROUTE_TO_REVIEW,
                failures=failures,
                warnings=warnings,
                infos=infos,
            ))
        validate_file_specs(
            specs,
            config,
            warnings,
            failures,
            target_screen_id=screen_prefix if screen_cfg else None,
            infos=infos,
        )
        action = _filename_action(failures, warnings, screen_routable)
        if failures or not screen_routable:
            dest_path = review_path
        plan = FilePlan(
            source_path=source_path,
            parsed=parsed,
            specs=specs,
            target_screen=target_screen if screen_routable else None,
            destination_path=dest_path,
            action=action,
            warnings=warnings,
            failures=failures,
            infos=infos,
        )
        return finish(plan)

    specs = probe_file(source_path, config)
    if not specs.probe_succeeded:
        return finish(FilePlan(
            source_path=source_path,
            parsed=parsed,
            specs=specs,
            target_screen=target_screen,
            destination_path=review_path,
            action=Action.ROUTE_TO_REVIEW,
            failures=[f"Could not read file metadata: {specs.probe_error}"],
            warnings=warnings,
            infos=infos,
        ))

    validate_file_specs(
        specs,
        config,
        warnings,
        failures,
        parsed=parsed.parsed,
        infos=infos,
    )

    if failures:
        action = Action.ROUTE_TO_REVIEW
        dest_path = review_path
    elif warnings:
        action = Action.COPY_WITH_WARNING
    else:
        action = Action.COPY

    plan = FilePlan(
        source_path=source_path,
        parsed=parsed,
        specs=specs,
        target_screen=target_screen,
        destination_path=dest_path,
        action=action,
        warnings=warnings,
        failures=failures,
        infos=infos,
    )
    return finish(plan)


def plan_file_flat(
    source_path: Path,
    config: ShowConfig,
    show_root: Path,
    *,
    parse_filename_as: str | None = None,
    reserved: set[str] | None = None,
    resolve: bool = True,
) -> FilePlan:
    """Plan a file for flat intake: union spec validation; copy to Media/_INCOMING."""
    if reserved is None:
        reserved = set()

    def finish(plan: FilePlan) -> FilePlan:
        if not resolve:
            return plan
        return _finish_plan(plan, show_root, reserved)

    filename = source_path.name
    parse_name = parse_filename_as or filename
    parsed = parse_filename(parse_name, config)
    incoming_folder = _flat_dest_folder(show_root)
    dest_path = incoming_folder / filename
    review_path = show_root / "Media" / "_REVIEW" / filename
    warnings: list[str] = []
    failures: list[str] = []
    infos: list[str] = []

    if not config.screens:
        return finish(FilePlan(
            source_path=source_path,
            parsed=parsed,
            specs=None,
            target_screen=None,
            destination_path=review_path,
            action=Action.ROUTE_TO_REVIEW,
            failures=["Flat intake requires at least one screen in config"],
        ))

    _validate_delivery_extension(
        source_path, config, warnings, failures, flat_mode=True,
    )
    validate_filename(parsed, config, warnings, failures, flat_mode=True)

    specs = probe_file(source_path, config)
    if not specs.probe_succeeded:
        failures.append(f"Could not read file metadata: {specs.probe_error}")
        return finish(FilePlan(
            source_path=source_path,
            parsed=parsed,
            specs=specs,
            target_screen=None,
            destination_path=review_path,
            action=Action.ROUTE_TO_REVIEW,
            failures=failures,
            infos=infos,
        ))

    validate_file_specs_flat(specs, config, warnings, failures, infos)

    if failures:
        action = Action.ROUTE_TO_REVIEW
        dest_path = review_path
    elif warnings:
        action = Action.COPY_WITH_WARNING
    else:
        action = Action.COPY

    plan = FilePlan(
        source_path=source_path,
        parsed=parsed,
        specs=specs,
        target_screen=None,
        destination_path=dest_path,
        action=action,
        warnings=warnings,
        failures=failures,
        infos=infos,
    )
    return finish(plan)


def plan_image_sequence(
    sequence_paths: list[Path],
    config: ShowConfig,
    show_root: Path,
    *,
    flat: bool,
    reserved: set[str] | None = None,
) -> FilePlan:
    """Plan a numbered image sequence as one logical asset (validate once, copy all frames)."""
    if reserved is None:
        reserved = set()
    representative = sequence_paths[0]
    logical_name = strip_sequence_frame_suffix(representative.name)
    if flat:
        plan = plan_file_flat(
            representative,
            config,
            show_root,
            parse_filename_as=logical_name,
            reserved=reserved,
            resolve=False,
        )
    else:
        plan = plan_file(
            representative,
            config,
            show_root,
            parse_filename_as=logical_name,
            reserved=reserved,
            resolve=False,
        )
    plan.sequence_paths = list(sequence_paths)
    plan.media_kind = "image_sequence"
    if plan.specs is not None:
        plan.specs.media_kind = "image_sequence"
    plan.infos.insert(0, f"Image sequence: {len(sequence_paths)} frames")
    return _finish_plan(plan, show_root, reserved)


ProgressCallback = Callable[[int, int, str], None]


def _apply_unstable(plan: FilePlan, stability: dict[str, StabilityResult]) -> None:
    """Hold a file that changed size or mtime during the stability window.

    The file is not copied and not sent to review. A probe error on a growing
    file is logged and dropped; the operator sees the transfer sentence.
    """
    paths = _source_paths_for_plan(plan)
    hits = [
        stability[str(path)]
        for path in paths
        if str(path) in stability and not stability[str(path)].stable
    ]
    if not hits:
        return
    reason = hits[0].reason or STILL_BEING_WRITTEN
    for hit in hits:
        logger.info(
            "Holding %s: %s (%s)",
            plan.source_path.name,
            reason,
            hit.detail,
        )
    kept_failures: list[str] = []
    for failure in plan.failures:
        if failure.startswith("Could not read file metadata"):
            logger.info(
                "Probe failed because the file is still being written path=%s detail=%s",
                plan.source_path,
                failure,
            )
            continue
        kept_failures.append(failure)
    plan.failures = kept_failures
    if reason not in plan.infos:
        plan.infos.insert(0, reason)
    plan.action = Action.HOLD
    for item in plan.copy_items:
        item.skip = True
        item.note = reason


def build_intake_plan(
    source: Path,
    config: ShowConfig,
    show_root: Path,
    *,
    progress: ProgressCallback | None = None,
    stability_window: float | None = None,
    stability_sleep: Callable[[float], None] | None = None,
) -> tuple[list[FilePlan], list[StaleFolder]]:
    """Walk source, plan each file, detect conflicts and stale folders.

    progress(current, total, filename) is called after each file is planned.
    stability_window and stability_sleep override the 2 second growing-file
    check. Production leaves them unset.
    """
    if is_flat_intake(config) and not config.screens:
        raise ValueError("Flat intake requires at least one screen in config")
    scan_error = resolution_scan_error(config)
    if scan_error:
        raise ValueError(scan_error)

    ensure_media_structure(show_root, config)
    files = walk_source(source)
    stability = assess_stability(
        files,
        window_sec=stability_window,
        sleep=stability_sleep,
    )
    sequences, singletons = partition_image_sequences(files, config)
    flat = is_flat_intake(config)
    plans: list[FilePlan] = []
    reserved: set[str] = set()
    logical_total = len(sequences) + len(singletons)
    index = 0
    for sequence_paths in sequences:
        index += 1
        plan = plan_image_sequence(
            sequence_paths, config, show_root, flat=flat, reserved=reserved,
        )
        _apply_unstable(plan, stability)
        plans.append(plan)
        if progress is not None:
            progress(index, logical_total, sequence_paths[0].name)
    for file_path in singletons:
        index += 1
        if flat:
            plan = plan_file_flat(file_path, config, show_root, reserved=reserved)
        else:
            plan = plan_file(file_path, config, show_root, reserved=reserved)
        _apply_unstable(plan, stability)
        plans.append(plan)
        if progress is not None:
            progress(index, logical_total, file_path.name)
    _reroute_duplicate_names(plans, source, show_root, reserved)
    if not flat:
        plans = detect_version_conflicts(plans, show_root, config)
    stale = detect_stale_folders(show_root, config)
    return plans, stale


def detect_version_conflicts(
    plans: list[FilePlan],
    show_root: Path,
    config: ShowConfig,
) -> list[FilePlan]:
    """Populate version_conflict on plans where an older version already exists."""
    if config.filename_convention.enabled and "version" not in config.filename_convention.tokens:
        return plans

    for plan in plans:
        if plan.action not in (Action.COPY, Action.COPY_WITH_WARNING):
            continue
        if not isinstance(plan.parsed, FullMatch):
            continue

        incoming = plan.parsed.parsed
        dest_folder = plan.destination_path.parent
        if not dest_folder.exists():
            continue

        existing: list[ParsedFilename] = []
        for existing_file in dest_folder.iterdir():
            if not existing_file.is_file():
                continue
            result = parse_filename(existing_file.name, config)
            if not isinstance(result, FullMatch):
                continue
            ep = result.parsed
            if ep.screen_prefix == incoming.screen_prefix and ep.slug == incoming.slug:
                if ep.version != incoming.version:
                    existing.append(ep)

        if existing:
            plan.version_conflict = ConflictInfo(
                existing_versions=existing,
                incoming_version=incoming.version,
            )

    return plans


# ---------------------------------------------------------------------------
# 7C: Plan display
# ---------------------------------------------------------------------------

def display_plan(
    plans: list[FilePlan],
    stale_folders: list[StaleFolder],
    config: ShowConfig,
    source: Path,
) -> None:
    """Print the full plan report to the console (DESIGN.md §8.7)."""
    show_label = f"{config.show_name} ({config.show_date})"
    total_files = len(plans)

    print_header("INTAKE DELIVERY — PLAN PHASE")
    print(f"  Show:    {show_label}")
    print(f"  Source:  {source}")
    print(f"  Files:   {total_files} file{'s' if total_files != 1 else ''} found in source")
    print_blank()

    print_subheader("PROPOSED ACTIONS")
    print_blank()

    for plan in plans:
        _print_file_plan_line(plan)

    print_blank()

    # --- Warnings section (stale folders + version conflicts) ---
    conflicts = [p for p in plans if p.version_conflict]
    if stale_folders or conflicts:
        print_subheader("WARNINGS")
        print_blank()

        for sf in stale_folders:
            print_warning(f"Stale folder: Media\\{sf.name}\\ ({sf.file_count} file{'s' if sf.file_count != 1 else ''})")
            print(f"      Not listed in config. Verify if needed.")

        if conflicts:
            print(f"  {Style.BRIGHT}Version conflicts:{Style.RESET_ALL}")
            for plan in conflicts:
                assert isinstance(plan.parsed, FullMatch)
                ci = plan.version_conflict
                assert ci is not None
                prefix = plan.parsed.parsed.screen_prefix
                slug   = plan.parsed.parsed.slug
                active_versions = ", ".join(f"v{p.version:02d}" for p in ci.existing_versions)
                print(f"      {prefix}_{slug}: {active_versions} (active) and v{ci.incoming_version:02d} (incoming)")

        print_blank()

    # --- Summary ---
    copy_plans  = [p for p in plans if p.action in (Action.COPY, Action.COPY_WITH_WARNING)]
    review_plans = [p for p in plans if p.action == Action.ROUTE_TO_REVIEW]
    skip_plans  = [p for p in plans if p.action == Action.SKIP_IDENTICAL]
    hold_plans = [p for p in plans if p.action == Action.HOLD]
    total_bytes = sum(_plan_total_bytes(p) for p in copy_plans)

    print_subheader("SUMMARY")
    print_blank()
    print(f"    {len(copy_plans)} file{'s' if len(copy_plans) != 1 else ''} to copy ({format_filesize(total_bytes)})")
    print(f"    {len(review_plans)} file{'s' if len(review_plans) != 1 else ''} to route to _REVIEW")
    print(f"    {len(skip_plans)} file{'s' if len(skip_plans) != 1 else ''} to skip (already present)")
    if hold_plans:
        print(
            f"    {len(hold_plans)} file{'s' if len(hold_plans) != 1 else ''} "
            "still being written (not copied)"
        )
    if conflicts:
        print(f"    {len(conflicts)} version conflict{'s' if len(conflicts) != 1 else ''} detected")
    if stale_folders:
        print(f"    {len(stale_folders)} stale folder{'s' if len(stale_folders) != 1 else ''} detected")
    print_blank()


def prompt_proceed() -> bool:
    """Ask the operator whether to execute the plan."""
    return prompt_yes_no("Proceed with copy?", default="N")


# ---------------------------------------------------------------------------
# 7D: Execution
# ---------------------------------------------------------------------------

CopyByteProgressCallback = Callable[[int, int], None]

_COPY_PROGRESS_INTERVAL_SEC = 0.12
_COPY_CHUNK_SIZE = 8 * 1024 * 1024


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(_COPY_CHUNK_SIZE)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def files_match(source: Path, destination: Path) -> Match:
    """Compare two files. Hash only when sizes match and modified times differ."""
    src_stat = source.stat()
    dest_stat = destination.stat()
    if src_stat.st_size != dest_stat.st_size:
        return Match.DIFFERENT
    times_close = abs(src_stat.st_mtime_ns - dest_stat.st_mtime_ns) <= _MTIME_TOLERANCE_NS
    if times_close and not HASH_ALWAYS_WHEN_SIZE_EQUAL:
        return Match.QUICK_IDENTICAL
    if _hash_file(source) == _hash_file(destination):
        return Match.HASH_IDENTICAL
    return Match.DIFFERENT


def _publish_no_clobber(tmp_path: Path, destination: Path, *, overwrite: bool) -> None:
    """Move tmp onto destination. Refuse to replace an existing file unless asked."""
    if overwrite:
        os.replace(tmp_path, destination)
        return
    if os.name == "nt":
        os.rename(tmp_path, destination)
        return
    try:
        os.link(tmp_path, destination)
    except FileExistsError:
        raise
    os.unlink(tmp_path)


def atomic_copy(
    source: Path,
    destination: Path,
    *,
    progress: CopyByteProgressCallback | None = None,
    overwrite: bool = False,
) -> CopyOutcome:
    """Copy source → destination via a unique same-folder part file.

    The final move refuses to overwrite unless overwrite is set. Nothing in
    this release sets it. progress(bytes_copied, bytes_total) is throttled.
    """
    tmp_path = destination.parent / f"{destination.name}.{secrets.token_hex(4)}.smit-part"
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        total_bytes = _path_size(source)
        copied_bytes = 0
        last_report = 0.0

        def _report(force: bool = False) -> None:
            if progress is None:
                return
            nonlocal last_report
            now = time.monotonic()
            if not force and copied_bytes < total_bytes:
                if now - last_report < _COPY_PROGRESS_INTERVAL_SEC:
                    return
            last_report = now
            progress(copied_bytes, total_bytes)

        with source.open("rb") as src_file, tmp_path.open("wb") as dst_file:
            while True:
                chunk = src_file.read(_COPY_CHUNK_SIZE)
                if not chunk:
                    break
                dst_file.write(chunk)
                copied_bytes += len(chunk)
                _report()

        _report(force=True)
        shutil.copystat(source, tmp_path)
        _publish_no_clobber(tmp_path, destination, overwrite=overwrite)
        return CopyOutcome(ok=True)
    except Exception as exc:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        reason = describe_copy_error(exc)
        winerror = getattr(exc, "winerror", None)
        logger.exception(
            "Copy failed source=%s destination=%s errno=%s winerror=%s",
            source,
            destination,
            getattr(exc, "errno", None),
            winerror,
        )
        return CopyOutcome(ok=False, reason=reason, detail=f"{type(exc).__name__}: {exc}")


@dataclass
class CopyProgressEvent:
    files_done: int
    files_total: int
    filename: str
    status: str  # copying | done | failed | skipped | waiting
    bytes_copied: int = 0
    bytes_total: int = 0
    job_bytes_copied: int = 0
    job_bytes_total: int = 0
    message: str | None = None


ExecuteProgressCallback = Callable[[CopyProgressEvent], None]


def execute_plan(
    plans: list[FilePlan],
    show_root: Path,
    *,
    progress: ExecuteProgressCallback | None = None,
    who: str = "GUI",
    announce: bool = True,
    stability_window: float | None = None,
    stability_sleep: Callable[[float], None] | None = None,
) -> ExecutionResult:
    """Execute the file plan: copy, skip, or route to review. Returns a summary.

    Copies exactly the destinations chosen at scan time. A second copy into the
    same show is rejected. A destination that appeared after the scan is left
    untouched. Files that are still growing are not copied and are not failures.
    """
    from modules.intake_lock import show_intake_lock

    with show_intake_lock(show_root, who):
        waiting_ids = _growing_at_execute(
            plans,
            window_sec=stability_window,
            sleep=stability_sleep,
        )
        preflight_failures = preflight_plans(plans, show_root)
        for plan_id in waiting_ids:
            preflight_failures.pop(plan_id, None)
        _cleanup_own_temp_files(plans)
        return _copy_planned_items(
            plans,
            show_root,
            preflight_failures,
            waiting_ids=waiting_ids,
            progress=progress,
            announce=announce,
        )


def _growing_at_execute(
    plans: list[FilePlan],
    *,
    window_sec: float | None,
    sleep: Callable[[float], None] | None,
) -> set[int]:
    """Re-check size and mtime for files this run would copy."""
    to_check: list[Path] = []
    for plan in plans:
        if plan.action is Action.HOLD:
            continue
        ensure_copy_items(plan)
        for item in plan.copy_items:
            if not item.skip:
                to_check.append(item.source)
    if not to_check:
        return set()
    stability = assess_stability(to_check, window_sec=window_sec, sleep=sleep)
    waiting: set[int] = set()
    for plan in plans:
        if plan.action is Action.HOLD:
            continue
        for item in plan.copy_items:
            if item.skip:
                continue
            result = stability.get(str(item.source))
            if result is not None and not result.stable:
                logger.info(
                    "Refused copy at execute; file still changing path=%s %s",
                    item.source,
                    result.detail,
                )
                if STILL_BEING_WRITTEN not in plan.infos:
                    plan.infos.append(STILL_BEING_WRITTEN)
                plan.action = Action.HOLD
                item.skip = True
                item.note = STILL_BEING_WRITTEN
                waiting.add(id(plan))
    return waiting


# ---------------------------------------------------------------------------
# 7E: Logging
# ---------------------------------------------------------------------------

def append_to_delivery_log(
    show_root: Path,
    source: Path,
    result: ExecutionResult,
    conflicts_count: int,
    intake_log_path: Path | None = None,
) -> None:
    """Append a one-line summary to Media/_LOGS/DeliveryLog.txt."""
    log_path = show_root / "Media" / "_LOGS" / "DeliveryLog.txt"
    log_path.parent.mkdir(parents=True, exist_ok=True)

    ts = datetime.now().strftime("%Y-%m-%d %H:%M")
    notes_parts = []
    if conflicts_count:
        notes_parts.append(f"{conflicts_count} version conflict{'s' if conflicts_count != 1 else ''}")
    if result.copy_failures:
        notes_parts.append(f"{len(result.copy_failures)} copy failure{'s' if len(result.copy_failures) != 1 else ''}")

    stats = (
        f"{len(result.copied)} copied, "
        f"{len(result.routed_to_review)} review, "
        f"{len(result.skipped)} skip"
    )
    segments = [ts, str(source), stats]
    if intake_log_path is not None:
        segments.append(str(intake_log_path))
    if notes_parts:
        segments.append(f"Notes: {', '.join(notes_parts)}")

    line = " | ".join(segments) + "\n"
    with log_path.open("a", encoding="utf-8") as f:
        f.write(line)


def _new_intake_log_path(show_root: Path) -> Path:
    """Pick a log name that does not already exist."""
    logs = show_root / "Media" / "_LOGS"
    logs.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    candidate = logs / f"intake_{stamp}.txt"
    if not candidate.exists():
        return candidate
    for number in range(2, 1000):
        alt = logs / f"intake_{stamp}_{number}.txt"
        if not alt.exists():
            return alt
    raise RuntimeError("Could not find a free name for the intake log")


def write_intake_log(
    show_root: Path,
    plans: list[FilePlan],
    stale_folders: list[StaleFolder],
    result: ExecutionResult,
    source: Path,
    config: ShowConfig,
    proceeded: bool,
) -> Path:
    """Write a full intake transcript to Media/_LOGS/intake_YYYYMMDD_HHMMSS.txt.

    The returned path is the file this call wrote. A second call in the same
    second gets a new name instead of replacing the earlier log.
    """
    log_path = _new_intake_log_path(show_root)

    lines: list[str] = []
    ts_human = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    intake_label = "flat" if is_flat_intake(config) else "routed"
    lines += [
        "=" * 70,
        f"  SHOW MEDIA INTAKE LOG",
        f"  Generated: {ts_human}",
        f"  Show:      {config.show_name} ({config.show_date})",
        f"  Intake:    {intake_label}"
        + (f" → Media\\{FLAT_INTAKE_FOLDER}\\" if is_flat_intake(config) else ""),
        f"  Source:    {source}",
        f"  Files:     {len(plans)} found",
        "=" * 70,
        "",
        "PROPOSED ACTIONS",
        "-" * 70,
    ]

    for plan in plans:
        action_label = {
            Action.COPY:              "COPY",
            Action.COPY_WITH_WARNING: "COPY (warnings)",
            Action.ROUTE_TO_REVIEW:   "REVIEW",
            Action.SKIP_IDENTICAL:    "SKIP",
            Action.HOLD:              "WAIT",
        }[plan.action]
        size_str = format_filesize(_plan_total_bytes(plan))
        if plan.action is Action.HOLD:
            dest_shown = LEFT_IN_DROP
        else:
            dest_shown = _media_dest_label(plan.destination_path, show_root)
        lines.append(
            f"  [{action_label:16s}] {plan.source_path.name:50s} ({size_str:>8s})  "
            f"->  {dest_shown}"
        )
        for info in plan.infos:
            lines.append(f"                       INFO: {info}")
        for w in plan.warnings:
            lines.append(f"                       WARN: {w}")
        for f_ in plan.failures:
            lines.append(f"                       FAIL: {f_}")
        if plan.version_conflict:
            ci = plan.version_conflict
            active = ", ".join(f"v{p.version:02d}" for p in ci.existing_versions)
            lines.append(f"                       VERSION CONFLICT: {active} active, v{ci.incoming_version:02d} incoming")

    lines += ["", "OPERATOR DECISION", "-" * 70]
    lines.append(f"  Proceed: {'YES' if proceeded else 'NO (aborted)'}")
    lines.append("")

    if proceeded:
        lines += ["EXECUTION RESULTS", "-" * 70]
        for p in result.copied:
            lines.append(f"  OK      {p.name}")
        for p in result.routed_to_review:
            lines.append(f"  REVIEW  {p.name}")
        for p in result.skipped:
            lines.append(f"  SKIP    {p.name}")
        for p in result.waiting:
            lines.append(f"  WAIT    {p.name} — {STILL_BEING_WRITTEN}")
        for src, reason in result.copy_failures:
            lines.append(f"  FAILED  {src.name} — {reason}")
        if result.copy_failures:
            from modules.logsetup import log_file_path

            detail_log = log_file_path()
            if detail_log is not None:
                lines.append(f"  Details: {detail_log}")
        lines.append("")

    lines += [
        "SUMMARY",
        "-" * 70,
        f"  {len(result.copied)} copied",
        f"  {len(result.routed_to_review)} routed to _REVIEW",
        f"  {len(result.skipped)} skipped (identical)",
        f"  {len(result.waiting)} still being written (not copied)",
        f"  {len(result.copy_failures)} copy failure(s)",
    ]
    if stale_folders:
        lines.append(f"  {len(stale_folders)} stale folder(s) detected")

    log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return log_path


# ---------------------------------------------------------------------------
# 7F: Mode entry point
# ---------------------------------------------------------------------------

def run_intake(show_root: Path, config: ShowConfig) -> None:
    """Full intake workflow: pick source, plan, confirm, execute, log."""
    print_blank()
    if is_flat_intake(config) and not config.screens:
        print_error("Flat intake requires at least one screen in config.")
        return

    print("  Select the source folder containing the delivery.")
    source = pick_folder("Select delivery source folder")
    if source is None:
        print_blank()
        print_warning("No folder selected. Intake cancelled.")
        return
    if not source.exists() or not source.is_dir():
        print_error(f"Source folder not found: {source}")
        return

    print_blank()
    print(f"  Scanning {source} ...")

    try:
        plans, stale = build_intake_plan(
            source,
            config,
            show_root,
        )
    except ValueError as exc:
        print_error(str(exc))
        return

    if not plans:
        print_warning("No files found in source folder.")
        return

    print_blank()
    display_plan(plans, stale, config, source)

    proceeded = prompt_proceed()
    print_blank()

    conflicts_count = sum(1 for p in plans if p.version_conflict)

    if not proceeded:
        write_intake_log(show_root, plans, stale, ExecutionResult(), source, config, proceeded=False)
        print_info("Intake aborted. No files were copied.")
        return

    try:
        result = execute_plan(plans, show_root, who="CLI")
    except (IntakeBusyError, PlanRejected) as exc:
        print_error(str(exc))
        return
    print_blank()

    log_path = write_intake_log(show_root, plans, stale, result, source, config, proceeded=True)
    append_to_delivery_log(show_root, source, result, conflicts_count, log_path)

    # Summary
    print_subheader("INTAKE COMPLETE")
    print_blank()
    if result.copied:
        print_success(f"{len(result.copied)} file{'s' if len(result.copied) != 1 else ''} copied")
    if result.routed_to_review:
        print_warning(f"{len(result.routed_to_review)} file{'s' if len(result.routed_to_review) != 1 else ''} routed to _REVIEW")
    if result.skipped:
        print_info(f"{len(result.skipped)} file{'s' if len(result.skipped) != 1 else ''} skipped (already present)")
    if result.copy_failures:
        print_error(f"{len(result.copy_failures)} copy failure{'s' if len(result.copy_failures) != 1 else ''}")
    print_info(f"Log written: {log_path}")
    print_blank()


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _dest_folder(screen_prefix: str, show_root: Path) -> Path:
    return show_root / "Media" / screen_prefix


def _flat_dest_folder(show_root: Path) -> Path:
    return show_root / "Media" / FLAT_INTAKE_FOLDER


def _dest_key(path: Path) -> str:
    return os.path.normcase(os.path.abspath(str(path)))


def _same_folder(left: Path, right: Path) -> bool:
    return _dest_key(left) == _dest_key(right)


def _path_is_free(path: Path, reserved: set[str]) -> bool:
    return not path.exists() and _dest_key(path) not in reserved


def _unique_review_path(dest: Path, reserved: set[str] | None = None) -> Path:
    """Return dest if it is free, else append _2/_3/... until a free name is found."""
    taken = reserved if reserved is not None else set()
    if _path_is_free(dest, taken):
        return dest
    stem, suffix, parent = dest.stem, dest.suffix, dest.parent
    counter = 2
    while True:
        candidate = parent / f"{stem}_{counter}{suffix}"
        if _path_is_free(candidate, taken):
            return candidate
        counter += 1


def _sequence_renamed_name(filename: str, number: int) -> str:
    """Insert _N before the frame digits so the frames stay one sequence."""
    path = Path(filename)
    match = _SEQUENCE_FRAME_RE.match(path.stem)
    if not match:
        return f"{path.stem}_{number}{path.suffix}"
    return f"{match.group(1)}_{number}_{match.group(2)}{path.suffix}"


def _record_source_sigs(plan: FilePlan) -> None:
    sigs: dict[str, tuple[int, int] | None] = {}
    for src in _source_paths_for_plan(plan):
        try:
            stat = src.stat()
            sigs[str(src)] = (stat.st_size, stat.st_mtime_ns)
        except OSError:
            sigs[str(src)] = None
    plan.source_sigs = sigs


def _claim_item(
    plan: FilePlan,
    source: Path,
    destination: Path,
    reserved: set[str],
    *,
    skip: bool,
    note: str | None = None,
) -> None:
    plan.copy_items.append(CopyItem(source, destination, skip=skip, note=note))
    reserved.add(_dest_key(destination))


def _identical_note(folder_name: str, match: Match) -> str:
    if match is Match.HASH_IDENTICAL:
        return f"Already in {folder_name} and identical (checked by content)."
    return f"Already in {folder_name} and identical (same size and modified time)."


def _review_rename_warning(existing_name: str, new_name: str, *, same_size: bool) -> str:
    if same_size:
        return (
            f'A file named "{existing_name}" is already in _REVIEW with the same size, '
            f'but the contents are different. This one will be saved as "{new_name}". '
            "Nothing is overwritten."
        )
    return (
        f'A different file named "{existing_name}" is already in _REVIEW. '
        f'This one will be saved as "{new_name}". Nothing is overwritten.'
    )


def _screen_conflict_failure(
    folder_name: str,
    existing_name: str,
    new_name: str,
    *,
    same_size: bool,
) -> str:
    if same_size:
        return (
            f'{folder_name} already has a file with this name and the same size, '
            f'but the contents are different. Sent to _REVIEW as "{new_name}" '
            "so nothing is overwritten."
        )
    return (
        f'{folder_name} already has "{existing_name}" with different contents. '
        f'This delivery goes to _REVIEW as "{new_name}"; the file in {folder_name} is untouched.'
    )


def _apply_existing_file_check(
    plan: FilePlan,
    source_path: Path,
    show_root: Path,
    reserved: set[str] | None = None,
) -> FilePlan:
    """Prevent overwrites. Name kept so older call sites stay valid."""
    if reserved is None:
        reserved = set()
    return _resolve_destination(plan, show_root, reserved)


def _finish_plan(plan: FilePlan, show_root: Path, reserved: set[str]) -> FilePlan:
    _record_source_sigs(plan)
    if len(plan.sequence_paths) >= 2:
        return _resolve_sequence(plan, show_root, reserved)
    return _resolve_destination(plan, show_root, reserved)


def _resolve_destination(plan: FilePlan, show_root: Path, reserved: set[str]) -> FilePlan:
    """Choose the final destination for a single file and record a copy item."""
    if plan.specs and not plan.sequence_paths:
        plan.media_kind = plan.specs.media_kind
    plan.copy_items = []
    source = plan.source_path
    dest = plan.destination_path
    review_dir = show_root / "Media" / "_REVIEW"
    going_to_review = _same_folder(dest.parent, review_dir)

    if not dest.exists() and _dest_key(dest) in reserved:
        # Another file in this delivery already claimed the name. Leave both
        # pointing here so the duplicate pass can send every copy to _REVIEW.
        plan.copy_items = [CopyItem(source, dest, skip=False)]
        return plan

    if not dest.exists():
        plan.destination_path = dest
        _claim_item(plan, source, dest, reserved, skip=False)
        return plan

    match = files_match(source, dest)
    if match is not Match.DIFFERENT:
        plan.action = Action.SKIP_IDENTICAL
        plan.infos.append(_identical_note(dest.parent.name, match))
        plan.destination_path = dest
        _claim_item(plan, source, dest, reserved, skip=True)
        return plan

    same_size = source.stat().st_size == dest.stat().st_size
    if going_to_review:
        renamed = _unique_review_path(dest, reserved)
        plan.destination_path = renamed
        plan.warnings.append(
            _review_rename_warning(dest.name, renamed.name, same_size=same_size)
        )
        _claim_item(plan, source, renamed, reserved, skip=False)
        return plan

    renamed = _unique_review_path(review_dir / source.name, reserved)
    plan.action = Action.ROUTE_TO_REVIEW
    plan.destination_path = renamed
    plan.failures.append(
        _screen_conflict_failure(
            dest.parent.name,
            dest.name,
            renamed.name,
            same_size=same_size,
        )
    )
    _claim_item(plan, source, renamed, reserved, skip=False)
    return plan


def _sequence_destination_names(
    frame_names: list[str],
    folder: Path,
    reserved: set[str],
    *,
    force_review_rename: bool,
) -> list[Path]:
    """Pick one shared suffix so every frame of a sequence lands together."""
    original = [folder / name for name in frame_names]
    if not force_review_rename and all(_path_is_free(path, reserved) for path in original):
        return original
    number = 2
    while number < 10000:
        renamed = [folder / _sequence_renamed_name(name, number) for name in frame_names]
        if all(_path_is_free(path, reserved) for path in renamed):
            return renamed
        number += 1
    raise RuntimeError("Could not find a free name for this image sequence")


def _resolve_sequence(plan: FilePlan, show_root: Path, reserved: set[str]) -> FilePlan:
    """One decision for every frame. A single different frame renames the whole sequence."""
    plan.copy_items = []
    frames = list(plan.sequence_paths)
    intended_dir = plan.destination_path.parent
    review_dir = show_root / "Media" / "_REVIEW"
    comparisons: list[tuple[Path, Path, Match | None]] = []
    any_different = False
    any_missing = False
    any_hash = False
    for frame in frames:
        dest = intended_dir / frame.name
        if not dest.exists():
            comparisons.append((frame, dest, None))
            any_missing = True
            continue
        match = files_match(frame, dest)
        comparisons.append((frame, dest, match))
        if match is Match.DIFFERENT:
            any_different = True
        elif match is Match.HASH_IDENTICAL:
            any_hash = True

    if any_different:
        same_size = False
        existing_name = frames[0].name
        for frame, dest, match in comparisons:
            if match is Match.DIFFERENT:
                existing_name = dest.name
                try:
                    same_size = frame.stat().st_size == dest.stat().st_size
                except OSError:
                    same_size = False
                break
        destinations = _sequence_destination_names(
            [frame.name for frame in frames],
            review_dir,
            reserved,
            force_review_rename=True,
        )
        plan.action = Action.ROUTE_TO_REVIEW
        plan.destination_path = destinations[0]
        going_to_review = _same_folder(intended_dir, review_dir)
        if going_to_review:
            plan.warnings.append(
                _review_rename_warning(existing_name, destinations[0].name, same_size=same_size)
            )
        else:
            plan.failures.append(
                _screen_conflict_failure(
                    intended_dir.name,
                    existing_name,
                    destinations[0].name,
                    same_size=same_size,
                )
            )
        for frame, dest in zip(frames, destinations):
            _claim_item(plan, frame, dest, reserved, skip=False)
        return plan

    if not any_missing:
        plan.action = Action.SKIP_IDENTICAL
        folder_name = intended_dir.name
        kind = Match.HASH_IDENTICAL if any_hash else Match.QUICK_IDENTICAL
        plan.infos.append(_identical_note(folder_name, kind))
        plan.destination_path = comparisons[0][1]
        for frame, dest, _match in comparisons:
            _claim_item(plan, frame, dest, reserved, skip=True)
        return plan

    present = sum(1 for _frame, _dest, match in comparisons if match is not None)
    copying = len(frames) - present
    if present:
        plan.infos.append(
            f"{present} of {len(frames)} frames already present and identical; "
            f"copying the other {copying}"
        )
    plan.destination_path = comparisons[0][1]
    for frame, dest, match in comparisons:
        _claim_item(plan, frame, dest, reserved, skip=match is not None)
    return plan


def _location_label(path: Path, source_root: Path) -> str:
    try:
        relative = path.parent.resolve().relative_to(source_root.resolve())
    except ValueError:
        relative = path.parent
    text = str(relative)
    if text == ".":
        return "the delivery folder"
    return text.replace("/", "\\") + "\\"


def _reroute_duplicate_names(
    plans: list[FilePlan],
    source_root: Path,
    show_root: Path,
    reserved: set[str],
) -> None:
    """Send every copy of a repeated destination to _REVIEW. None of them wins."""
    groups: dict[str, list[FilePlan]] = {}
    for plan in plans:
        if plan.action in (Action.SKIP_IDENTICAL, Action.HOLD):
            continue
        seen_in_plan: set[str] = set()
        for item in plan.copy_items:
            if item.skip:
                continue
            key = _dest_key(item.destination)
            if key in seen_in_plan:
                continue
            seen_in_plan.add(key)
            groups.setdefault(key, [])
            if plan not in groups[key]:
                groups[key].append(plan)

    duplicate_groups = [members for members in groups.values() if len(members) >= 2]
    if not duplicate_groups:
        return

    duplicate_ids = {id(plan) for members in duplicate_groups for plan in members}
    ordered = [plan for plan in plans if id(plan) in duplicate_ids]
    for plan in ordered:
        for item in plan.copy_items:
            reserved.discard(_dest_key(item.destination))
        plan.copy_items = []

    # A message may name only the other folders that share THIS filename.
    siblings: dict[int, list[FilePlan]] = {}
    for members in duplicate_groups:
        for plan in members:
            bucket = siblings.setdefault(id(plan), [])
            seen = {id(other) for other in bucket}
            for other in members:
                if other is plan or id(other) in seen:
                    continue
                seen.add(id(other))
                bucket.append(other)

    review_dir = show_root / "Media" / "_REVIEW"
    for plan in ordered:
        others = [
            _location_label(other.source_path, source_root)
            for other in siblings.get(id(plan), [])
        ]
        # Keep the first mention of each folder, in plan order.
        unique_others: list[str] = []
        for label in others:
            if label not in unique_others:
                unique_others.append(label)
        also = ", ".join(unique_others)
        filename = plan.source_path.name
        plan.failures.append(
            f'Duplicate filename in this delivery: "{filename}" also appears in {also}. '
            "All copies were sent to _REVIEW so nothing is overwritten. "
            "Decide which one to keep."
        )
        plan.action = Action.ROUTE_TO_REVIEW
        plan.warnings = [
            warning for warning in plan.warnings if not warning.startswith("A different file named")
            and "already in _REVIEW" not in warning
        ]
        if len(plan.sequence_paths) >= 2:
            destinations = _sequence_destination_names(
                [frame.name for frame in plan.sequence_paths],
                review_dir,
                reserved,
                force_review_rename=False,
            )
            plan.destination_path = destinations[0]
            for frame, dest in zip(plan.sequence_paths, destinations):
                _claim_item(plan, frame, dest, reserved, skip=False)
        else:
            dest = _unique_review_path(review_dir / plan.source_path.name, reserved)
            plan.destination_path = dest
            _claim_item(plan, plan.source_path, dest, reserved, skip=False)


def _media_dest_label(destination: Path, show_root: Path) -> str:
    media = show_root / "Media"
    try:
        relative = destination.resolve().relative_to(media.resolve())
    except (ValueError, OSError):
        return str(destination.parent)
    parent = relative.parent.name if str(relative.parent) not in ("", ".") else destination.parent.name
    return f"Media\\{parent}\\"


_LEGACY_TEMP_EXTENSIONS = {
    ".mov", ".mp4", ".mxf", ".avi", ".mkv", ".wmv", ".mpg", ".mpeg",
    ".jpg", ".jpeg", ".png", ".tga", ".tif", ".tiff", ".exr",
}


def _is_our_temp_file(path: Path) -> bool:
    name = path.name
    if name.endswith(".smit-part"):
        return True
    if not name.endswith(".tmp"):
        return False
    stem = name[: -len(".tmp")]
    return Path(stem).suffix.lower() in _LEGACY_TEMP_EXTENSIONS


def _cleanup_own_temp_files(plans: list[FilePlan]) -> None:
    """Delete only our part files in folders this run will write to."""
    folders: set[Path] = set()
    for plan in plans:
        ensure_copy_items(plan)
        for item in plan.copy_items:
            folders.add(item.destination.parent)
    for folder in folders:
        if not folder.is_dir():
            continue
        for entry in folder.iterdir():
            if entry.is_file() and _is_our_temp_file(entry):
                try:
                    entry.unlink()
                except OSError:
                    pass


def ensure_copy_items(plan: FilePlan) -> list[CopyItem]:
    """Fill copy_items when a plan was built without them."""
    if plan.copy_items:
        return plan.copy_items
    sources = _source_paths_for_plan(plan)
    skip = plan.action == Action.SKIP_IDENTICAL
    if len(sources) <= 1:
        plan.copy_items = [CopyItem(sources[0], plan.destination_path, skip=skip)]
        return plan.copy_items
    parent = plan.destination_path.parent
    if plan.destination_path.name == plan.source_path.name:
        plan.copy_items = [CopyItem(src, parent / src.name, skip=skip) for src in sources]
    else:
        plan.copy_items = [CopyItem(src, plan.destination_path, skip=skip) for src in sources]
    return plan.copy_items


def _is_inside_media(destination: Path, media: Path) -> bool:
    try:
        relative = destination.resolve().relative_to(media)
    except (ValueError, OSError):
        return False
    return str(relative) not in ("", ".")


def preflight_plans(plans: list[FilePlan], show_root: Path) -> dict[int, str]:
    """Refuse destinations outside Media. Per-plan problems are returned, not raised.

    A plan in the returned map must not be copied. The rest of the delivery continues.
    """
    media = (show_root / "Media").resolve()
    for plan in plans:
        ensure_copy_items(plan)
        for item in plan.copy_items:
            if not _is_inside_media(item.destination, media):
                raise PlanRejected(
                    "This plan points outside the show's Media folder and was refused."
                )
    failed: dict[int, str] = {}
    for plan in plans:
        reason = _plan_state_problem(plan)
        if reason:
            failed[id(plan)] = reason
    return failed


def _plan_state_problem(plan: FilePlan) -> str | None:
    for src in _source_paths_for_plan(plan):
        signature = plan.source_sigs.get(str(src))
        try:
            stat = src.stat()
        except OSError:
            return (
                "The source file disappeared (is it still syncing?). "
                "It was not copied. Run the scan again."
            )
        if signature is None or (stat.st_size, stat.st_mtime_ns) != signature:
            return (
                "This file changed after the scan — it may still be syncing. "
                "It was not copied. Run the scan again."
            )
    for item in plan.copy_items:
        exists = item.destination.exists()
        if item.skip:
            if not exists or files_match(item.source, item.destination) is Match.DIFFERENT:
                return (
                    "The destination changed after the scan, so nothing was overwritten. "
                    "Run the scan again."
                )
            continue
        if exists:
            return (
                f"A file with this name appeared in {item.destination.parent.name} after the scan, "
                "so it was not copied. Nothing was overwritten. Run the scan again."
            )
    return None


def _copy_planned_items(
    plans: list[FilePlan],
    show_root: Path,
    preflight_failures: dict[int, str],
    *,
    waiting_ids: set[int] | None = None,
    progress: ExecuteProgressCallback | None,
    announce: bool = True,
) -> ExecutionResult:
    del show_root
    result = ExecutionResult()
    held = waiting_ids or set()

    def _emit(event: CopyProgressEvent) -> None:
        if progress is not None:
            progress(event)

    work: list[tuple[FilePlan, CopyItem]] = []
    for plan in plans:
        ensure_copy_items(plan)
        if plan.action is Action.HOLD or id(plan) in held or id(plan) in preflight_failures:
            continue
        for item in plan.copy_items:
            if not item.skip:
                work.append((plan, item))
    file_total = len(work)
    job_bytes_total = sum(_path_size(item.source) for _plan, item in work)
    files_done = 0
    job_bytes_copied = 0

    for plan in plans:
        if plan.action is Action.HOLD or id(plan) in held:
            reason = STILL_BEING_WRITTEN
            representative = plan.source_path
            if representative not in result.waiting:
                result.waiting.append(representative)
            for item in plan.copy_items:
                result.items.append(
                    ItemOutcome(item.source, item.destination, "waiting", reason)
                )
            _emit(
                CopyProgressEvent(
                    files_done=files_done,
                    files_total=file_total,
                    filename=representative.name,
                    status="waiting",
                    message=reason,
                    job_bytes_copied=job_bytes_copied,
                    job_bytes_total=job_bytes_total,
                )
            )
            if announce:
                print(
                    f"  {representative.name} ... "
                    f"{Fore.YELLOW}WAITING{Style.RESET_ALL} — {reason}"
                )
            continue

        if id(plan) in preflight_failures:
            reason = preflight_failures[id(plan)]
            representative = plan.source_path
            result.copy_failures.append((representative, reason))
            for item in plan.copy_items:
                result.items.append(
                    ItemOutcome(item.source, item.destination, "failed", reason)
                )
            _emit(
                CopyProgressEvent(
                    files_done=files_done,
                    files_total=file_total,
                    filename=representative.name,
                    status="failed",
                    message=reason,
                    job_bytes_copied=job_bytes_copied,
                    job_bytes_total=job_bytes_total,
                )
            )
            print(f"  {representative.name} ... {Fore.RED}FAILED{Style.RESET_ALL} — {reason}")
            continue

        for item in plan.copy_items:
            if item.skip:
                result.skipped.append(item.destination)
                result.items.append(
                    ItemOutcome(item.source, item.destination, "skipped", item.note)
                )
                _emit(
                    CopyProgressEvent(
                        files_done=files_done,
                        files_total=file_total,
                        filename=item.source.name,
                        status="skipped",
                        job_bytes_copied=job_bytes_copied,
                        job_bytes_total=job_bytes_total,
                    )
                )
                continue

            file_bytes = _path_size(item.source)

            def _on_bytes(copied: int, total: int, *, _item: CopyItem = item) -> None:
                _emit(
                    CopyProgressEvent(
                        files_done=files_done,
                        files_total=file_total,
                        filename=_item.source.name,
                        status="copying",
                        bytes_copied=copied,
                        bytes_total=total,
                        job_bytes_copied=job_bytes_copied + copied,
                        job_bytes_total=job_bytes_total,
                    )
                )

            if announce:
                print(f"  Copying {item.source.name}...", end=" ", flush=True)
            outcome = atomic_copy(item.source, item.destination, progress=_on_bytes)
            if not outcome:
                reason = outcome.reason or "The copy did not finish. Details are in the log."
                result.copy_failures.append((item.source, reason))
                result.items.append(
                    ItemOutcome(item.source, item.destination, "failed", reason)
                )
                _emit(
                    CopyProgressEvent(
                        files_done=files_done,
                        files_total=file_total,
                        filename=item.source.name,
                        status="failed",
                        message=reason,
                        bytes_copied=0,
                        bytes_total=file_bytes,
                        job_bytes_copied=job_bytes_copied,
                        job_bytes_total=job_bytes_total,
                    )
                )
                failed = f"{Fore.RED}FAILED{Style.RESET_ALL} — {reason}"
                if announce:
                    print(failed)
                else:
                    print(f"  {item.source.name} ... {failed}")
                continue

            files_done += 1
            job_bytes_copied += file_bytes
            if plan.action == Action.ROUTE_TO_REVIEW:
                result.routed_to_review.append(item.destination)
                item_outcome = "routed_to_review"
            else:
                result.copied.append(item.destination)
                item_outcome = "copied"
            result.items.append(ItemOutcome(item.source, item.destination, item_outcome))
            _emit(
                CopyProgressEvent(
                    files_done=files_done,
                    files_total=file_total,
                    filename=item.source.name,
                    status="done",
                    bytes_copied=file_bytes,
                    bytes_total=file_bytes,
                    job_bytes_copied=job_bytes_copied,
                    job_bytes_total=job_bytes_total,
                )
            )
            if announce:
                print(f"{Fore.GREEN}done{Style.RESET_ALL}")

    return result


def _apply_validation_level(
    level: str,
    message: str,
    warnings: list[str],
    failures: list[str],
    *,
    flat_mode: bool = False,
) -> None:
    """Apply a strictness level to warnings/failures lists."""
    if level == "ignore":
        return
    if flat_mode:
        if level in ("strict", "warn", "info"):
            warnings.append(message)
        return
    if level == "strict":
        failures.append(message)
    else:
        warnings.append(message)


def _is_show_token_problem(message: str) -> bool:
    lower = message.lower()
    return "show token" in lower


def _is_screen_problem(message: str) -> bool:
    lower = message.lower()
    return (
        "not a valid screen" in lower
        or "not a valid prefix" in lower
        or "no recognisable screen" in lower
        or "unrecognised scr prefix" in lower
    )


def validate_filename(
    parsed: ParseResult,
    config: ShowConfig,
    warnings: list[str],
    failures: list[str],
    *,
    flat_mode: bool = False,
) -> None:
    """Apply filename strictness rules. Modifies warnings/failures in place."""
    if isinstance(parsed, NoMatch):
        level = strictness_level(config, "filename_convention")
        _apply_validation_level(
            level,
            "Filename does not match convention",
            warnings,
            failures,
            flat_mode=flat_mode,
        )
        for problem in parsed.problems:
            _apply_validation_level(
                level,
                problem,
                warnings,
                failures,
                flat_mode=flat_mode,
            )
        return

    if isinstance(parsed, PartialMatch):
        screen_prefix = parsed.screen_prefix
        screen_valid = is_valid_screen_prefix(screen_prefix, config)
        for problem in parsed.problems:
            if _is_show_token_problem(problem):
                level = strictness_level(config, "show_token")
            elif _is_screen_problem(problem) or not screen_valid:
                level = strictness_level(config, "screen_id")
            else:
                level = strictness_level(config, "filename_format")
            _apply_validation_level(
                level,
                problem,
                warnings,
                failures,
                flat_mode=flat_mode,
            )
        if not screen_valid and not any(_is_screen_problem(p) for p in parsed.problems):
            _apply_validation_level(
                strictness_level(config, "screen_id"),
                f"'{screen_prefix}' is not a valid screen token for this show",
                warnings,
                failures,
                flat_mode=flat_mode,
            )
        return

    if isinstance(parsed, FullMatch):
        screen_prefix = parsed.parsed.screen_prefix
        if re.match(r"^SCR\d{2}$", screen_prefix) and find_screen(config, screen_prefix) is None:
            _apply_validation_level(
                strictness_level(config, "screen_id"),
                f"Screen '{screen_prefix}' is not in config",
                warnings,
                failures,
                flat_mode=flat_mode,
            )


def _filename_action(
    failures: list[str],
    warnings: list[str],
    screen_routable: bool,
) -> Action:
    """Choose copy action for a partial filename match with routable screen."""
    if failures or not screen_routable:
        return Action.ROUTE_TO_REVIEW
    if warnings:
        return Action.COPY_WITH_WARNING
    return Action.COPY


def _screens_matching_resolution(
    specs: MediaSpecs,
    config: ShowConfig,
) -> list[str]:
    """Return screen ids whose configured resolution matches the probed file dimensions."""
    if not specs.width or not specs.height:
        return []
    matches: list[str] = []
    for screen in config.screens:
        if screen.size is None:
            continue
        expected_w, expected_h = screen.size
        if specs.width == expected_w and specs.height == expected_h:
            matches.append(screen.id)
    return matches


def _resolved_codec_id(specs: MediaSpecs) -> str | None:
    if specs.codec_id:
        return specs.codec_id
    return identify_codec(specs.codec_name, specs.profile, specs.codec_tag)


def _report_media_signals(
    specs: MediaSpecs,
    warnings: list[str],
    infos: list[str] | None,
) -> None:
    """Alpha and bit depth are info. Variable frame rate is a warning.

    No config key covers alpha, so it never changes the action. VFR is always
    a warning for video, including when frame-rate strictness is ignore.
    """
    if infos is not None:
        line = picture_info_line(
            pix_fmt=specs.pix_fmt,
            bit_depth=specs.bit_depth,
            has_alpha=specs.has_alpha,
            codec_id=_resolved_codec_id(specs),
            codec_label=specs.codec_label,
            bit_depth_label=specs.bit_depth_label,
        )
        if line and line not in infos:
            infos.append(line)
    if is_still_media_kind(specs.media_kind):
        return
    reason = specs.vfr_reason
    if reason is None and specs.variable_frame_rate:
        reason = (
            "This file looks like variable frame rate. Playback may stutter."
        )
    if reason and reason not in warnings:
        warnings.append(reason)


def _check_codec(
    specs: MediaSpecs,
    config: ShowConfig,
    warnings: list[str],
    failures: list[str],
    _apply: Callable[[str, str], None],
) -> None:
    """Route on the identified codec id. Stills never reach this."""
    identifier = _resolved_codec_id(specs)
    label = specs.codec_label
    if identifier is None or identifier not in config.expected_codecs:
        _apply(
            config.validation_strictness["codec"],
            codec_rejection_message(
                identifier=identifier,
                label=label,
                codec_name=specs.codec_name,
                profile=specs.profile,
                codec_tag=specs.codec_tag,
            ),
        )
        return
    if identifier not in config.preferred_codecs:
        _apply(
            config.validation_strictness["codec_flavor"],
            codec_flavor_message(identifier, label),
        )


def validate_file_specs_flat(
    specs: MediaSpecs,
    config: ShowConfig,
    warnings: list[str],
    failures: list[str],
    infos: list[str] | None = None,
) -> None:
    """Validate specs against the union of all configured screen profiles."""
    _report_media_signals(specs, warnings, infos)
    if is_still_media_kind(specs.media_kind):
        _validate_still_image_specs(
            specs, config, warnings, failures, flat_mode=True,
        )
        return

    strictness = config.validation_strictness

    def _apply(level: str, message: str) -> None:
        if level == "ignore":
            return
        if level == "strict":
            failures.append(message)
        else:
            warnings.append(message)

    if not config.screens:
        _apply(strictness["screen_id"], "No screens configured")
        return

    if specs.width and specs.height:
        if not _screens_matching_resolution(specs, config):
            _apply(
                strictness["resolution"],
                f"Resolution {specs.width}x{specs.height} does not match any configured screen",
            )

    screen_specs = [
        (screen, effective_specs_for_screen(screen, config))
        for screen in config.screens
    ]

    if specs.framerate is not None:
        valid_rates = [
            eff.framerate for _, eff in screen_specs if eff.framerate is not None
        ]
        if valid_rates and not any(
            abs(specs.framerate - rate) <= 0.01 for rate in valid_rates
        ):
            rates_label = ", ".join(f"{rate:g}" for rate in sorted(set(valid_rates)))
            _apply(
                strictness["framerate"],
                f"Framerate is {specs.framerate:.3f}; configured screens expect "
                f"one of ({rates_label})",
            )

    if specs.color_space:
        valid_spaces = [
            eff.color_space for _, eff in screen_specs if eff.color_space is not None
        ]
        if valid_spaces and specs.color_space not in valid_spaces:
            spaces_label = ", ".join(sorted(set(valid_spaces)))
            _apply(
                strictness["color_space"],
                f"Color space is '{specs.color_space}'; configured screens allow "
                f"one of ({spaces_label})",
            )

    if specs.color_range:
        valid_ranges = [
            eff.color_range for _, eff in screen_specs if eff.color_range is not None
        ]
        if valid_ranges and specs.color_range not in valid_ranges:
            ranges_label = ", ".join(sorted(set(valid_ranges)))
            _apply(
                strictness["color_range"],
                f"Color range is '{specs.color_range}'; configured screens allow "
                f"one of ({ranges_label})",
            )

    if specs.audio_sample_rate is not None:
        valid_rates = [
            eff.audio_sample_rate
            for _, eff in screen_specs
            if eff.audio_sample_rate is not None
        ]
        if valid_rates and specs.audio_sample_rate not in valid_rates:
            rates_label = ", ".join(str(rate) for rate in sorted(set(valid_rates)))
            _apply(
                strictness["audio_sample_rate"],
                f"Audio sample rate is {specs.audio_sample_rate} Hz; configured screens "
                f"expect one of ({rates_label}) Hz",
            )

    if specs.audio_channels is not None:
        valid_channels = [
            eff.audio_channels
            for _, eff in screen_specs
            if eff.audio_channels is not None
        ]
        if valid_channels and specs.audio_channels not in valid_channels:
            channels_label = ", ".join(str(ch) for ch in sorted(set(valid_channels)))
            _apply(
                strictness["audio_channels"],
                f"Audio channels: {specs.audio_channels}; configured screens expect "
                f"one of ({channels_label})",
            )

    _check_codec(specs, config, warnings, failures, _apply)


def validate_file_specs(
    specs: MediaSpecs,
    config: ShowConfig,
    warnings: list[str],
    failures: list[str],
    *,
    parsed: ParsedFilename | None = None,
    target_screen_id: str | None = None,
    infos: list[str] | None = None,
) -> None:
    """Fill warnings/failures based on spec comparison. Modifies lists in place."""
    _report_media_signals(specs, warnings, infos)
    if is_still_media_kind(specs.media_kind):
        _validate_still_image_specs(
            specs,
            config,
            warnings,
            failures,
            parsed=parsed,
            target_screen_id=target_screen_id,
        )
        return

    strictness = config.validation_strictness

    def _apply(level: str, message: str) -> None:
        if level == "ignore":
            return
        if level == "strict":
            failures.append(message)
        else:
            warnings.append(message)

    if target_screen_id is not None:
        screen_cfg = find_screen(config, target_screen_id)
        label = target_screen_id
        if screen_cfg is None:
            _apply(strictness["screen_id"], f"Screen '{target_screen_id}' is not in config")
            expected = config.expected_specs
        else:
            expected = effective_specs_for_screen(screen_cfg, config)
            if screen_cfg.size and specs.width and specs.height:
                expected_w, expected_h = screen_cfg.size
                if specs.width != expected_w or specs.height != expected_h:
                    _apply(
                        strictness["resolution"],
                        f"Resolution is {specs.width}x{specs.height}, {label} expects {screen_cfg.resolution}",
                    )
    elif parsed is not None:
        prefix = parsed.screen_prefix
        if re.match(r"^SCR\d{2}$", prefix):
            screen_cfg = find_screen(config, prefix)
            if screen_cfg is None:
                _apply(strictness["screen_id"], f"Screen '{prefix}' is not in config")
                expected = config.expected_specs
            else:
                expected = effective_specs_for_screen(screen_cfg, config)
                if screen_cfg.size and specs.width and specs.height:
                    expected_w, expected_h = screen_cfg.size
                    if specs.width != expected_w or specs.height != expected_h:
                        _apply(
                            strictness["resolution"],
                            f"Resolution is {specs.width}x{specs.height}, expected {screen_cfg.resolution}",
                        )
        elif prefix == "SCRall":
            expected = config.expected_specs
            if specs.width and specs.height:
                match = any(
                    s.size == (specs.width, specs.height)
                    for s in config.screens
                    if s.size
                )
                if not match:
                    _apply(
                        strictness["resolution"],
                        f"Resolution {specs.width}x{specs.height} does not match any configured screen",
                    )
        else:
            expected = config.expected_specs
    else:
        expected = config.expected_specs

    # Framerate
    if specs.framerate is not None and expected.framerate is not None:
        if abs(specs.framerate - expected.framerate) > 0.01:
            label = target_screen_id or (parsed.screen_prefix if parsed else "show")
            _apply(
                strictness["framerate"],
                f"Framerate is {specs.framerate:.3f}, {label} expects {expected.framerate}",
            )

    _check_codec(specs, config, warnings, failures, _apply)

    if specs.color_space and expected.color_space is not None and specs.color_space != expected.color_space:
        _apply(
            strictness["color_space"],
            f"Color space is '{specs.color_space}', expected '{expected.color_space}'",
        )

    if specs.color_range and expected.color_range is not None and specs.color_range != expected.color_range:
        _apply(
            strictness["color_range"],
            f"Color range is '{specs.color_range}', expected '{expected.color_range}'",
        )

    if specs.audio_sample_rate is not None and expected.audio_sample_rate is not None \
            and specs.audio_sample_rate != expected.audio_sample_rate:
        _apply(
            strictness["audio_sample_rate"],
            f"Audio sample rate is {specs.audio_sample_rate} Hz, expected {expected.audio_sample_rate} Hz",
        )

    if specs.audio_channels is not None and expected.audio_channels is not None \
            and specs.audio_channels != expected.audio_channels:
        _apply(
            strictness["audio_channels"],
            f"Audio channels: {specs.audio_channels}, expected {expected.audio_channels}",
        )


def _validate_specs(
    parsed: ParsedFilename,
    specs: MediaSpecs,
    config: ShowConfig,
    warnings: list[str],
    failures: list[str],
) -> None:
    """Backward-compatible wrapper for routed intake validation."""
    validate_file_specs(specs, config, warnings, failures, parsed=parsed)


def _print_file_plan_line(plan: FilePlan) -> None:
    """Print one color-coded line for a file in the plan report."""
    filename = plan.source_path.name
    size_str = format_filesize(plan.source_path.stat().st_size)

    if plan.action is Action.HOLD:
        dest_label = LEFT_IN_DROP
    else:
        try:
            rel_dest = plan.destination_path.relative_to(plan.destination_path.parents[2])
            dest_label = f"Media\\{plan.destination_path.parent.name}\\"
        except (ValueError, IndexError):
            dest_label = str(plan.destination_path.parent)

    if plan.action == Action.COPY:
        prefix = f"{Fore.GREEN}  ✓ COPY    {Style.RESET_ALL}"
    elif plan.action == Action.COPY_WITH_WARNING:
        prefix = f"{Fore.YELLOW}  ⚠ COPY    {Style.RESET_ALL}"
    elif plan.action == Action.ROUTE_TO_REVIEW:
        prefix = f"{Fore.RED}  ✗ REVIEW  {Style.RESET_ALL}"
    elif plan.action == Action.HOLD:
        prefix = f"{Fore.YELLOW}  ~ WAIT    {Style.RESET_ALL}"
    else:  # SKIP_IDENTICAL
        prefix = f"{Fore.CYAN}{Style.DIM}  • SKIP    {Style.RESET_ALL}"

    print(f"{prefix}{filename:50s} ({size_str:>8s})  {dest_label}")

    indent = "               "
    for info in plan.infos:
        print(f"{Fore.CYAN}{indent}INFO: {info}{Style.RESET_ALL}")
    for w in plan.warnings:
        print(f"{Fore.YELLOW}{indent}WARN: {w}{Style.RESET_ALL}")
    for f_ in plan.failures:
        print(f"{Fore.RED}{indent}FAIL: {f_}{Style.RESET_ALL}")
    if plan.version_conflict:
        ci = plan.version_conflict
        active = ", ".join(f"v{p.version:02d}" for p in ci.existing_versions)
        print(f"{Style.DIM}{indent}Replaces {active} (will coexist){Style.RESET_ALL}")
