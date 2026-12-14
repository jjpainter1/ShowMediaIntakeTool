"""Non-interactive intake commands.

The interactive menu stays in cli_intake.py. This module only parses a
command line, calls the same intake functions, and prints what they decided.
It never opens a dialog, an editor, or a prompt, and it does not touch the
recent-shows list.
"""

from __future__ import annotations

import argparse
import json
import logging
import shutil
import sys
import textwrap
from pathlib import Path

from modules.config import (
    ConfigError,
    is_v1_config,
    load_config,
    read_config_dict,
)
from modules.console_ui import print_blank, print_error, print_info, print_success, print_warning
from modules.ffprobe_wrapper import check_ffprobe_available
from modules.file_stability import LEFT_IN_DROP, STILL_BEING_WRITTEN
from modules.intake import (
    Action,
    ExecutionResult,
    FilePlan,
    PlanRejected,
    append_to_delivery_log,
    build_intake_plan,
    execute_plan,
    write_intake_log,
)
from modules.intake_lock import IntakeBusyError
from modules.logsetup import configure_logging, user_message_for_unexpected

EXIT_OK = 0
EXIT_USAGE = 1
EXIT_CONFIG = 2
EXIT_BUSY = 3
EXIT_COPY_FAILED = 4
EXIT_NEED_YES = 5
EXIT_REVIEW = 6

EXIT_HELP = """\
exit codes:
  0  finished (files sent to _REVIEW still count as success)
  1  bad arguments, or a folder that is missing or inside Media
  2  show_config.json is missing, v1, or not valid
  3  another copy is already running into this show
  4  one or more files failed to copy, or the copy was refused
  5  the plan is ready, but --yes was not given, so nothing was copied
  6  a file went to _REVIEW and --fail-on-review was passed
If several apply, a failed copy (4) is reported ahead of _REVIEW (6).
--dry-run never copies, even when --yes is also passed.
"""

_ACTION_WORDS = {
    Action.COPY: "Copy",
    Action.COPY_WITH_WARNING: "Copy, with a warning",
    Action.ROUTE_TO_REVIEW: "Send to _REVIEW",
    Action.SKIP_IDENTICAL: "Already delivered, skip",
    Action.HOLD: "Still writing",
}


class CliParser(argparse.ArgumentParser):
    """Usage errors exit 1. argparse's own default is 2, which we use for config."""

    def error(self, message: str) -> None:
        self.print_usage(sys.stderr)
        print(f"error: {message}", file=sys.stderr)
        raise SystemExit(EXIT_USAGE)


