"""Show config loading, validation, and creation."""

import json
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from modules.filename_parser import ALLOWED_TOKENS, DEFAULT_TOKENS, ROUTING_TOKEN
from modules.media_formats import ExpectedMediaConfig, normalize_extension, parse_expected_media

# Only letters, digits, hyphens, underscores, no spaces or special characters.
# \Z (not $) so a trailing newline does not count as the end of the id.
FILENAME_SAFE = re.compile(r"\A[A-Za-z0-9_-]+\Z")
# Optional per-screen accent color, #RRGGBB.
SCREEN_COLOR_RE = re.compile(r"\A#[0-9A-Fa-f]{6}\Z")
# Show names may also contain spaces between words (leading and trailing spaces are ignored).
SHOW_NAME_SAFE = re.compile(r"\A[A-Za-z0-9_ -]+\Z")
MAX_SCREEN_ID_LENGTH = 64
MAX_RESOLUTION_SIDE = 32768
MAX_SCREEN_NOTES_LENGTH = 500
MAX_DELIVERY_COLOR_SPACE_LENGTH = 200
SCREEN_ID_TOO_LONG = "Screen ids can be at most 64 characters."
RESOLUTION_BOUNDS_MESSAGE = "Resolution width and height have to be from 1 to 32768."
MIN_FRAMERATE = 1
MAX_FRAMERATE = 240
FRAMERATE_RANGE_MESSAGE = "Frame rate has to be a number from 1 to 240."
MAX_SCREENS_TO_CHECK = 5000

_TEMPLATES_DIR = Path(__file__).parent.parent / "templates"
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_RESOLUTION_RE = re.compile(r"^\d+x\d+$")
_RESOLUTION_PARSE_RE = re.compile(r"^\s*(\d+)\s*[xX×]\s*(\d+)\s*$")
_STRICTNESS_VALUES = {"strict", "warn", "info", "ignore"}
_STRICTNESS_FIELDS = (
    "resolution", "framerate", "codec", "codec_flavor",
    "color_space", "color_range", "audio_sample_rate", "audio_channels",
)
# Starter-template values for the required keys. A hand-edited file that omits
# one of these loads with the template value and a note, instead of crashing.
_STRICTNESS_DEFAULTS = {
    "resolution": "strict",
    "framerate": "strict",
    "codec": "strict",
    "codec_flavor": "warn",
    "color_space": "warn",
    "color_range": "warn",
    "audio_sample_rate": "info",
    "audio_channels": "info",
}
# Optional fields introduced after v1; validated if present, defaulted if absent.
_STRICTNESS_OPTIONAL = {
    "screen_id": "strict",
    "filename_convention": "strict",
    "filename_format": "warn",
    "show_token": "strict",
}
_INTAKE_MODES = {"routed", "flat"}
_OUTPUT_SPEC_MODES = {"uniform", "per_screen"}
_PER_SCREEN_OUTPUT_FIELDS = ("framerate", "color_space", "color_range")
_SPEC_OVERRIDE_FIELDS = (
    "framerate", "color_space", "color_range", "audio_sample_rate", "audio_channels",
)


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------

class ConfigError(Exception):
    """Base class for all config errors."""


class ConfigNotFoundError(ConfigError):
    """show_config.json does not exist at the given path."""


class ConfigInvalidError(ConfigError):
    """show_config.json exists but fails validation."""


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass
class ScreenExpectedSpecs:
    """Optional per-screen overrides; None fields inherit from show expected_specs."""
    framerate: float | None = None
    color_space: str | None = None
    color_range: str | None = None
    audio_sample_rate: int | None = None
    audio_channels: int | None = None


@dataclass
class ScreenConfig:
    """Configuration for a single screen: id, display name, resolution, and optional spec overrides."""
    id: str
    name: str
    resolution: str | None  # None when not specified
    expected_specs: ScreenExpectedSpecs | None = None
    # Optional test-pattern fields. Defaults apply when the key is missing.
    screen_type: str = "projection"
    panel_resolution: str = "192x192"
    blend: dict | None = None
    test_pattern: dict | None = None
    # Optional note printed in the Notes column of the delivery spec screen table.
    notes: str = ""

    @property
    def size(self) -> tuple[int, int] | None:
        """Parsed width and height, or None when resolution is missing or unusable."""
        return parse_resolution(self.resolution)


@dataclass
class OutputSpecsConfig:
    """Whether video output specs are uniform or defined per screen."""
    mode: str  # "uniform" | "per_screen"


@dataclass
class IntakeConfig:
    """How intake routes and validates incoming delivery files."""
    mode: str  # "routed" | "flat"


@dataclass
class DeliveryConfig:
    """Delivery-wide identifiers and vendor-facing spec notes."""
    show_token: str | None = None
    optional_screen_notes: str | None = None
    vendor_notes: str | None = None
    # Optional Color Space row text for the delivery spec. None means the key is
    # absent (keep the automatic Color Space row). "" means leave the row out.
    color_space: str | None = None


@dataclass
class FilenameConventionConfig:
    """Configurable underscore-delimited filename token order and formats."""
    enabled: bool = False
    tokens: list[str] = field(default_factory=lambda: list(DEFAULT_TOKENS))
    version_prefix: str = "v"
    date_format: str = "YYYYMMDD"
    allow_loop_suffix: bool = True


@dataclass
class OperatorConfig:
    """Operator contact details written into the spec document."""
    name: str
    email: str
    company_name: str


