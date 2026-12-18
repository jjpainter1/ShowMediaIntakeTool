"""Test pattern settings: defaults, merging, validation, derived values, and names.

This is the one place that knows the rules for the optional test-pattern keys in
show_config.json. The GUI only displays what this module returns.

Merge order for settings: built-in defaults, then the show-wide "test_patterns"
object, then the screen's "test_pattern.overrides". Keys merge one by one
inside each group.

Loading is permissive (a bad value falls back to its default, with one plain
note). Saving is strict (a bad value is refused with a plain-English message).
Nothing here reads or writes files.
"""

from __future__ import annotations

import copy
import math
import re
from datetime import date

MAX_SIDE = 16384
MAX_PIXELS = 268_435_456
WARN_PIXELS = 100_000_000
MAX_PANELS = 20_000
MAX_BLEND_DISPLAYS = 64
MAX_DISPLAY_NAME_LENGTH = 64

SCREEN_TYPES = ("led", "projection", "display")
STYLES = ("led_color", "led_gray", "projection", "projection_blend")
LED_STYLES = ("led_color", "led_gray")

STYLE_LABELS = {
    "led_color": "LED Color",
    "led_gray": "LED Gray",
    "projection": "Projection",
    "projection_blend": "Blended Projection",
}

DEFAULT_SCREEN_TYPE = "projection"
DEFAULT_PANEL_RESOLUTION = "192x192"

OUTPUT_FOLDER_PARTS = ("Media", "_REFERENCE", "TestPatterns")
OUTPUT_FOLDER = "\\".join(OUTPUT_FOLDER_PARTS)

DEFAULTS: dict = {
    "info": {
        "enabled": True,
        "project_name": True,
        "project_name_override": "",
        "screen_id": True,
        "display_name": True,
        "resolution": True,
        "count": True,
        "ratio": True,
        "generated": True,
        "size_percent": 100,
    },
    "layers": {
        "panel_labels": True,
        "edge_labels": True,
        "circles": True,
        "diagonals": True,
        "crosshair": True,
        "grid": True,
    },
    "projection": {"square_px": 120},
    "led_gray": {
        "panel_color_1": "#9c9c9c",
        "panel_color_2": "#525252",
        "grid_color": "#d62828",
        "text_color": "#ffffff",
        "crosshair_color": "#ffffff",
        "grid_line_px": 3,
        "crosshair_px": 4,
        "crosshair_length_px": None,
    },
    "horizontal_line": {
        "enabled": False,
        "color": "#00ff00",
        "thickness_px": 4,
        "y_percent": 50,
        "above_info_block": False,
    },
    "reference_in_spec": False,
}

GROUPS = ("info", "layers", "projection", "led_gray", "horizontal_line")

_COLOR_RE = re.compile(r"\A#[0-9A-Fa-f]{6}\Z")
_SIZE_RE = re.compile(r"\A(\d+)x(\d+)\Z")
_FILENAME_SAFE_RE = re.compile(r"\A[A-Za-z0-9_-]+\Z")
# Show names may contain spaces; they are fine in PNG file names on Windows and Linux.
_SHOW_NAME_FILE_RE = re.compile(r"\A[A-Za-z0-9_ -]+\Z")
_DISPLAY_NAME_RE = re.compile(r"\A[A-Za-z0-9 _.()&-]+\Z")


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def _is_int(value: object) -> bool:
    """True for a whole number. JSON 4.0 counts; True/False do not."""
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return True
    return isinstance(value, float) and math.isfinite(value) and value.is_integer()


def _is_number(value: object) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return True
    return isinstance(value, float) and math.isfinite(value)


def _shown(value: object) -> str:
    if isinstance(value, str):
        return value
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    return "a list" if isinstance(value, list) else "an object"


def parse_size(text: object) -> tuple[int, int] | None:
    """Parse a strict ``WxH`` size with sides from 1 to 32768, else None."""
    if not isinstance(text, str):
        return None
    match = _SIZE_RE.match(text)
    if match is None:
        return None
    width, height = int(match.group(1)), int(match.group(2))
    if not (1 <= width <= 32768 and 1 <= height <= 32768):
        return None
    return width, height


def _screen_label(screen: dict, index: int | None = None) -> str:
    sid = screen.get("id")
    if isinstance(sid, str) and sid.strip():
        return sid.strip()
    if index is not None:
        return f"Screen {index + 1}"
    return "This screen"