def build_parser(version: str) -> CliParser:
    parser = CliParser(
        prog="cli_intake.py",
        description=(
            "Copy a delivery into a show without the menu. "
            "Run with no arguments for the usual interactive tool."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=EXIT_HELP,
    )
    parser.add_argument("--version", action="version", version=f"Show Media Intake Tool {version}")
    commands = parser.add_subparsers(dest="command", required=True)

    intake = commands.add_parser(
        "intake",
        help="Scan a delivery folder and, with --yes, copy it into the show.",
        description="Scan a delivery folder and, with --yes, copy it into the show.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=EXIT_HELP,
    )
    intake.add_argument("--show", required=True, type=Path, help="Show folder that contains show_config.json.")
    intake.add_argument("--source", required=True, type=Path, help="Delivery folder to scan. Must not be inside the show's Media folder.")
    intake.add_argument("--dry-run", action="store_true", help="Print the plan and copy nothing.")
    intake.add_argument("--yes", action="store_true", help="Copy the files. Without this, intake stops after the plan.")
    intake.add_argument("--json", action="store_true", help="Print one JSON summary on stdout. Sentences go to stderr.")
    intake.add_argument(
        "--verbose",
        action="store_true",
        help="Print every per-file reason. With --json, also print the plan on stderr.",
    )
    intake.add_argument(
        "--log-level",
        default="INFO",
        choices=("DEBUG", "INFO", "WARNING", "ERROR"),
        help="How much detail to write to smit.log (default INFO).",
    )
    intake.add_argument(
        "--fail-on-review",
        action="store_true",
        help="Exit 6 when any file is sent to _REVIEW. Otherwise that is still success.",
    )

    validate = commands.add_parser(
        "validate-config",
        help="Check show_config.json and print any defaults that were filled in.",
        description="Check show_config.json and print any defaults that were filled in.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=EXIT_HELP,
    )
    validate.add_argument("--show", required=True, type=Path, help="Show folder that contains show_config.json.")
    validate.add_argument("--json", action="store_true", help="Print one JSON summary on stdout. Sentences go to stderr.")
    validate.add_argument(
        "--log-level",
        default="INFO",
        choices=("DEBUG", "INFO", "WARNING", "ERROR"),
        help="How much detail to write to smit.log (default INFO).",
    )
    return parser


def run_batch(argv: list[str], *, version: str) -> int:
    """Run one non-interactive command. Returns a documented exit code."""
    configure_logging()
    parser = build_parser(version)
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        code = exc.code
        return int(code) if isinstance(code, int) else EXIT_USAGE

    logging.getLogger("smit").setLevel(getattr(logging, args.log_level))
    saved_stdout = sys.stdout
    if args.json:
        sys.stdout = sys.stderr
    try:
        if args.command == "validate-config":
            code, payload = _validate_config(args.show)
        else:
            code, payload = _intake(args)
    except Exception as exc:
        message = user_message_for_unexpected(exc, "running the command")
        print_blank()
        print_error(message)
        code, payload = EXIT_USAGE, _error_payload(args.command, args.show, message, EXIT_USAGE)
    finally:
        sys.stdout = saved_stdout

    if args.json:
        json.dump(payload, saved_stdout, ensure_ascii=False)
        saved_stdout.write("\n")
        saved_stdout.flush()
    return code


def _error_payload(command: str, show: Path, message: str, code: int) -> dict:
    return {
        "ok": False,
        "exit_code": code,
        "command": command,
        "show": str(show),
        "message": message,
        "config_notes": [],
        "review_count": 0,
        "log_path": None,
        "items": [],
        "results": _empty_results(),
    }


def _empty_results() -> dict:
    return {
        "copied": 0,
        "skipped": 0,
        "routed_to_review": 0,
        "failed": 0,
        "waiting": 0,
        "failures": [],
    }


def _show_root_error(show: Path) -> str | None:
    if not show.exists():
        return f"Show folder not found: {show}"
    if not show.is_dir():
        return f"Show path is not a folder: {show}"
    if not (show / "show_config.json").is_file():
        return f"No show_config.json in {show}. Nothing was changed."
    return None


def _source_error(source: Path, show: Path) -> str | None:
    if not source.exists():
        return f"Delivery folder not found: {source}"
    if not source.is_dir():
        return f"Delivery path is not a folder: {source}"
    media = (show / "Media").resolve()
    try:
        source.resolve().relative_to(media)
    except ValueError:
        return None
    return (
        "The delivery folder is inside this show's Media folder. "
        "Choose a folder that is outside the show. Nothing was copied."
    )


def _load_show_config(show: Path) -> tuple[object | None, str | None]:
    problem = _show_root_error(show)
    if problem:
        return None, problem
    try:
        raw = read_config_dict(show)
    except ConfigError as exc:
        return None, str(exc)
    if isinstance(raw, dict) and is_v1_config(raw):
        return None, (
            "This show config is v1. Run python cli_intake.py with no arguments "
            "to migrate it. Nothing was changed."
        )
    try:
        return load_config(show), None
    except ConfigError as exc:
        return None, str(exc)


def _print_load_notes(config) -> None:
    notes = [note.strip() for note in config.load_notes if note.strip()]
    if not notes:
        return
    defaults = [note for note in notes if "was missing" in note]
    count = len(defaults) if defaults else len(notes)
    noun = "item" if count == 1 else "items"
    print_blank()
    if defaults:
        print_warning(f"This show's config was loaded with default settings for {count} {noun}.")
    else:
        print_warning(f"This show's config was adjusted while loading ({count} {noun}).")
    for note in notes:
        print_warning(note)


def _reasons(plan: FilePlan) -> list[str]:
    """Same reading order as the note column, plus the image-sequence line."""
    sequence = [
        text.strip()
        for text in plan.infos
        if text and text.strip().startswith("Image sequence:")
    ]
    return _counted_reasons(plan) + sequence


_TABLE_INDENT = "  "
_TABLE_GAP = "  "


def _print_plain(text: str) -> None:
    """Print text, swapping characters the console encoding cannot store."""
    try:
        print(text)
    except UnicodeEncodeError:
        encoding = getattr(sys.stdout, "encoding", None) or "ascii"
        print(text.encode(encoding, errors="replace").decode(encoding, errors="replace"))


_ELLIPSIS = "…"
_VERBOSE_FOOTER = "Use --verbose to see every reason."


def _table_width(width: int | None) -> int:
    """Columns for the plan table. Never narrower than 80."""
    if width is None:
        width = shutil.get_terminal_size(fallback=(120, 24)).columns
    if width <= 0:
        width = 120
    return max(80, width)


def _ellipsis_end(text: str, width: int) -> str:
    """Keep the start of text and end with an ellipsis when it does not fit."""
    if width <= 0:
        return ""
    if len(text) <= width:
        return text
    if width == 1:
        return _ELLIPSIS
    return text[: width - 1] + _ELLIPSIS


def _fit_file_label(text: str, width: int) -> str:
    """Truncate a filename at the end. Keep a trailing frame count intact."""
    mark = text.rfind(" (")
    if mark > 0 and text.endswith(" frames)"):
        suffix = text[mark:]
        if len(suffix) < width:
            return _ellipsis_end(text[:mark], width - len(suffix)) + suffix
    return _ellipsis_end(text, width)


def _fit_note(note: str, hint: str, width: int) -> str:
    """First reason, then a '(+N more)' hint, both kept inside the column."""
    if width <= 0:
        return ""
    if not hint:
        return _ellipsis_end(note, width)
    if len(hint) >= width:
        return _ellipsis_end(hint.lstrip(), width)
    body = _ellipsis_end(note, width - len(hint)) if note else ""
    return body + hint


def _line_width(widths: list[int]) -> int:
    return len(_TABLE_INDENT) + sum(widths) + len(_TABLE_GAP) * (len(widths) - 1)


def _fit_widths(natural: list[int], table_width: int) -> list[int]:
    """Shrink columns until one row fits. File name first, then the note."""
    widths = natural[:]
    floors = [16, 6, 8, 12]
    while _line_width(widths) > table_width:
        if widths[0] > floors[0] and (widths[0] >= widths[3] or widths[3] <= floors[3]):
            widths[0] -= 1
        elif widths[3] > floors[3]:
            widths[3] -= 1
        elif widths[2] > floors[2]:
            widths[2] -= 1
        elif widths[1] > floors[1]:
            widths[1] -= 1
        elif widths[0] > 1:
            widths[0] -= 1
        else:
            break
    return widths


def _file_label(plan: FilePlan) -> str:
    name = plan.source_path.name
    count = len(plan.sequence_paths)
    if count >= 2:
        return f"{name} ({count} frames)"
    return name


def _counted_reasons(plan: FilePlan) -> list[str]:
    """Notes in the order an operator should read them.

    A hold or a rejection comes first, then warnings, then picture info.
    The frame-count line already has its own place in the file name.
    """
    hold: list[str] = []
    infos: list[str] = []
    for text in plan.infos:
        cleaned = text.strip()
        if not cleaned or cleaned.startswith("Image sequence:"):
            continue
        if cleaned == STILL_BEING_WRITTEN:
            hold.append(cleaned)
        else:
            infos.append(cleaned)
    failures = [text.strip() for text in plan.failures if text and text.strip()]
    warnings = [text.strip() for text in plan.warnings if text and text.strip()]
    return hold + failures + warnings + infos


def _destination_folder(plan: FilePlan, show: Path) -> str:
    """Folder under Media, with a trailing backslash. Example: ``SCR01\\``.

    A held file stays in the drop. The planned path is often ``_REVIEW`` because
    a half-written file fails other checks, and showing that folder would say
    the file was copied there.
    """
    if plan.action is Action.HOLD:
        return LEFT_IN_DROP
    media = show / "Media"
    parent = plan.destination_path.parent
    relative: Path | None = None
    try:
        relative = parent.resolve().relative_to(media.resolve())
    except (ValueError, OSError):
        try:
            relative = parent.relative_to(media)
        except ValueError:
            relative = None
    if relative is None or str(relative) in ("", "."):
        name = parent.name
        return f"{name}\\" if name else ""
    text = str(relative).replace("/", "\\")
    if text in ("", "."):
        name = parent.name
        return f"{name}\\" if name else ""
    if not text.endswith("\\"):
        text += "\\"
    return text


def _more_hint(extra: int) -> str:
    if extra <= 0:
        return ""
    return f" (+{extra} more)"


def _wrap_note(text: str, note_width: int) -> list[str]:
    """Split one reason on word boundaries so each piece fits the note column."""
    width = max(note_width, 1)
    parts = textwrap.wrap(
        text,
        width=width,
        break_long_words=False,
        break_on_hyphens=False,
    )
    return parts or [text]


def format_plan_table(
    plans: list[FilePlan],
    show: Path,
    *,
    verbose: bool = False,
    width: int | None = None,
) -> str:
    """One aligned row per file, sized to the terminal and never narrower than 80."""
    table_width = _table_width(width)
    headers = ["File", "Action", "Destination", "Note"]
    prepared: list[tuple[str, str, str, str, str, FilePlan]] = []
    hidden = 0
    for plan in plans:
        counted = _counted_reasons(plan)
        extra = max(0, len(counted) - 1)
        if extra and not verbose:
            hidden += extra
        note = counted[0] if counted else ""
        hint = "" if verbose else _more_hint(extra)
        prepared.append((
            _file_label(plan),
            _ACTION_WORDS[plan.action],
            _destination_folder(plan, show),
            note,
            hint,
            plan,
        ))
    widths = [len(header) for header in headers]
    for label, action, dest, note, hint, _plan in prepared:
        widths[0] = max(widths[0], len(label))
        widths[1] = max(widths[1], len(action))
        widths[2] = max(widths[2], len(dest))
        widths[3] = max(widths[3], len(note) + len(hint))
    widths = _fit_widths(widths, table_width)

    lines = [
        _TABLE_INDENT + _TABLE_GAP.join(
            header.ljust(widths[index]) for index, header in enumerate(headers)
        ).rstrip(),
        _TABLE_INDENT + _TABLE_GAP.join("-" * column for column in widths),
    ]
    note_at = (
        len(_TABLE_INDENT)
        + widths[0]
        + len(_TABLE_GAP)
        + widths[1]
        + len(_TABLE_GAP)
        + widths[2]
        + len(_TABLE_GAP)
    )
    for label, action, dest, note, hint, plan in prepared:
        reasons = [text.strip() for text in _reasons(plan) if text and text.strip()]
        if verbose and reasons:
            wrapped = _wrap_note(reasons[0], widths[3])
            shown_note = wrapped[0]
            pending = wrapped[1:]
            for reason in reasons[1:]:
                pending.extend(_wrap_note(reason, widths[3]))
        else:
            shown_note = _fit_note(note, hint, widths[3])
            pending = []
        cells = [
            _fit_file_label(label, widths[0]),
            _ellipsis_end(action, widths[1]),
            _ellipsis_end(dest, widths[2]),
            shown_note,
        ]
        row = _TABLE_INDENT + _TABLE_GAP.join(
            cell.ljust(widths[index]) for index, cell in enumerate(cells)
        )
        lines.append(row.rstrip())
        indent = " " * note_at
        for part in pending:
            lines.append(indent + part)
    if hidden and not verbose:
        lines.append(f"{_TABLE_INDENT}{_VERBOSE_FOOTER}")
    return "\n".join(lines)


def print_plan_table(
    plans: list[FilePlan],
    show: Path,
    *,
    verbose: bool = False,
    width: int | None = None,
) -> None:
    _print_plain(format_plan_table(plans, show, verbose=verbose, width=width))


def _print_plan(plans: list[FilePlan], show: Path, *, verbose: bool, include_table: bool) -> None:
    if not plans:
        print_blank()
        print_warning("No files found in the delivery folder.")
        return
    if not include_table:
        return
    print_blank()
    print_info(f"{len(plans)} file{'s' if len(plans) != 1 else ''} in this delivery.")
    print_blank()
    print_plan_table(plans, show, verbose=verbose)


def _item_payload(plan: FilePlan, outcome: str | None, outcome_reason: str | None) -> dict:
    return {
        "source": str(plan.source_path),
        "name": plan.source_path.name,
        "action": plan.action.name,
        "destination": None if plan.action is Action.HOLD else str(plan.destination_path),
        "reasons": _reasons(plan),
        "outcome": outcome,
        "outcome_reason": outcome_reason,
    }


def _outcomes_for(plans: list[FilePlan], result: ExecutionResult | None) -> list[dict]:
    by_source: dict[str, tuple[str, str | None]] = {}
    if result is not None:
        for item in result.items:
            by_source[str(item.source)] = (item.outcome, item.reason)
    rows = []
    for plan in plans:
        found = by_source.get(str(plan.source_path))
        if found is None:
            rows.append(_item_payload(plan, None, None))
        else:
            rows.append(_item_payload(plan, found[0], found[1]))
    return rows


def _summary_payload(
    *,
    command: str,
    show: Path,
    source: Path | None,
    dry_run: bool,
    code: int,
    message: str,
    config_notes: list[str],
    plans: list[FilePlan],
    result: ExecutionResult | None,
    log_path: Path | None,
    review_count: int,
) -> dict:
    if result is None:
        results = _empty_results()
    else:
        results = {
            "copied": len(result.copied),
            "skipped": len(result.skipped),
            "routed_to_review": len(result.routed_to_review),
            "failed": len(result.copy_failures),
            "waiting": len(result.waiting),
            "failures": [
                {"source": str(src), "reason": reason} for src, reason in result.copy_failures
            ],
        }
    return {
        "ok": code == EXIT_OK,
        "exit_code": code,
        "command": command,
        "show": str(show),
        "source": None if source is None else str(source),
        "dry_run": dry_run,
        "message": message,
        "config_notes": config_notes,
        "review_count": review_count,
        "log_path": None if log_path is None else str(log_path),
        "items": _outcomes_for(plans, result),
        "results": results,
    }


def _validate_config(show: Path) -> tuple[int, dict]:
    config, problem = _load_show_config(show)
    if problem or config is None:
        print_blank()
        print_error(problem or "The show config could not be read.")
        return EXIT_CONFIG, _error_payload("validate-config", show, problem or "The show config could not be read.", EXIT_CONFIG)
    notes = [note.strip() for note in config.load_notes if note.strip()]
    _print_load_notes(config)
    print_blank()
    print_success(f"Config is valid for {config.show_name}.")
    payload = _error_payload("validate-config", show, f"Config is valid for {config.show_name}.", EXIT_OK)
    payload["ok"] = True
    payload["exit_code"] = EXIT_OK
    payload["config_notes"] = notes
    payload["show_name"] = config.show_name
    return EXIT_OK, payload


def _intake(args: argparse.Namespace) -> tuple[int, dict]:
    show = args.show
    source = args.source
    config, problem = _load_show_config(show)
    if problem or config is None:
        message = problem or "The show config could not be read."
        # A missing folder is a bad argument. A present folder with a bad file is config.
        code = EXIT_CONFIG if show.exists() and show.is_dir() else EXIT_USAGE
        if show.exists() and show.is_dir() and not (show / "show_config.json").is_file():
            code = EXIT_CONFIG
        print_blank()
        print_error(message)
        return code, _error_payload("intake", show, message, code)

    source_problem = _source_error(source, show)
    if source_problem:
        print_blank()
        print_error(source_problem)
        return EXIT_USAGE, _error_payload("intake", show, source_problem, EXIT_USAGE)

    notes = [note.strip() for note in config.load_notes if note.strip()]
    _print_load_notes(config)

    if not check_ffprobe_available():
        message = (
            "ffprobe not found on PATH. "
            "Install ffmpeg and ensure ffprobe is accessible, then run the command again."
        )
        print_blank()
        print_error(message)
        return EXIT_USAGE, _summary_payload(
            command="intake",
            show=show,
            source=source,
            dry_run=args.dry_run,
            code=EXIT_USAGE,
            message=message,
            config_notes=notes,
            plans=[],
            result=None,
            log_path=None,
            review_count=0,
        )

    show_plan = (not args.json) or bool(args.verbose)
    if show_plan:
        print_blank()
        print_info(f"Scanning {source}")
    try:
        plans, _stale = build_intake_plan(source, config, show)
    except ValueError as exc:
        print_error(str(exc))
        return EXIT_CONFIG, _summary_payload(
            command="intake",
            show=show,
            source=source,
            dry_run=args.dry_run,
            code=EXIT_CONFIG,
            message=str(exc),
            config_notes=notes,
            plans=[],
            result=None,
            log_path=None,
            review_count=0,
        )

    _print_plan(plans, show, verbose=bool(args.verbose), include_table=show_plan)
    planned_review = sum(1 for plan in plans if plan.action is Action.ROUTE_TO_REVIEW)

    if args.dry_run:
        print_blank()
        if args.fail_on_review and planned_review:
            code = EXIT_REVIEW
            message = (
                f"Dry run. Nothing was copied. {planned_review} file"
                f"{'s' if planned_review != 1 else ''} would go to _REVIEW."
            )
            print_warning(message)
        else:
            code = EXIT_OK
            message = "Dry run. Nothing was copied."
            print_success(message)
        return code, _summary_payload(
            command="intake",
            show=show,
            source=source,
            dry_run=True,
            code=code,
            message=message,
            config_notes=notes,
            plans=plans,
            result=None,
            log_path=None,
            review_count=planned_review,
        )

    if plans and not args.yes:
        message = "Nothing was copied. Pass --yes to copy these files, or --dry-run to only show the plan."
        print_blank()
        print_warning(message)
        return EXIT_NEED_YES, _summary_payload(
            command="intake",
            show=show,
            source=source,
            dry_run=False,
            code=EXIT_NEED_YES,
            message=message,
            config_notes=notes,
            plans=plans,
            result=None,
            log_path=None,
            review_count=planned_review,
        )

    try:
        result = (
            execute_plan(plans, show, who="CLI", announce=not args.json)
            if plans
            else ExecutionResult()
        )
    except IntakeBusyError as exc:
        message = str(exc)
        print_blank()
        print_error(message)
        return EXIT_BUSY, _summary_payload(
            command="intake",
            show=show,
            source=source,
            dry_run=False,
            code=EXIT_BUSY,
            message=message,
            config_notes=notes,
            plans=plans,
            result=None,
            log_path=None,
            review_count=planned_review,
        )
    except PlanRejected as exc:
        message = str(exc)
        print_blank()
        print_error(message)
        return EXIT_COPY_FAILED, _summary_payload(
            command="intake",
            show=show,
            source=source,
            dry_run=False,
            code=EXIT_COPY_FAILED,
            message=message,
            config_notes=notes,
            plans=plans,
            result=None,
            log_path=None,
            review_count=planned_review,
        )

    log_path = write_intake_log(show, plans, [], result, source, config, proceeded=True)
    if plans:
        conflicts = sum(1 for plan in plans if plan.version_conflict)
        append_to_delivery_log(show, source, result, conflicts, log_path)

    review_count = len(result.routed_to_review)
    failed = len(result.copy_failures)
    summary = (
        f"{len(result.copied)} copied, {len(result.skipped)} already delivered, "
        f"{review_count} sent to _REVIEW, {len(result.waiting)} still being written, "
        f"{failed} failed."
    )
    print_blank()
    print_info(summary)
    if not args.json:
        print_info(f"Log: {log_path}")
    if failed:
        for src, reason in result.copy_failures:
            print_error(f"{src.name}: {reason}")
        message = f"{failed} file{'s' if failed != 1 else ''} failed to copy. Nothing else was left half-written."
        code = EXIT_COPY_FAILED
    elif args.fail_on_review and review_count:
        message = f"{review_count} file{'s' if review_count != 1 else ''} went to _REVIEW."
        print_warning(message)
        code = EXIT_REVIEW
    else:
        waiting = len(result.waiting)
        if waiting:
            noun = "file" if waiting == 1 else "files"
            verb = "was" if waiting == 1 else "were"
            message = (
                f"Copy finished. {waiting} {noun} still being written {verb} left in place."
            )
        else:
            message = "Copy finished."
        if not args.json:
            print_success(message)
        code = EXIT_OK
    return code, _summary_payload(
        command="intake",
        show=show,
        source=source,
        dry_run=False,
        code=code,
        message=message,
        config_notes=notes,
        plans=plans,
        result=result,
        log_path=log_path,
        review_count=review_count,
    )