@dataclass
class ExpectedSpecs:
    """Tech-spec expectations used for intake validation. Any field may be None (N/A)."""
    framerate: float | None
    color_space: str | None
    color_range: str | None
    audio_sample_rate: int | None
    audio_channels: int | None
    # Optional. The editor does not set this. Printed on the delivery spec only when present.
    audio_bit_depth: int | None = None


@dataclass
class ShowConfig:
    """Fully validated show configuration loaded from show_config.json."""
    schema_version: int
    preset: str
    show_name: str
    show_date: str
    operator: OperatorConfig
    expected_specs: ExpectedSpecs
    expected_codecs: list[str]
    preferred_codecs: list[str]
    screens: list[ScreenConfig]
    validation_strictness: dict[str, str]
    intake: IntakeConfig
    output_specs: OutputSpecsConfig
    delivery: DeliveryConfig
    filename_convention: FilenameConventionConfig
    expected_media: ExpectedMediaConfig = field(default_factory=ExpectedMediaConfig)
    load_notes: list[str] = field(default_factory=list)
    # Optional show-wide test pattern defaults, as stored (None when absent).
    test_patterns: dict | None = None


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

def windows_screen_folder_clash(kept: str, other: str) -> str:
    """Sentence for two ids that would be one folder on Windows."""
    return f"{kept} and {other} would share a folder on Windows. Rename one."


def _resolution_side(text: str) -> int | None:
    """Parse one side without calling int() on a multi-thousand-digit string.

    A side with more significant digits than 32768 is out of range. None means
    that, not a malformed size.
    """
    significant = text.lstrip("0") or "0"
    if len(significant) > len(str(MAX_RESOLUTION_SIDE)):
        return None
    return int(significant)


def resolution_bounds_message(width: int, height: int) -> str | None:
    """None when both sides are from 1 to 32768."""
    if (
        isinstance(width, bool)
        or isinstance(height, bool)
        or not isinstance(width, int)
        or not isinstance(height, int)
        or width < 1
        or height < 1
        or width > MAX_RESOLUTION_SIDE
        or height > MAX_RESOLUTION_SIDE
    ):
        return RESOLUTION_BOUNDS_MESSAGE
    return None


def resolution_problem(text: str) -> str | None:
    """None when text is a usable size. A sentence when it is not.

    Blank text is the caller's concern. A size that parses but is outside
    1 to 32768, including a side too long to convert, uses the bounds sentence.
    """
    match = _RESOLUTION_PARSE_RE.match(text.strip())
    if not match:
        return "Resolution should look like 1920x1080."
    width = _resolution_side(match.group(1))
    height = _resolution_side(match.group(2))
    if width is None or height is None:
        return RESOLUTION_BOUNDS_MESSAGE
    return resolution_bounds_message(width, height)


def parse_resolution(text: str | None) -> tuple[int, int] | None:
    """Parse ``1920x1080``, ``1920X1080``, or ``1920×1080`` (spaces allowed).

    Returns None for a malformed size and for a side past 32768, so a huge
    digit string is never passed to int().
    """
    if text is None:
        return None
    if resolution_problem(str(text)):
        return None
    match = _RESOLUTION_PARSE_RE.match(str(text))
    if not match:
        return None
    width = _resolution_side(match.group(1))
    height = _resolution_side(match.group(2))
    if width is None or height is None:
        return None
    return width, height


def resolution_scan_error(config: ShowConfig) -> str | None:
    """Return a plain sentence when a screen resolution would break a scan."""
    for screen in config.screens:
        text = (screen.resolution or "").strip()
        if text and screen.size is None:
            return (
                f'Can\'t scan: screen {screen.id} has resolution "{screen.resolution}", '
                "which isn't valid. Fix it in Config > Screens (it should look like 1920x1080)."
            )
    return None