def _screen_size(screen: dict) -> tuple[int, int] | None:
    raw = screen.get("resolution")
    if not raw or not isinstance(raw, str):
        return None
    from modules.config import parse_resolution

    size = parse_resolution(raw)
    if size is None or size[0] < 1 or size[1] < 1:
        return None
    return size


# ---------------------------------------------------------------------------
# Setting checks. Each returns an error message or None.
# ---------------------------------------------------------------------------

def _check_bool(value: object, label: str) -> str | None:
    if isinstance(value, bool):
        return None
    return f"{label} has to be on or off."


def _check_color(value: object, label: str) -> str | None:
    if isinstance(value, str) and _COLOR_RE.match(value):
        return None
    return f"Colour '{_shown(value)}' isn't valid. Use six digits like #D62828."


def _int_range(low: int, high: int | None, message: str):
    def check(value: object, label: str) -> str | None:
        if _is_int(value) and int(value) >= low and (high is None or int(value) <= high):
            return None
        return message
    return check


PROJECT_NAME_OVERRIDE_MAX = 120


def _check_project_name_override(value: object, label: str) -> str | None:
    if isinstance(value, str) and len(value.strip()) <= PROJECT_NAME_OVERRIDE_MAX:
        return None
    return f"{label} has to be text of {PROJECT_NAME_OVERRIDE_MAX} characters or fewer."


def _check_size_percent(value: object, label: str) -> str | None:
    if _is_number(value) and 50 <= value <= 200:  # type: ignore[operator]
        return None
    return "Info block size has to be from 50 to 200 %."


def _check_y_percent(value: object, label: str) -> str | None:
    if _is_number(value) and 0 <= value <= 100:  # type: ignore[operator]
        return None
    return "Horizontal line position has to be from 0 to 100 %."


def _check_crosshair_length(value: object, label: str) -> str | None:
    if value is None or (_is_int(value) and int(value) >= 1):
        return None
    return "Crosshair length has to be a whole number of at least 1 px, or empty for full width."


def _line_thickness_check(canvas_height: int | None):
    limit = canvas_height if canvas_height else 32768

    def check(value: object, label: str) -> str | None:
        if _is_int(value) and 1 <= int(value) <= limit:
            return None
        return f"Horizontal line thickness has to be from 1 to {limit} px."
    return check


def _schema(canvas_height: int | None) -> dict:
    line = _int_range(1, 64, "Line thickness has to be from 1 to 64 px.")
    return {
        "info": {
            "enabled": ("Info block", _check_bool),
            "project_name": ("Project name line", _check_bool),
            "project_name_override": ("Project Name", _check_project_name_override),
            "screen_id": ("Screen ID line", _check_bool),
            "display_name": ("Display name line", _check_bool),
            "resolution": ("Resolution line", _check_bool),
            "count": ("Count line", _check_bool),
            "ratio": ("Ratio line", _check_bool),
            "generated": ("Generated line", _check_bool),
            "size_percent": ("Info block size", _check_size_percent),
        },
        "layers": {
            key: (key.replace("_", " ").capitalize(), _check_bool)
            for key in DEFAULTS["layers"]
        },
        "projection": {
            "square_px": ("Square size", _int_range(40, 480, "Square size has to be from 40 to 480 px.")),
        },
        "led_gray": {
            "panel_color_1": ("Panel colour 1", _check_color),
            "panel_color_2": ("Panel colour 2", _check_color),
            "grid_color": ("Grid colour", _check_color),
            "text_color": ("Text colour", _check_color),
            "crosshair_color": ("Crosshair colour", _check_color),
            "grid_line_px": ("Grid line thickness", line),
            "crosshair_px": ("Crosshair thickness", line),
            "crosshair_length_px": ("Crosshair length", _check_crosshair_length),
        },
        "horizontal_line": {
            "enabled": ("Horizontal line", _check_bool),
            "color": ("Horizontal line colour", _check_color),
            "thickness_px": ("Horizontal line thickness", _line_thickness_check(canvas_height)),
            "y_percent": ("Horizontal line position", _check_y_percent),
            "above_info_block": ("Horizontal line layering", _check_bool),
        },
    }


_FRACTIONAL_KEYS = {"size_percent", "y_percent"}


