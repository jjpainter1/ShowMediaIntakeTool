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
import sys
from pathlib import Path

from modules.config import (
    ConfigError,
    is_v1_config,
    load_config,
    read_config_dict,
)
from modules.console_ui import print_blank, print_error, print_info, print_success, print_warning
from modules.ffprobe_wrapper import check_ffprobe_available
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
    return {"copied": 0, "skipped": 0, "routed_to_review": 0, "failed": 0, "failures": []}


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
    return [text for text in (*plan.infos, *plan.warnings, *plan.failures) if text]


def _print_plan(plans: list[FilePlan]) -> None:
    print_blank()
    if not plans:
        print_warning("No files found in the delivery folder.")
        return
    print_info(f"{len(plans)} file{'s' if len(plans) != 1 else ''} in this delivery.")
    for plan in plans:
        print_blank()
        print_info(plan.source_path.name)
        print_info(_ACTION_WORDS[plan.action])
        print_info(str(plan.destination_path))
        for reason in _reasons(plan):
            print_info(reason)


def _item_payload(plan: FilePlan, outcome: str | None, outcome_reason: str | None) -> dict:
    return {
        "source": str(plan.source_path),
        "name": plan.source_path.name,
        "action": plan.action.name,
        "destination": str(plan.destination_path),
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

    _print_plan(plans)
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
        log_path = write_intake_log(show, plans, [], ExecutionResult(), source, config, proceeded=False)
        print_info(f"Plan written to {log_path.name}")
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
            log_path=log_path,
            review_count=planned_review,
        )

    try:
        result = execute_plan(plans, show, who="CLI") if plans else ExecutionResult()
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
    print_blank()
    print_info(
        f"{len(result.copied)} copied, {len(result.skipped)} already delivered, "
        f"{review_count} sent to _REVIEW, {failed} failed."
    )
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
        message = "Copy finished."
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