def framerate_problem(value: object) -> str | None:
    """None when value is unset or a frame rate from 1 to 240. A sentence when not."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return FRAMERATE_RANGE_MESSAGE
    if value != value or value in (float("inf"), float("-inf")):
        return FRAMERATE_RANGE_MESSAGE
    if value < MIN_FRAMERATE or value > MAX_FRAMERATE:
        return FRAMERATE_RANGE_MESSAGE
    return None


def _opt_float(v: object) -> float | None:
    return float(v) if v is not None else None  # type: ignore[arg-type]


def _opt_int(v: object) -> int | None:
    return int(v) if v is not None else None  # type: ignore[arg-type]


def _parse_audio_bit_depth(specs: dict) -> int | None:
    """Read optional expected_specs.audio_bit_depth. Missing and null mean unset."""
    if "audio_bit_depth" not in specs:
        return None
    value = specs.get("audio_bit_depth")
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ConfigInvalidError(
            "Audio bit depth must be a whole number such as 16, 24, or 32, or be left out."
        )
    return value


def _validate_spec_overrides(specs: dict, label: str) -> None:
    """Validate an expected_specs object (show-level or per-screen overrides)."""
    if not isinstance(specs, dict):
        raise ConfigInvalidError(f"Field '{label}' must be an object")
    for field in _SPEC_OVERRIDE_FIELDS:
        if field not in specs:
            raise ConfigInvalidError(f"Missing required field: '{label}.{field}'")
    framerate = specs["framerate"]
    if framerate is not None and (
        isinstance(framerate, bool) or not isinstance(framerate, (int, float))
    ):
        raise ConfigInvalidError(f"Field '{label}.framerate' must be a number or null")
    problem = framerate_problem(framerate)
    if problem:
        raise ConfigInvalidError(problem)
    if specs["audio_sample_rate"] is not None and not isinstance(specs["audio_sample_rate"], int):
        raise ConfigInvalidError(f"Field '{label}.audio_sample_rate' must be an integer or null")
    if specs["audio_channels"] is not None and not isinstance(specs["audio_channels"], int):
        raise ConfigInvalidError(f"Field '{label}.audio_channels' must be an integer or null")


def _parse_screen_expected_specs(data: object) -> ScreenExpectedSpecs | None:
    if data is None:
        return None
    if not isinstance(data, dict):
        return None
    return ScreenExpectedSpecs(
        framerate=_opt_float(data.get("framerate")),
        color_space=data.get("color_space"),
        color_range=data.get("color_range"),
        audio_sample_rate=_opt_int(data.get("audio_sample_rate")),
        audio_channels=_opt_int(data.get("audio_channels")),
    )


def find_screen(config: ShowConfig, screen_id: str) -> ScreenConfig | None:
    """Return the screen with the given id, or None."""
    return next((s for s in config.screens if s.id == screen_id), None)


def effective_specs_for_screen(
    screen: ScreenConfig | None,
    config: ShowConfig,
) -> ExpectedSpecs:
    """Return expected specs for validating a file targeting the given screen."""
    show_specs = config.expected_specs
    if is_per_screen_output(config):
        if screen is None or screen.expected_specs is None:
            return ExpectedSpecs(
                framerate=None,
                color_space=None,
                color_range=None,
                audio_sample_rate=show_specs.audio_sample_rate,
                audio_channels=show_specs.audio_channels,
            )
        override = screen.expected_specs
        return ExpectedSpecs(
            framerate=override.framerate,
            color_space=override.color_space,
            color_range=override.color_range,
            audio_sample_rate=(
                override.audio_sample_rate
                if override.audio_sample_rate is not None
                else show_specs.audio_sample_rate
            ),
            audio_channels=(
                override.audio_channels
                if override.audio_channels is not None
                else show_specs.audio_channels
            ),
        )
    if screen is None or screen.expected_specs is None:
        return show_specs
    override = screen.expected_specs
    return ExpectedSpecs(
        framerate=override.framerate if override.framerate is not None else show_specs.framerate,
        color_space=override.color_space if override.color_space is not None else show_specs.color_space,
        color_range=override.color_range if override.color_range is not None else show_specs.color_range,
        audio_sample_rate=(
            override.audio_sample_rate
            if override.audio_sample_rate is not None
            else show_specs.audio_sample_rate
        ),
        audio_channels=(
            override.audio_channels
            if override.audio_channels is not None
            else show_specs.audio_channels
        ),
    )


def is_per_screen_output(config: ShowConfig) -> bool:
    """Return True when framerate/color specs are defined per screen."""
    return config.output_specs.mode == "per_screen"


def is_flat_intake(config: ShowConfig) -> bool:
    """Return True when intake uses flat mode (union validation, resolution routing)."""
    return config.intake.mode == "flat"


def filename_convention_enabled(config: ShowConfig) -> bool:
    """Return True when a custom filename convention is active."""
    return config.filename_convention.enabled


def strictness_level(config: ShowConfig, field: str) -> str:
    """Return the configured strictness for a field, or its optional default."""
    if field in config.validation_strictness:
        return config.validation_strictness[field]
    return _STRICTNESS_OPTIONAL.get(field, "strict")


def _parse_delivery(data: object) -> DeliveryConfig:
    if not isinstance(data, dict):
        return DeliveryConfig()
    token = data.get("show_token")
    show_token = str(token) if token not in (None, "") else None
    raw_screen_notes = data.get("optional_screen_notes")
    optional_screen_notes = str(raw_screen_notes).strip() if raw_screen_notes else None
    raw_notes = data.get("vendor_notes")
    vendor_notes = str(raw_notes).strip() if raw_notes else None
    color_space = None
    raw_color = data.get("color_space")
    if isinstance(raw_color, str):
        color_space = " ".join(raw_color.split())
    return DeliveryConfig(
        show_token=show_token,
        optional_screen_notes=optional_screen_notes or None,
        vendor_notes=vendor_notes or None,
        color_space=color_space,
    )


def _parse_filename_convention(data: object) -> FilenameConventionConfig:
    if not isinstance(data, dict):
        return FilenameConventionConfig()
    enabled = bool(data.get("enabled", False))
    raw_tokens = data.get("tokens")
    tokens = list(raw_tokens) if isinstance(raw_tokens, list) and raw_tokens else list(DEFAULT_TOKENS)
    formats = data.get("formats") if isinstance(data.get("formats"), dict) else {}
    version_fmt = formats.get("version") if isinstance(formats.get("version"), dict) else {}
    content_fmt = formats.get("content") if isinstance(formats.get("content"), dict) else {}
    version_prefix = str(version_fmt.get("prefix", "v"))
    date_format = formats.get("date", "YYYYMMDD")
    if not isinstance(date_format, str):
        date_format = "YYYYMMDD"
    allow_loop_suffix = bool(content_fmt.get("allow_loop_suffix", True))
    return FilenameConventionConfig(
        enabled=enabled,
        tokens=tokens,
        version_prefix=version_prefix,
        date_format=date_format,
        allow_loop_suffix=allow_loop_suffix,
    )


def _validate_expected_media(data: dict) -> None:
    if "expected_media" not in data:
        return
    block = data["expected_media"]
    if not isinstance(block, dict):
        raise ConfigInvalidError("Field 'expected_media' must be an object")
    accept_stills = bool(block.get("accept_stills", False))
    raw_images = block.get("image_extensions")
    if raw_images is not None:
        if not isinstance(raw_images, list) or not raw_images:
            raise ConfigInvalidError(
                "Field 'expected_media.image_extensions' must be a non-empty array when set"
            )
        seen: set[str] = set()
        for ext in raw_images:
            normalized = normalize_extension(str(ext))
            if not normalized or len(normalized) < 2:
                raise ConfigInvalidError(
                    f"Invalid image extension: '{ext}' (use format like .png)"
                )
            if normalized in seen:
                raise ConfigInvalidError(
                    f"Duplicate image extension in expected_media.image_extensions: '{ext}'"
                )
            seen.add(normalized)
    if accept_stills and raw_images is None:
        pass  # defaults applied at parse
    raw_videos = block.get("video_extensions")
    if raw_videos is not None:
        if not isinstance(raw_videos, list) or not raw_videos:
            raise ConfigInvalidError(
                "Field 'expected_media.video_extensions' must be a non-empty array when set"
            )
        for ext in raw_videos:
            normalized = normalize_extension(str(ext))
            if not normalized or len(normalized) < 2:
                raise ConfigInvalidError(
                    f"Invalid video extension: '{ext}' (use format like .mov)"
                )


def _validate_filename_convention(data: dict) -> None:
    """Validate filename_convention and delivery.show_token when present."""
    if "delivery" in data:
        delivery = data["delivery"]
        if not isinstance(delivery, dict):
            raise ConfigInvalidError("Field 'delivery' must be an object")
        token = delivery.get("show_token")
        if token is not None and token != "":
            _require_filename_safe(str(token), "delivery.show_token")
        screen_notes = delivery.get("optional_screen_notes")
        if screen_notes is not None and screen_notes != "":
            if not isinstance(screen_notes, str):
                raise ConfigInvalidError("Field 'delivery.optional_screen_notes' must be a string")
            if len(str(screen_notes)) > 2000:
                raise ConfigInvalidError(
                    "Field 'delivery.optional_screen_notes' must be 2000 characters or fewer"
                )
        notes = delivery.get("vendor_notes")
        if notes is not None and notes != "":
            if not isinstance(notes, str):
                raise ConfigInvalidError("Field 'delivery.vendor_notes' must be a string")
            if len(str(notes)) > 4000:
                raise ConfigInvalidError(
                    "Field 'delivery.vendor_notes' must be 4000 characters or fewer"
                )
        spec_color = delivery.get("color_space")
        if spec_color is not None:
            if not isinstance(spec_color, str):
                raise ConfigInvalidError(
                    "Field 'delivery.color_space' must be text, for example Rec.709."
                )
            if len(spec_color) > MAX_DELIVERY_COLOR_SPACE_LENGTH:
                raise ConfigInvalidError(
                    f"The spec sheet Color Space must be {MAX_DELIVERY_COLOR_SPACE_LENGTH} characters or fewer."
                )

    if "filename_convention" not in data:
        return

    convention = data["filename_convention"]
    if not isinstance(convention, dict):
        raise ConfigInvalidError("Field 'filename_convention' must be an object")

    if not convention.get("enabled", False):
        return

    raw_tokens = convention.get("tokens")
    if not isinstance(raw_tokens, list) or not raw_tokens:
        raise ConfigInvalidError(
            "Field 'filename_convention.tokens' must be a non-empty array when enabled"
        )

    tokens = [str(t) for t in raw_tokens]
    if len(tokens) != len(set(tokens)):
        raise ConfigInvalidError("Field 'filename_convention.tokens' must not contain duplicates")

    unknown = set(tokens) - ALLOWED_TOKENS
    if unknown:
        raise ConfigInvalidError(
            f"Unknown filename tokens: {sorted(unknown)}. "
            f"Allowed: {', '.join(sorted(ALLOWED_TOKENS))}"
        )

    intake_mode = "routed"
    if "intake" in data and isinstance(data["intake"], dict):
        intake_mode = data["intake"].get("mode", "routed")
    if intake_mode == "routed" and ROUTING_TOKEN not in tokens:
        raise ConfigInvalidError(
            "'screen' token is required in filename_convention.tokens for routed intake"
        )

    if "show_token" in tokens:
        delivery = data.get("delivery") or {}
        show_token = delivery.get("show_token") if isinstance(delivery, dict) else None
        if not show_token:
            raise ConfigInvalidError(
                "delivery.show_token is required when 'show_token' is in filename_convention.tokens"
            )

    formats = convention.get("formats")
    if formats is not None:
        if not isinstance(formats, dict):
            raise ConfigInvalidError("Field 'filename_convention.formats' must be an object")
        version_fmt = formats.get("version")
        if version_fmt is not None:
            if not isinstance(version_fmt, dict):
                raise ConfigInvalidError("Field 'filename_convention.formats.version' must be an object")
            prefix = version_fmt.get("prefix", "v")
            if not isinstance(prefix, str) or not prefix:
                raise ConfigInvalidError(
                    "Field 'filename_convention.formats.version.prefix' must be a non-empty string"
                )
        date_fmt = formats.get("date")
        if date_fmt is not None and date_fmt != "YYYYMMDD":
            raise ConfigInvalidError(
                "Only YYYYMMDD date format is supported in v1 (filename_convention.formats.date)"
            )


@dataclass(frozen=True)
class ScreenIssue:
    """One problem with the screen list.

    index is the row (0-based), or None for the list as a whole. field is
    "id", "name", "resolution", "specs", "screens", or a test-pattern field
    ("screen_type", "panel_resolution", "blend", "test_pattern"). level "error" blocks a
    save; "warning" is shown and does not.
    """

    index: int | None
    field: str
    message: str
    level: str = "error"

    def as_dict(self) -> dict:
        return {
            "index": self.index,
            "field": self.field,
            "message": self.message,
            "level": self.level,
        }


def display_name_problem(name: object) -> str | None:
    """Problem with a screen display name, or None.

    Display names may use letters, digits, spaces, - _ . ( ) and &, up to 64
    characters, with no leading, trailing, or doubled spaces. They are only
    shown on the spec sheet and test patterns, never used in file names.
    """
    from modules.test_patterns import display_name_problem as _problem

    return _problem(name)


def screen_issues(
    screens: object,
    *,
    intake_mode: object = "routed",
    for_save: bool = True,
) -> list[ScreenIssue]:
    """Every problem in a screen list, errors first in row order, then warnings.

    validate_config raises the first error. The Config editor shows them all
    while the operator types, so the two never disagree.
    """
    if not isinstance(screens, list):
        return [ScreenIssue(None, "screens", "Field 'screens' must be an array")]
    if len(screens) > MAX_SCREENS_TO_CHECK:
        return [
            ScreenIssue(
                None,
                "screens",
                f"A show can have at most {MAX_SCREENS_TO_CHECK} screens.",
            )
        ]

    errors: list[ScreenIssue] = []
    warnings: list[ScreenIssue] = []
    first_row: dict[str, tuple[int, str]] = {}
    flagged_first: set[int] = set()

    for i, screen in enumerate(screens):
        if not isinstance(screen, dict):
            errors.append(ScreenIssue(i, "screens", f"screens[{i}] must be an object"))
            continue

        raw_id = screen.get("id")
        screen_id = "" if raw_id is None else str(raw_id)
        id_usable = False
        if not screen_id.strip():
            errors.append(
                ScreenIssue(i, "id", f"Screen {i + 1} needs an id, like SCR01.")
            )
        elif len(screen_id) > MAX_SCREEN_ID_LENGTH:
            errors.append(ScreenIssue(i, "id", SCREEN_ID_TOO_LONG))
        elif FILENAME_SAFE.fullmatch(screen_id) is None:
            errors.append(
                ScreenIssue(
                    i,
                    "id",
                    f"Screen id {screen_id!r} has invalid characters. "
                    "Use letters, digits, hyphens, and underscores.",
                )
            )
        else:
            id_usable = True
            folded = screen_id.casefold()
            previous = first_row.get(folded)
            if previous is None:
                first_row[folded] = (i, screen_id)
            else:
                prev_index, prev_id = previous
                if prev_id == screen_id:
                    message = f"Duplicate screen id: '{screen_id}'"
                else:
                    message = windows_screen_folder_clash(prev_id, screen_id)
                if prev_index not in flagged_first:
                    flagged_first.add(prev_index)
                    errors.append(ScreenIssue(prev_index, "id", message))
                errors.append(ScreenIssue(i, "id", message))

        name = screen.get("name")
        name_problem = display_name_problem(name) if name is not None else None
        if name_problem is not None:
            errors.append(ScreenIssue(i, "name", name_problem))
        elif id_usable and not (isinstance(name, str) and name.strip()):
            warnings.append(
                ScreenIssue(
                    i,
                    "name",
                    "No display name. That's fine; the spec sheet leaves it blank.",
                    level="warning",
                )
            )

        resolution = screen.get("resolution")
        if resolution:
            res = str(resolution)
            if not _RESOLUTION_RE.match(res):
                errors.append(
                    ScreenIssue(
                        i,
                        "resolution",
                        f"Resolution {res!r} should look like 1920x1080.",
                    )
                )
            elif resolution_problem(res):
                errors.append(ScreenIssue(i, "resolution", RESOLUTION_BOUNDS_MESSAGE))

        specs = screen.get("expected_specs")
        if specs is not None:
            try:
                _validate_spec_overrides(specs, f"screens[{i}].expected_specs")
            except ConfigInvalidError as exc:
                errors.append(ScreenIssue(i, "specs", str(exc)))

        screen_notes = screen.get("notes")
        if screen_notes is not None and screen_notes != "":
            label = screen_id.strip() or f"Screen {i + 1}"
            if not isinstance(screen_notes, str):
                errors.append(ScreenIssue(i, "notes", f"{label} notes must be text."))
            elif len(screen_notes) > MAX_SCREEN_NOTES_LENGTH:
                errors.append(ScreenIssue(
                    i,
                    "notes",
                    f"{label} notes can be at most {MAX_SCREEN_NOTES_LENGTH} characters.",
                ))

        color = screen.get("color")
        if color is not None and not (isinstance(color, str) and (color.strip() == "" or SCREEN_COLOR_RE.match(color.strip()))):
            label = screen_id.strip() or f"Screen {i + 1}"
            errors.append(ScreenIssue(
                i,
                "color",
                f"{label} has an invalid color {color!r}. Use a hex color like #4f9dde, or remove it to use the automatic color.",
            ))

        from modules.test_patterns import screen_pattern_issues

        errors.extend(screen_pattern_issues(i, screen))

    if for_save and intake_mode == "flat" and not screens:
        errors.append(
            ScreenIssue(None, "screens", "Add at least one screen for flat intake mode.")
        )

    errors.sort(key=lambda issue: (-1 if issue.index is None else issue.index))
    return errors + warnings


def _require(data: dict, key: str, parent: str = "") -> object:
    """Return data[key], raising ConfigInvalidError if missing or empty."""
    label = f"{parent}.{key}" if parent else key
    if key not in data:
        raise ConfigInvalidError(f"Missing required field: '{label}'")
    value = data[key]
    if value is None or value == "" or value == [] or value == {}:
        raise ConfigInvalidError(f"Field '{label}' must not be empty")
    return value


def _require_show_name_safe(value: str) -> None:
    name = value.strip()
    if not name:
        raise ConfigInvalidError("Field 'show_name' is required.")
    if SHOW_NAME_SAFE.fullmatch(name) is None:
        raise ConfigInvalidError(
            f"Field 'show_name' contains invalid characters: '{name}'. "
            "Only letters, digits, spaces, hyphens, and underscores are allowed."
        )


def _require_filename_safe(value: str, label: str) -> None:
    if FILENAME_SAFE.fullmatch(value) is None:
        raise ConfigInvalidError(
            f"Field '{label}' contains invalid characters: '{value}'. "
            "Only letters, digits, hyphens, and underscores are allowed."
        )


def validate_config(data: dict, *, for_save: bool = True) -> None:
    """Validate a parsed config dict.

    When *for_save* is False, only checks that would block parsing are skipped —
    use :func:`load_config` for permissive reads. Full validation runs on save.
    """
    # Schema version: absent = v1 (migration flow handles it); present = must be 2
    if "schema_version" in data:
        sv = data["schema_version"]
        if sv != 2:
            raise ConfigInvalidError(
                f"Unsupported schema_version: {sv!r} (expected 2)"
            )

    # Preset: informational only; validate type if present
    if "preset" in data and data["preset"] is not None:
        if not isinstance(data["preset"], str) or not data["preset"].strip():
            raise ConfigInvalidError("Field 'preset' must be a non-empty string")

    # Top-level required fields
    show_name = str(_require(data, "show_name"))
    _require_show_name_safe(show_name)

    show_date = str(_require(data, "show_date"))
    if not _DATE_RE.match(show_date):
        raise ConfigInvalidError(
            f"Field 'show_date' must be YYYY-MM-DD, got: '{show_date}'"
        )

    # Operator
    operator = _require(data, "operator")
    if not isinstance(operator, dict):
        raise ConfigInvalidError("Field 'operator' must be an object")
    _require(operator, "name", "operator")
    _require(operator, "email", "operator")
    if for_save:
        company_name = str(operator.get("company_name", "")).strip()
        if not company_name:
            raise ConfigInvalidError("Field 'operator.company_name' is required")

    # Expected specs — null is allowed (means N/A); only validate type when non-null
    specs = _require(data, "expected_specs")
    _validate_spec_overrides(specs, "expected_specs")
    _parse_audio_bit_depth(specs)

    # Intake mode (optional; defaults to routed)
    if "intake" in data:
        intake = data["intake"]
        if not isinstance(intake, dict):
            raise ConfigInvalidError("Field 'intake' must be an object")
        mode = intake.get("mode", "routed")
        if mode not in _INTAKE_MODES:
            raise ConfigInvalidError(
                f"'intake.mode' must be one of: {', '.join(sorted(_INTAKE_MODES))}; got: '{mode}'"
            )

    # Output spec mode (optional; defaults to uniform)
    if "output_specs" in data:
        output_specs = data["output_specs"]
        if not isinstance(output_specs, dict):
            raise ConfigInvalidError("Field 'output_specs' must be an object")
        output_mode = output_specs.get("mode", "uniform")
        if output_mode not in _OUTPUT_SPEC_MODES:
            raise ConfigInvalidError(
                f"'output_specs.mode' must be one of: {', '.join(sorted(_OUTPUT_SPEC_MODES))}; "
                f"got: '{output_mode}'"
            )

    # Codecs
    expected_codecs = _require(data, "expected_codecs")
    if not isinstance(expected_codecs, list) or not expected_codecs:
        raise ConfigInvalidError("Field 'expected_codecs' must be a non-empty array")

    preferred_codecs = _require(data, "preferred_codecs")
    if not isinstance(preferred_codecs, list) or not preferred_codecs:
        raise ConfigInvalidError("Field 'preferred_codecs' must be a non-empty array")

    unexpected = set(preferred_codecs) - set(expected_codecs)
    if unexpected:
        raise ConfigInvalidError(
            f"'preferred_codecs' contains values not in 'expected_codecs': {sorted(unexpected)}"
        )

    # Screens
    if "screens" not in data:
        raise ConfigInvalidError("Missing required field: 'screens'")
    screens = data["screens"]
    if not isinstance(screens, list):
        raise ConfigInvalidError("Field 'screens' must be an array")
    # Empty screens array is valid — screens are defined later via Config Editor

    intake_mode = "routed"
    if isinstance(data.get("intake"), dict):
        intake_mode = data["intake"].get("mode", "routed")
    for i, screen in enumerate(screens):
        if not isinstance(screen, dict):
            raise ConfigInvalidError(f"screens[{i}] must be an object")
        _require(screen, "id", f"screens[{i}]")
    for issue in screen_issues(screens, intake_mode=intake_mode, for_save=for_save):
        if issue.level == "error":
            raise ConfigInvalidError(issue.message)

    # Validation strictness
    strictness = _require(data, "validation_strictness")
    if not isinstance(strictness, dict):
        raise ConfigInvalidError("Field 'validation_strictness' must be an object")
    for field in _STRICTNESS_FIELDS:
        if field not in strictness:
            raise ConfigInvalidError(f"Missing 'validation_strictness.{field}'")
        val = strictness[field]
        if val not in _STRICTNESS_VALUES:
            raise ConfigInvalidError(
                f"'validation_strictness.{field}' must be one of: strict, warn, info, ignore; got: '{val}'"
            )
    for field in _STRICTNESS_OPTIONAL:
        if field in strictness and strictness[field] not in _STRICTNESS_VALUES:
            raise ConfigInvalidError(
                f"'validation_strictness.{field}' must be one of: strict, warn, info, ignore; got: '{strictness[field]}'"
            )

    _validate_expected_media(data)
    _validate_filename_convention(data)

    if "test_patterns" in data and data["test_patterns"] is not None:
        from modules.test_patterns import show_pattern_issues

        for issue in show_pattern_issues(data["test_patterns"]):
            raise ConfigInvalidError(issue.message)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def _strictness_with_defaults(strictness: dict, notes: list[str]) -> dict[str, str]:
    """Fill missing required strictness keys from the starter template."""
    merged: dict[str, str] = {}
    allowed = ", ".join(("strict", "warn", "info", "ignore"))
    for field in _STRICTNESS_FIELDS:
        default = _STRICTNESS_DEFAULTS[field]
        if field not in strictness:
            merged[field] = default
            notes.append(f'validation_strictness.{field} was missing — using "{default}".')
            continue
        value = strictness[field]
        if value not in _STRICTNESS_VALUES:
            raise ConfigInvalidError(
                f"'validation_strictness.{field}' must be one of: {allowed}; got: '{value}'"
            )
        merged[field] = value
    for field, default in _STRICTNESS_OPTIONAL.items():
        if field not in strictness:
            merged[field] = default
            continue
        value = strictness[field]
        if value not in _STRICTNESS_VALUES:
            raise ConfigInvalidError(
                f"'validation_strictness.{field}' must be one of: {allowed}; got: '{value}'"
            )
        merged[field] = value
    return merged


def _json_kind(value: object) -> str:
    if isinstance(value, list):
        return "a list"
    if isinstance(value, str):
        return "a string"
    if isinstance(value, bool):
        return "a boolean"
    if isinstance(value, (int, float)):
        return "a number"
    if value is None:
        return "null"
    return f"a {type(value).__name__}"


def _backup_hint(config_path: Path) -> str:
    backup = config_path.with_name(config_path.name + ".bak")
    if backup.is_file():
        return " A previous copy is in show_config.json.bak."
    return ""


def load_config(show_root: Path) -> ShowConfig:
    """Load show_config.json from show_root without save-time validation."""
    config_path = show_root / "show_config.json"
    if not config_path.exists():
        raise ConfigNotFoundError(f"No show_config.json found at: {show_root}")
    return _build_show_config(read_config_dict(show_root))


def _loaded_screen_notes(value: object) -> str:
    """Optional per-screen note. Missing, null, or non-text means blank."""
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())


def _build_show_config(data: dict) -> ShowConfig:
    """Build a ShowConfig from a parsed dict, filling defaults for missing fields."""
    raw_screens = data.get("screens")
    if not isinstance(raw_screens, list):
        raw_screens = []

    from modules.test_patterns import loaded_screen_fields, loaded_show_settings, load_pattern_notes

    screens: list[ScreenConfig] = []
    for entry in raw_screens:
        if not isinstance(entry, dict):
            continue
        screen_id = str(entry.get("id", "") or "").strip()
        if not screen_id:
            continue
        screens.append(
            ScreenConfig(
                id=screen_id,
                name=str(entry.get("name", "") or ""),
                resolution=entry.get("resolution") or None,
                expected_specs=_parse_screen_expected_specs(entry.get("expected_specs")),
                **loaded_screen_fields(entry),
                notes=_loaded_screen_notes(entry.get("notes")),
            )
        )

    operator = data.get("operator") if isinstance(data.get("operator"), dict) else {}
    sd = data.get("expected_specs") if isinstance(data.get("expected_specs"), dict) else {}
    intake_data = data.get("intake") or {}
    intake_mode = intake_data.get("mode", "routed") if isinstance(intake_data, dict) else "routed"
    if intake_mode not in _INTAKE_MODES:
        intake_mode = "routed"
    output_data = data.get("output_specs") or {}
    output_mode = (
        output_data.get("mode", "uniform") if isinstance(output_data, dict) else "uniform"
    )
    if output_mode not in _OUTPUT_SPEC_MODES:
        output_mode = "uniform"

    notes: list[str] = []
    if "schema_version" not in data:
        schema_version = 1
    else:
        schema_version_raw = data["schema_version"]
        if schema_version_raw != 2:
            raise ConfigInvalidError(
                "This show_config.json was saved by a different version of this tool "
                f"(schema_version {schema_version_raw!r})."
            )
        schema_version = 2

    raw_strictness = data.get("validation_strictness", {})
    if raw_strictness is None:
        raw_strictness = {}
    if not isinstance(raw_strictness, dict):
        raise ConfigInvalidError("Field 'validation_strictness' must be an object")
    strictness = _strictness_with_defaults(raw_strictness, notes)

    for index, screen in enumerate(screens):
        raw = screen.resolution
        parsed = screen.size
        if raw and parsed is not None:
            canonical = f"{parsed[0]}x{parsed[1]}"
            if raw != canonical:
                notes.append(
                    f'screens[{index}].resolution "{raw}" was read as {canonical}.'
                )
                screen.resolution = canonical

    notes.extend(load_pattern_notes(data))

    expected_codecs = data.get("expected_codecs")
    preferred_codecs = data.get("preferred_codecs")

    return ShowConfig(
        schema_version=schema_version,
        preset=str(data.get("preset", "pixera") or "pixera"),
        show_name=str(data.get("show_name", "") or ""),
        show_date=str(data.get("show_date", "") or ""),
        operator=OperatorConfig(
            name=str(operator.get("name", "") or ""),
            email=str(operator.get("email", "") or ""),
            company_name=str(operator.get("company_name", "") or "").strip(),
        ),
        expected_specs=ExpectedSpecs(
            framerate=_opt_float(sd.get("framerate")),
            color_space=sd.get("color_space"),
            color_range=sd.get("color_range"),
            audio_sample_rate=_opt_int(sd.get("audio_sample_rate")),
            audio_channels=_opt_int(sd.get("audio_channels")),
            audio_bit_depth=_parse_audio_bit_depth(sd),
        ),
        expected_codecs=list(expected_codecs) if isinstance(expected_codecs, list) else [],
        preferred_codecs=list(preferred_codecs) if isinstance(preferred_codecs, list) else [],
        screens=screens,
        validation_strictness=strictness,
        intake=IntakeConfig(mode=intake_mode),
        output_specs=OutputSpecsConfig(mode=output_mode),
        delivery=_parse_delivery(data.get("delivery")),
        filename_convention=_parse_filename_convention(data.get("filename_convention")),
        expected_media=parse_expected_media(data.get("expected_media")),
        load_notes=notes,
        test_patterns=loaded_show_settings(data),
    )


def create_starter_config(show_root: Path) -> Path:
    """Copy the starter config template into show_root/show_config.json. Returns the new path."""
    dest = show_root / "show_config.json"
    if dest.exists():
        raise ConfigError(f"show_config.json already exists at: {dest}")
    source = _TEMPLATES_DIR / "show_config_starter.json"
    shutil.copy2(source, dest)
    return dest


def save_config(show_root: Path, data: dict) -> Path:
    """Validate and write show_config.json. Returns the config path.

    The previous file is left untouched until an atomic replace. A one-generation
    backup is written to show_config.json.bak when a config already exists.
    """
    from modules.fsutil import atomic_write_text

    validate_config(data, for_save=True)
    config_path = show_root / "show_config.json"
    atomic_write_text(
        config_path,
        json.dumps(data, indent=2, ensure_ascii=False),
        keep_backup=True,
    )
    return config_path


def read_config_dict(show_root: Path) -> dict:
    """Load show_config.json as a JSON object, with plain-language errors."""
    config_path = show_root / "show_config.json"
    if not config_path.exists():
        raise ConfigNotFoundError(f"No show_config.json found at: {show_root}")
    hint = _backup_hint(config_path)
    try:
        text = config_path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise ConfigInvalidError(
            f"Can't read show_config.json (is another program using it?).{hint}"
        ) from exc
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ConfigInvalidError(
            f"show_config.json isn't valid JSON (line {exc.lineno}, column {exc.colno}).{hint}"
        ) from exc
    if not isinstance(data, dict):
        raise ConfigInvalidError(
            "show_config.json must contain a JSON object, "
            f"but this file contains {_json_kind(data)}.{hint}"
        )
    return data


# ---------------------------------------------------------------------------
# v1 → v2 helpers
# ---------------------------------------------------------------------------

def is_v1_config(data: dict) -> bool:
    """Return True if data lacks a schema_version field (i.e., was written by v1)."""
    return "schema_version" not in data


def migrate_v1_to_v2(data: dict) -> dict:
    """Return a new dict with schema_version=2 and preset='pixera' prepended.

    All existing fields are preserved exactly. The original dict is not mutated.
    """
    migrated: dict = {"schema_version": 2, "preset": "pixera"}
    migrated.update(data)
    operator = migrated.get("operator")
    if isinstance(operator, dict):
        operator.setdefault("company_name", "REPLACE_WITH_COMPANY_NAME")
    return migrated


def migrate_v1_config(show_root: Path) -> Path:
    """Migrate a v1 show_config.json to v2 in place, writing a backup first.

    Steps:
        1. Read and parse show_config.json (raises ConfigInvalidError if not valid JSON).
        2. Verify the config is v1 (raises ConfigError if schema_version already present).
        3. Write backup to show_config.v1.bak.json (raises ConfigError if it already exists).
        4. Write the v2 config back to show_config.json.

    Returns:
        Path to the backup file.

    Raises:
        ConfigNotFoundError: show_config.json does not exist.
        ConfigInvalidError:  show_config.json is not valid JSON.
        ConfigError:         Config is already v2, or backup file already exists.
    """
    config_path = show_root / "show_config.json"
    backup_path = show_root / "show_config.v1.bak.json"

    if not config_path.exists():
        raise ConfigNotFoundError(f"No show_config.json found at: {show_root}")

    # Parse first — no writes until we know the file is valid JSON
    try:
        original_text = config_path.read_text(encoding="utf-8")
        data = json.loads(original_text)
    except json.JSONDecodeError as exc:
        raise ConfigInvalidError(
            f"show_config.json is not valid JSON and cannot be migrated: {exc}"
        ) from exc

    if not is_v1_config(data):
        raise ConfigError(
            "show_config.json already has a schema_version field — migration is not needed."
        )

    if backup_path.exists():
        raise ConfigError(
            f"Backup file already exists: {backup_path.name}\n"
            "Remove or rename it manually, then retry migration."
        )

    from modules.fsutil import atomic_write_text

    # Write backup before touching the original. Both writes are atomic.
    atomic_write_text(backup_path, original_text)
    v2_data = migrate_v1_to_v2(data)
    atomic_write_text(
        config_path,
        json.dumps(v2_data, indent=2, ensure_ascii=False),
    )

    return backup_path