def _normalize_value(key: str, value: object) -> object:
    if key not in _FRACTIONAL_KEYS and _is_int(value):
        return int(value)
    if (key == "color" or key.endswith("_color")) and isinstance(value, str):
        return value.lower()
    if key == "project_name_override" and isinstance(value, str):
        return value.strip()
    return value


def _settings_problems(
    settings: object,
    *,
    where: str,
    canvas_height: int | None,
    strict: bool,
    notes: list[str] | None = None,
) -> tuple[list[str], dict]:
    """Check one settings object (show ``test_patterns`` or screen overrides).

    Returns (problems, cleaned copy holding only recognised, valid keys).
    In permissive mode bad values are dropped (so defaults apply) and noted.
    Unknown keys are ignored here and stay in the file.
    """
    problems: list[str] = []
    cleaned: dict = {}
    if settings is None:
        return problems, cleaned

    def bad(message: str, note: str) -> None:
        if strict:
            problems.append(message)
        elif notes is not None:
            notes.append(note)

    if not isinstance(settings, dict):
        bad(f"{where} has to be an object.", f"{where} was not an object; using defaults.")
        return problems, cleaned

    schema = _schema(canvas_height)
    for group in GROUPS:
        if group not in settings or settings[group] is None:
            continue
        value = settings[group]
        if not isinstance(value, dict):
            bad(
                f"{where}.{group} has to be an object.",
                f"{where}.{group} was not an object; using defaults.",
            )
            continue
        out: dict = {}
        for key, item in value.items():
            if key not in schema[group]:
                continue  # unknown keys are kept in the file and ignored here
            if item is None and not (group == "led_gray" and key == "crosshair_length_px"):
                bad(
                    schema[group][key][1](item, schema[group][key][0]) or "",
                    f'{where}.{group}.{key} "null" was not recognised; using the default.',
                )
                continue
            checker = schema[group][key][1]
            problem = checker(item, schema[group][key][0])
            if problem is None:
                out[key] = _normalize_value(key, item)
            else:
                bad(problem, f'{where}.{group}.{key} "{_shown(item)}" was not recognised; using the default.')
        cleaned[group] = out

    if settings.get("reference_in_spec") is not None:
        value = settings["reference_in_spec"]
        if isinstance(value, bool):
            cleaned["reference_in_spec"] = value
        else:
            bad(
                "Reference in spec has to be on or off.",
                f'{where}.reference_in_spec "{_shown(value)}" was not recognised; using the default.',
            )
    return problems, cleaned


def merge_settings(*layers: dict) -> dict:
    """defaults <- each layer in order, key by key inside each group."""
    result = copy.deepcopy(DEFAULTS)
    for layer in layers:
        for key, value in copy.deepcopy(layer).items():
            if key in GROUPS and isinstance(value, dict):
                result[key].update(value)
            else:
                result[key] = value
    return result


# ---------------------------------------------------------------------------
# Blend layouts and derived values
# ---------------------------------------------------------------------------

def default_style(screen_type: str, has_blend: bool) -> str:
    if has_blend:
        return "projection_blend"
    return "led_color" if screen_type == "led" else "projection"


def _blend_problems(blend: object, label: str) -> tuple[list[str], dict | None]:
    """Validate a blend layout. Returns (problems, parsed layout or None)."""
    if not isinstance(blend, dict):
        return [f"The blend layout for {label} has to be an object."], None
    problems: list[str] = []
    displays = blend.get("displays")
    cols = rows = None
    if isinstance(displays, dict):
        cols, rows = displays.get("cols"), displays.get("rows")
    if not (_is_int(cols) and _is_int(rows) and 1 <= int(cols) <= 16 and 1 <= int(rows) <= 16):  # type: ignore[arg-type]
        problems.append("Blend columns and rows have to be from 1 to 16.")
    size = parse_size(blend.get("display_resolution"))
    if size is None:
        problems.append(
            f"Blend display size '{_shown(blend.get('display_resolution'))}' isn't valid. "
            "Use two whole numbers like 1920x1080."
        )
    overlap = blend.get("overlap")
    if isinstance(overlap, dict):
        ox, oy = overlap.get("x", 0), overlap.get("y", 0)
    elif overlap is None:
        ox = oy = 0
    else:
        ox = oy = None
    if not (_is_int(ox) and _is_int(oy) and int(ox) >= 0 and int(oy) >= 0):  # type: ignore[arg-type]
        problems.append("Blend overlap has to be a whole number of pixels, 0 or more.")
    if problems:
        return problems, None
    cols, rows = int(cols), int(rows)  # type: ignore[arg-type]
    ox, oy = int(ox), int(oy)  # type: ignore[arg-type]
    dw, dh = size  # type: ignore[misc]
    if cols * rows > MAX_BLEND_DISPLAYS:
        problems.append(f"A blend layout can have at most {MAX_BLEND_DISPLAYS} displays.")
    if ox >= dw:
        problems.append(f"Overlap has to be smaller than the display ({dw} px).")
    if oy >= dh:
        problems.append(f"Overlap has to be smaller than the display ({dh} px).")
    if problems:
        return problems, None
    return [], {
        "cols": cols, "rows": rows,
        "display_w": dw, "display_h": dh,
        "overlap_x": ox, "overlap_y": oy,
    }


def blend_canvas(layout: dict) -> tuple[int, int]:
    """Canvas size of a parsed blend layout."""
    width = layout["cols"] * layout["display_w"] - (layout["cols"] - 1) * layout["overlap_x"]
    height = layout["rows"] * layout["display_h"] - (layout["rows"] - 1) * layout["overlap_y"]
    return width, height


def blend_offsets(layout: dict, screen_w: int | None, screen_h: int | None) -> tuple[int, int]:
    """Offset of the blend raster on the screen canvas.

    When the blend raster is larger than the screen (overscan), the raster is
    centered on the screen, so the offset is negative. Otherwise it is 0.
    """
    bw, bh = blend_canvas(layout)
    ox = -((bw - screen_w) // 2) if screen_w is not None and bw > screen_w else 0
    oy = -((bh - screen_h) // 2) if screen_h is not None and bh > screen_h else 0
    return ox, oy


def blend_overscan_note(layout: dict, screen_w: int, screen_h: int, label: str) -> str | None:
    """Informational note when the blend raster is larger than the screen."""
    bw, bh = blend_canvas(layout)
    if bw < screen_w or bh < screen_h or (bw == screen_w and bh == screen_h):
        return None
    parts = []
    if bw > screen_w:
        left = (bw - screen_w) // 2
        right = bw - screen_w - left
        parts.append(f"{left} px overscan per side" if left == right else f"{left} px overscan left, {right} px right")
    if bh > screen_h:
        top = (bh - screen_h) // 2
        bottom = bh - screen_h - top
        parts.append(f"{top} px overscan top and bottom" if top == bottom else f"{top} px overscan top, {bottom} px bottom")
    return (
        f"Blend raster is {bw} x {bh}, centered on {screen_w} x {screen_h} "
        f"({'; '.join(parts)})."
    )


def blend_zones(layout: dict, screen_w: int | None = None, screen_h: int | None = None) -> dict:
    """Overlap bands and projector rectangles for a parsed blend layout.

    Coordinates are in screen pixels. When the blend raster is larger than the
    screen, the layout is centered, so outer projectors can start at negative x/y.
    """
    cols, rows = layout["cols"], layout["rows"]
    dw, dh = layout["display_w"], layout["display_h"]
    ox, oy = layout["overlap_x"], layout["overlap_y"]
    width, height = blend_canvas(layout)
    off_x, off_y = blend_offsets(layout, screen_w, screen_h)
    step_x, step_y = dw - ox, dh - oy
    vertical = [
        {"x": off_x + c * step_x, "width": ox, "y": off_y, "height": height}
        for c in range(1, cols) if ox > 0
    ]
    horizontal = [
        {"y": off_y + r * step_y, "height": oy, "x": off_x, "width": width}
        for r in range(1, rows) if oy > 0
    ]
    projectors = []
    for r in range(rows):
        for c in range(cols):
            projectors.append({
                "label": f"P{len(projectors) + 1}",
                "x": off_x + c * step_x, "y": off_y + r * step_y, "width": dw, "height": dh,
            })
    return {"vertical": vertical, "horizontal": horizontal, "projectors": projectors}


def grid_counts(width: int, height: int, cell_w: int, cell_h: int) -> dict:
    """Columns, rows, count, and the size of a partial last column or row."""
    cols = math.ceil(width / cell_w)
    rows = math.ceil(height / cell_h)
    return {
        "cols": cols,
        "rows": rows,
        "count": cols * rows,
        "last_col_px": width - (cols - 1) * cell_w,
        "last_row_px": height - (rows - 1) * cell_h,
    }


def render_limit(width: int, height: int, label: str) -> tuple[str, str | None]:
    """``ok``, ``warn_large``, or ``too_large`` plus its message."""
    if width > MAX_SIDE or height > MAX_SIDE or width * height > MAX_PIXELS:
        return "too_large", (
            f"{label} is {width} x {height} px. One test pattern can be at most {MAX_SIDE} px "
            "on a side and 268 million pixels in total. Large-canvas export isn't available yet."
        )
    if width * height > WARN_PIXELS:
        megapixels = round(width * height / 1_000_000)
        return "warn_large", (
            f"{label} is {megapixels} megapixels. Exporting will take a while and the file will be large."
        )
    return "ok", None


def pattern_filename(screen_id: object, show_name: object, width: int, height: int) -> str | None:
    """``<ScreenID>_<ShowName>_TestPattern_<W>x<H>.png``, or None if a part is unsafe."""
    if not (isinstance(screen_id, str) and _FILENAME_SAFE_RE.match(screen_id)):
        return None
    if not (isinstance(show_name, str) and show_name.strip() and _SHOW_NAME_FILE_RE.match(show_name.strip())):
        return None
    show_name = show_name.strip()
    return f"{screen_id}_{show_name}_TestPattern_{width}x{height}.png"


# ---------------------------------------------------------------------------
# Reading one screen's pattern fields
# ---------------------------------------------------------------------------

class _ScreenRead:
    def __init__(self) -> None:
        self.screen_type = DEFAULT_SCREEN_TYPE
        self.panel_resolution = DEFAULT_PANEL_RESOLUTION
        self.panel: tuple[int, int] = (192, 192)
        self.blend_raw: object = None
        self.style: str | None = None
        self.overrides: object = None
        self.problems: list[tuple[str, str]] = []  # (field, message)
        self.notes: list[str] = []


def _read_screen(screen: dict, *, strict: bool, where: str, label: str) -> _ScreenRead:
    out = _ScreenRead()

    def bad(field: str, message: str, note: str) -> None:
        if strict:
            out.problems.append((field, message))
        else:
            out.notes.append(note)

    if screen.get("screen_type") is not None:
        value = screen["screen_type"]
        if isinstance(value, str) and value in SCREEN_TYPES:
            out.screen_type = value
        else:
            bad(
                "screen_type",
                "Screen type has to be LED, Projection or Display.",
                f'{where}.screen_type "{_shown(value)}" was not recognised; using projection.',
            )

    if screen.get("panel_resolution") is not None:
        value = screen["panel_resolution"]
        size = parse_size(value)
        if size is not None:
            out.panel = size
            out.panel_resolution = f"{size[0]}x{size[1]}"
        else:
            bad(
                "panel_resolution",
                f"Panel size {_shown(value)} isn't valid. Use two whole numbers like 192x192.",
                f'{where}.panel_resolution "{_shown(value)}" was not recognised; using 192x192.',
            )

    if screen.get("blend") is not None:
        out.blend_raw = screen["blend"]

    tp = screen.get("test_pattern")
    if tp is not None:
        if not isinstance(tp, dict):
            bad(
                "test_pattern",
                f"Pattern settings for {label} have to be an object.",
                f"{where}.test_pattern was not an object; using defaults.",
            )
        else:
            if tp.get("style") is not None:
                style = tp["style"]
                if isinstance(style, str) and style in STYLES:
                    out.style = style
                else:
                    bad(
                        "test_pattern",
                        "Pattern style has to be LED Color, LED Gray, Projection or Blended Projection.",
                        f'{where}.test_pattern.style "{_shown(style)}" was not recognised; using the default style.',
                    )
            if tp.get("overrides") is not None:
                out.overrides = tp["overrides"]
                if not isinstance(out.overrides, dict):
                    bad(
                        "test_pattern",
                        f"Pattern overrides for {label} have to be an object.",
                        f"{where}.test_pattern.overrides was not an object; using defaults.",
                    )
                    out.overrides = None
    return out


# ---------------------------------------------------------------------------
# Resolving one screen
# ---------------------------------------------------------------------------

def resolve_screen(
    screen: dict,
    show_test_patterns: object = None,
    show_name: object = "",
    *,
    index: int | None = None,
    strict: bool = True,
    today: date | None = None,
) -> dict:
    """Everything the renderer and the export need for one screen. Never raises on bad input."""
    if not isinstance(screen, dict):
        screen = {}
    label = _screen_label(screen, index)
    where = f"screens[{index}]" if index is not None else "screen"
    read = _read_screen(screen, strict=strict, where=where, label=label)
    errors: list[tuple[str, str]] = list(read.problems)
    warnings: list[str] = []

    size = _screen_size(screen)
    canvas_height = size[1] if size else None

    _, show_clean = _settings_problems(
        show_test_patterns, where="test_patterns", canvas_height=canvas_height, strict=False
    )
    override_problems, override_clean = _settings_problems(
        read.overrides,
        where=f"{where}.test_pattern.overrides",
        canvas_height=canvas_height,
        strict=strict,
    )
    errors.extend(("test_pattern", message) for message in override_problems)
    settings = merge_settings(show_clean, override_clean)

    has_blend = read.blend_raw is not None
    style = read.style or default_style(read.screen_type, has_blend)
    settings["style"] = style
    settings["screen_type"] = read.screen_type
    settings["panel_resolution"] = read.panel_resolution

    layout = None
    if has_blend:
        blend_problems, layout = _blend_problems(read.blend_raw, label)
        errors.extend(("blend", message) for message in blend_problems)
        if style != "projection_blend":
            errors.append(("blend", f"A blend layout only works with the Blended Projection style ({label})."))
    elif style == "projection_blend":
        errors.append(("blend", f"Blended Projection needs a blend layout for {label}."))
    settings["blend"] = copy.deepcopy(read.blend_raw) if isinstance(read.blend_raw, dict) else None

    derived: dict = {}
    lines: dict = {}
    render = "ok"
    filename = None
    canvas = None

    if size is None:
        errors.append(("resolution", f"{label} has no resolution yet, so a pattern can't be made."))
    else:
        width, height = size
        canvas = {"width": width, "height": height}
        if layout is not None and style == "projection_blend":
            bw, bh = blend_canvas(layout)
            if bw < width or bh < height:
                errors.append((
                    "blend",
                    f"The blend layout makes a {bw}x{bh} canvas, which can't cover {label} at {width}x{height}. "
                    "Add projectors or reduce the overlap.",
                ))
            else:
                note = blend_overscan_note(layout, width, height, label)
                if note:
                    warnings.append(note)

        if style in LED_STYLES:
            pw, ph = read.panel
            if pw > width:
                errors.append(("panel_resolution", f"{label} is {width} px wide but its panels are {pw} px wide."))
            if ph > height:
                errors.append(("panel_resolution", f"{label} is {height} px tall but its panels are {ph} px tall."))
            grid = grid_counts(width, height, pw, ph)
            grid["panel_w"], grid["panel_h"] = pw, ph
            derived["panels"] = grid
            if grid["count"] > MAX_PANELS:
                errors.append(("panel_resolution", f"That would be {grid['count']:,} panels. Check the panel size."))
            if pw <= width and width % pw:
                warnings.append(f"{width} isn't a multiple of {pw}. The last column is {grid['last_col_px']} px wide.")
            if ph <= height and height % ph:
                warnings.append(f"{height} isn't a multiple of {ph}. The last row is {grid['last_row_px']} px tall.")
            count_line = f"Panels: {grid['cols']} × {grid['rows']} ({pw} × {ph} px)"
        else:
            square = int(settings["projection"]["square_px"])
            grid = grid_counts(width, height, square, square)
            grid["square_px"] = square
            derived["squares"] = grid
            count_line = f"Squares: {grid['cols']} × {grid['rows']} = {grid['count']} ({square} px)"

        if layout is not None and style == "projection_blend":
            derived["blend"] = {
                "displays": {"cols": layout["cols"], "rows": layout["rows"]},
                "display_resolution": f"{layout['display_w']}x{layout['display_h']}",
                "overlap": {"x": layout["overlap_x"], "y": layout["overlap_y"]},
                "zones": blend_zones(layout, width, height),
            }

        derived["ratio"] = round(width / height, 2)
        day = (today or date.today()).isoformat()
        name = screen.get("name")
        lines = {
            "project_name": (
                str(settings["info"].get("project_name_override") or "").strip() or str(show_name or "")
            ).upper(),
            "screen_id": str(screen.get("id") or ""),
            "display_name": name.strip() if isinstance(name, str) else "",
            "resolution": f"{width} × {height} px",
            "count": count_line,
            "ratio": f"Ratio: {width / height:.2f} : 1",
            "generated": f"Generated {day} · {STYLE_LABELS[style]}",
        }
        if layout is not None and style == "projection_blend":
            ox, oy = layout["overlap_x"], layout["overlap_y"]
            if ox == oy or oy == 0:
                overlap_text = f"{ox} px"
            elif ox == 0:
                overlap_text = f"{oy} px"
            else:
                overlap_text = f"{ox} × {oy} px"
            lines["blend_summary"] = (
                f"{layout['cols'] * layout['rows']} projectors · "
                f"{layout['display_w']} × {layout['display_h']} · overlap {overlap_text}"
            )

        render, limit_message = render_limit(width, height, label)
        if render == "too_large" and limit_message:
            errors.append(("resolution", limit_message))
        elif render == "warn_large" and limit_message:
            warnings.append(limit_message)
        filename = pattern_filename(screen.get("id"), show_name, width, height)

    return {
        "index": index,
        "id": screen.get("id"),
        "style": style,
        "screen_type": read.screen_type,
        "canvas": canvas,
        "settings": settings,
        "derived": derived,
        "lines": lines,
        "filename": filename,
        "folder": OUTPUT_FOLDER,
        "render": render,
        "errors": [{"field": f, "message": m} for f, m in errors],
        "warnings": warnings,
        "load_notes": read.notes,
    }


# ---------------------------------------------------------------------------
# Save-time (strict) issues, used by screen_issues() and validate_config()
# ---------------------------------------------------------------------------

def screen_pattern_issues(index: int, screen: dict) -> list:
    """Strict problems with one screen's pattern fields.

    A missing resolution, and a canvas over the export size limits, never block a save.
    """
    from modules.config import ScreenIssue

    result = resolve_screen(screen, None, "", index=index, strict=True)
    issues = []
    for item in result["errors"]:
        message = item["message"]
        if "can't be made" in message or "isn't available yet" in message:
            continue
        issues.append(ScreenIssue(index, item["field"], message))
    return issues


def show_pattern_issues(test_patterns: object) -> list:
    """Strict problems with the top-level ``test_patterns`` object.

    The horizontal line thickness is checked against each screen's height by
    the check endpoint; here it is only checked against the largest allowed side.
    """
    from modules.config import ScreenIssue

    problems, _ = _settings_problems(
        test_patterns, where="test_patterns", canvas_height=None, strict=True
    )
    return [ScreenIssue(None, "test_patterns", message) for message in problems]


# ---------------------------------------------------------------------------
# Load-time (permissive) notes and parsed fields
# ---------------------------------------------------------------------------

def load_pattern_notes(data: dict) -> list[str]:
    """Plain notes for present-but-unrecognised test pattern values. Missing keys give none."""
    notes: list[str] = []
    if data.get("test_patterns") is not None:
        _settings_problems(
            data["test_patterns"], where="test_patterns", canvas_height=None, strict=False, notes=notes
        )
    screens = data.get("screens")
    if isinstance(screens, list):
        index = -1
        for entry in screens:
            if not isinstance(entry, dict):
                continue
            if not str(entry.get("id", "") or "").strip():
                continue  # _build_show_config skips these too
            index += 1
            where = f"screens[{index}]"
            read = _read_screen(entry, strict=False, where=where, label="")
            notes.extend(read.notes)
            if read.blend_raw is not None and not isinstance(read.blend_raw, dict):
                notes.append(f"{where}.blend was not an object; ignored.")
            _settings_problems(
                read.overrides,
                where=f"{where}.test_pattern.overrides",
                canvas_height=None,
                strict=False,
                notes=notes,
            )
    return notes


def loaded_screen_fields(entry: dict) -> dict:
    """Optional pattern fields for ScreenConfig, falling back to defaults. Never raises."""
    read = _read_screen(entry, strict=False, where="screen", label="")
    blend = entry.get("blend") if isinstance(entry.get("blend"), dict) else None
    tp = entry.get("test_pattern") if isinstance(entry.get("test_pattern"), dict) else None
    return {
        "screen_type": read.screen_type,
        "panel_resolution": read.panel_resolution,
        "blend": copy.deepcopy(blend),
        "test_pattern": copy.deepcopy(tp),
    }


def loaded_show_settings(data: dict) -> dict | None:
    value = data.get("test_patterns")
    return copy.deepcopy(value) if isinstance(value, dict) else None


# ---------------------------------------------------------------------------
# The check endpoint
# ---------------------------------------------------------------------------

def check(body: dict) -> dict:
    """Validate and resolve test pattern settings for a show. No disk access."""
    from modules.config import ScreenIssue, screen_issues

    show_name = body.get("show_name", "")
    screens = body.get("screens", [])
    show_settings = body.get("test_patterns")

    if not isinstance(screens, list):
        return {
            "ok": False,
            "errors": [ScreenIssue(None, "screens", "Field 'screens' must be an array").as_dict()]
            + [issue.as_dict() for issue in show_pattern_issues(show_settings)],
            "warnings": [],
            "folder": OUTPUT_FOLDER,
            "screens": [],
        }

    errors: list[dict] = []
    warnings: list[dict] = []

    # Existing screen rules (ids, names, resolutions), so the editor and this check agree.
    for issue in screen_issues(screens):
        (errors if issue.level == "error" else warnings).append(issue.as_dict())

    errors.extend(issue.as_dict() for issue in show_pattern_issues(show_settings))
    _, show_clean = _settings_problems(
        show_settings, where="test_patterns", canvas_height=None, strict=False
    )
    show_line = merge_settings(show_clean)["horizontal_line"]

    results = []
    for index, screen in enumerate(screens):
        if not isinstance(screen, dict):
            continue  # already reported by screen_issues
        result = resolve_screen(screen, show_settings, show_name, index=index, strict=True)
        result.pop("load_notes", None)

        # screen_issues already reports this screen's pattern problems; drop repeats later.
        canvas = result["canvas"]
        overrides = screen.get("test_pattern")
        own = None
        if isinstance(overrides, dict) and isinstance(overrides.get("overrides"), dict):
            group = overrides["overrides"].get("horizontal_line")
            if isinstance(group, dict):
                own = group.get("thickness_px")
        if canvas and own is None:
            thickness = show_line.get("thickness_px")
            if _is_int(thickness) and canvas["height"] < int(thickness) <= 32768:
                result["errors"].append({
                    "field": "test_patterns",
                    "message": f"Horizontal line thickness has to be from 1 to {canvas['height']} px.",
                })

        for item in result["errors"]:
            errors.append(ScreenIssue(index, item["field"], item["message"]).as_dict())
        for message in result["warnings"]:
            warnings.append(ScreenIssue(index, "test_pattern", message, "warning").as_dict())
        if (
            result["canvas"]
            and result["filename"] is None
            and isinstance(show_name, str)
            and show_name
            and not _SHOW_NAME_FILE_RE.match(show_name.strip())
        ):
            warnings.append(ScreenIssue(
                index,
                "test_pattern",
                "The show name can't be used in a file name, so the pattern file name can't be built yet.",
                "warning",
            ).as_dict())
        results.append(result)

    unique_errors: list[dict] = []
    for item in errors:
        if item not in unique_errors:
            unique_errors.append(item)

    return {
        "ok": not unique_errors,
        "errors": unique_errors,
        "warnings": warnings,
        "folder": OUTPUT_FOLDER,
        "screens": results,
    }


# ---------------------------------------------------------------------------
# Display names
# ---------------------------------------------------------------------------

def display_name_problem(name: object) -> str | None:
    """Problem with a screen display name, or None. Blank names are not a problem here.

    Allowed: letters, digits, spaces, - _ . ( ) &. At most 64 characters, no
    leading or trailing spaces, no two spaces in a row.
    """
    if name is None:
        return None
    text = name if isinstance(name, str) else str(name)
    if not text.strip():
        return None
    shown = text if len(text) <= 80 else text[:77] + "..."
    if text != text.strip():
        return f"Display name '{shown}' can't start or end with a space."
    if "  " in text:
        return f"Display name '{shown}' can't have two spaces in a row."
    if len(text) > MAX_DISPLAY_NAME_LENGTH:
        return f"Display names can be at most {MAX_DISPLAY_NAME_LENGTH} characters."
    if _DISPLAY_NAME_RE.match(text) is None:
        return (
            f"Display name '{shown}' has invalid characters. "
            "Use letters, digits, spaces, hyphens, underscores, dots, brackets, and &."
        )
    return None
