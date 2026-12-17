"""Generate a filled-in delivery specification Word document from show config."""

from __future__ import annotations

import logging
import re
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import docx
from docx.table import Table, _Row

from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph

from modules.config import ShowConfig, effective_specs_for_screen, is_flat_intake
from modules.filename_parser import (
    DEFAULT_TOKENS,
    build_example_filename,
    build_filename_pattern,
    example_value_for_token,
)

_LOGGER = logging.getLogger("smit")

_TEMPLATES_DIR = Path(__file__).parent.parent / "templates"
_TEMPLATE_PATH = _TEMPLATES_DIR / "spec_template.docx"

# Friendly labels for ffprobe and config tokens. Lookup is normalized
# (lower case, "_" treated as "-"). Unknown tokens stay as written.
_COLOR_SPACE_NAMES: dict[str, str] = {
    "bt709": "Rec. 709",
    "rec709": "Rec. 709",
    "rec.709": "Rec. 709",
    "bt2020": "Rec. 2020",
    "rec2020": "Rec. 2020",
    "rec.2020": "Rec. 2020",
    "bt2020nc": "Rec. 2020 (NCL)",
    "bt2020ncl": "Rec. 2020 (NCL)",
    "bt2020c": "Rec. 2020 (CL)",
    "bt2020cl": "Rec. 2020 (CL)",
    "smpte170m": "Rec. 601",
    "bt470bg": "Rec. 601",
    "bt470m": "Rec. 601",
    "smpte240m": "SMPTE 240M",
    "gbr": "RGB",
    "rgb": "RGB",
    "srgb": "sRGB",
    "iec61966-2-1": "sRGB",
    "smpte431": "DCI-P3",
    "dci-p3": "DCI-P3",
    "smpte432": "Display P3",
    "display-p3": "Display P3",
}

_CODEC_DISPLAY_NAMES: dict[str, str] = {
    "prores_422_proxy": "ProRes 422 Proxy",
    "prores_422_lt": "ProRes 422 LT",
    "prores_422": "ProRes 422",
    "prores_422_hq": "ProRes 422 HQ",
    "prores_4444": "ProRes 4444",
    "prores_4444_xq": "ProRes 4444 XQ",
    "notchlc": "NotchLC",
    "h264": "H.264",
    "h265": "H.265 / HEVC",
    "dnxhd": "DNxHD / DNxHR",
    "mpeg4": "MPEG-4",
    "wmv3": "WMV3",
}

_COLOR_RANGE_TEXT: dict[str, str] = {
    "tv": "video/legal range (luma 16-235). Not full range",
    "pc": "full range",
}

_LEGACY_PATTERN = "SCR##_ContentSlug_v##_YYYYMMDD.ext"
_LEGACY_FILENAME_TOKENS = tuple(DEFAULT_TOKENS)
_AUDIO_TAIL = "Audio extracted at intake - embed in videos, don't deliver separately"
_FRAME_RATE_SUFFIX = "must match across all deliverables for this show"

_TOKEN_FORMAT: dict[str, str] = {
    "show_token": "Show identifier token configured for this delivery",
    "initials": "2-3 letter artist initials (letters only)",
    "screen": "SCR + 2-digit screen number, audience POV L→R",
    "content": "PascalCase, no spaces, special characters limited to “-“ and “_”",
    "version": "Numeric only. Increments only. Never use \"final\" in any form",
    "date": "Render/export date",
}

_INTAKE_NOTE_ROUTED = (
    "Delivery organization: deliver content in separate folders by screen as shown above. "
    "Filenames must include the correct screen prefix so files route to the intended screen."
)
_INTAKE_NOTE_FLAT = (
    "Delivery organization: deliver all files in a single folder. Filenames are preserved as "
    "delivered; the receiving operator assigns content to screens during intake."
)

DEFAULT_SCREEN_NOTES = (
    "See attached screen diagram for physical placement and template files for each "
    "screen's exact pixel dimensions"
)


def spec_output_filename(config: ShowConfig) -> str:
    """File name of the delivery spec for a show: <ShowName>_DeliverySpec.docx."""
    return f"{config.show_name}_DeliverySpec.docx"


def spec_output_path(show_root: Path, config: ShowConfig) -> Path:
    """Where generate_spec writes (and overwrites) the delivery spec."""
    return show_root / spec_output_filename(config)


@dataclass(frozen=True)
class SpecDocStatus:
    """Whether a delivery spec has already been generated for a show."""

    exists: bool
    filename: str
    path: str
    size_bytes: int | None
    modified_at: str | None  # ISO-8601 with the local UTC offset

    def to_dict(self) -> dict:
        return {
            "exists": self.exists,
            "filename": self.filename,
            "path": self.path,
            "size_bytes": self.size_bytes,
            "modified_at": self.modified_at,
        }


def spec_doc_status(show_root: Path, config: ShowConfig) -> SpecDocStatus:
    """Look for an existing delivery spec in the show folder (read-only)."""
    path = spec_output_path(show_root, config)
    try:
        info = path.stat() if path.is_file() else None
    except OSError as exc:
        _LOGGER.warning("Could not read delivery spec file info for %s: %s", path, exc)
        info = None
    if info is None:
        return SpecDocStatus(
            exists=False,
            filename=path.name,
            path=str(path),
            size_bytes=None,
            modified_at=None,
        )
    modified = datetime.fromtimestamp(info.st_mtime).astimezone()
    return SpecDocStatus(
        exists=True,
        filename=path.name,
        path=str(path),
        size_bytes=int(info.st_size),
        modified_at=modified.isoformat(timespec="seconds"),
    )


class SpecGenerationError(Exception):
    """The delivery spec could not be created. The message is plain English."""

    def __init__(self, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


def generate_spec(show_root: Path, config: ShowConfig) -> Path:
    """Fill the spec template from *config* and save to the show root."""
    _require_generatable_config(config)
    if not _TEMPLATE_PATH.is_file():
        _LOGGER.error("Spec template is missing: %s", _TEMPLATE_PATH)
        raise SpecGenerationError(
            "The delivery spec template is missing, so the document could not be created.",
            status_code=500,
        )
    try:
        return _write_spec(show_root, config)
    except SpecGenerationError:
        raise
    except OSError as exc:
        _LOGGER.exception("Could not save the delivery spec in %s", show_root)
        raise SpecGenerationError(
            "The delivery spec could not be saved. Check that the show folder is writable and try again.",
            status_code=500,
        ) from exc
    except Exception as exc:
        _LOGGER.exception("Could not create a delivery spec from the show configuration")
        raise SpecGenerationError(
            "The delivery spec could not be created from this show's configuration."
        ) from exc


def _require_generatable_config(config: ShowConfig) -> None:
    """Refuse a config that cannot fill a spec, before any template work."""
    screens = getattr(config, "screens", None)
    if not isinstance(screens, list) or len(screens) == 0:
        _LOGGER.error("Refusing to build a delivery spec; the show has no screens")
        raise SpecGenerationError(
            "Add at least one screen in Config before generating the delivery spec."
        )
    problems: list[str] = []
    name = getattr(config, "show_name", None)
    if not isinstance(name, str) or not name.strip():
        problems.append("a show name")
    specs = getattr(config, "expected_specs", None)
    if specs is None or not hasattr(specs, "framerate"):
        problems.append("expected specs")
    if getattr(config, "operator", None) is None:
        problems.append("an operator")
    if not problems:
        return
    _LOGGER.error(
        "Refusing to build a delivery spec; configuration is missing %s",
        ", ".join(problems),
    )
    raise SpecGenerationError(
        "This show's configuration is incomplete, so a delivery spec could not be created. "
        "Add a show name, a screen list, and expected specs, then try again."
    )


def _write_spec(show_root: Path, config: ShowConfig) -> Path:
    doc = docx.Document(str(_TEMPLATE_PATH))

    _apply_header_replacements(doc, config)
    _apply_literal_replacements(doc, config)
    _rebuild_screens_table(doc.tables[0], config)
    _fill_optional_screen_notes_paragraph(doc, config)
    _rebuild_folder_structure(doc, config)
    _update_video_specs_table(doc.tables[1], config)
    _rebuild_filename_convention_table(doc.tables[2], config)
    _apply_supplemental_sections(doc, config)

    output_path = spec_output_path(show_root, config)
    doc.save(str(output_path))
    return output_path


def _apply_header_replacements(doc: docx.Document, config: ShowConfig) -> None:
    """Replace project metadata placeholders across body, tables, headers, and footers."""
    company_name = config.operator.company_name or "[Company Name]"
    for para in _iter_document_paragraphs(doc):
        if "[Company Name]" in para.text:
            _replace_company_name(para, company_name)

    replacements = {
        "[Project Name]": config.show_name,
        "[##]": str(len(config.screens)),
        "[Operator Name]": config.operator.name,
        "[email@prestigeav.com]": config.operator.email,
    }
    for para in _iter_document_paragraphs(doc):
        for old, new in replacements.items():
            if old in para.text:
                _replace_in_paragraph(para, {old: new})

    for para in _iter_document_paragraphs(doc):
        if "[YYYY-MM-DD]" in para.text:
            _replace_in_paragraph(para, {"[YYYY-MM-DD]": config.show_date}, count=1)


def _replace_company_name(para, name: str) -> None:
    """Replace company name and apply default (non-placeholder) body color."""
    _replace_in_paragraph(para, {"[Company Name]": name})
    for run in para.runs:
        if name in run.text:
            _clear_run_color(run)


def _apply_literal_replacements(doc: docx.Document, config: ShowConfig) -> None:
    """Replace fixed template example lines with config-driven text."""
    pattern = build_filename_pattern(config)
    example = build_example_filename(config)
    date_compact = _show_date_yyyymmdd(config)

    for para in doc.paragraphs:
        text = para.text
        if _LEGACY_PATTERN in text or _is_filename_pattern_line(text):
            _set_paragraph_text_preserve_style(para, pattern)
        elif text.startswith("Full example:"):
            _set_full_example_line(para, example)
        elif "YYYYMMDD" in text and text.rstrip().endswith("/"):
            if "[Project Name]" in text:
                _replace_in_paragraph(para, {"[Project Name]": config.show_name})
            _replace_in_paragraph(para, {"YYYYMMDD": date_compact})
        elif "are not same content" in text:
            _replace_in_paragraph(para, {"are not same content": "are not the same content"})
        _replace_template_wording(para)


def _replace_template_wording(para) -> None:
    """Clear two awkward sentences that ship in the Word template."""
    replacements = {
        "audience perspective, furthest away left to closest right": (
            "from the audience's view, left to right, starting with the screen furthest away"
        ),
        "Please organize by screen": "please organize by screen",
    }
    for old, new in replacements.items():
        if old in para.text:
            _replace_in_paragraph(para, {old: new})


def _apply_supplemental_sections(doc: docx.Document, config: ShowConfig) -> None:
    """Add intake mode note and optional vendor notes."""
    _insert_intake_mode_note(doc, config)
    _apply_flat_intake_key_rules(doc, config)
    _insert_vendor_notes_section(doc, config)


def _apply_flat_intake_key_rules(doc: docx.Document, config: ShowConfig) -> None:
    """Replace routed folder rule when flat intake omits the folder hierarchy."""
    if not is_flat_intake(config):
        return
    for para in doc.paragraphs:
        if "Match the folder structure" in para.text:
            _set_paragraph_text_preserve_style(
                para,
                "Deliver all files in a single folder. Filenames are preserved as delivered.",
            )
            return


def _insert_intake_mode_note(doc: docx.Document, config: ShowConfig) -> None:
    if is_flat_intake(config):
        return

    note = _INTAKE_NOTE_ROUTED
    placeholder = "[Intake Mode Note]"
    for para in doc.paragraphs:
        if placeholder in para.text:
            _replace_in_paragraph(para, {placeholder: note})
            return

    anchor_idx = _paragraph_index(doc, lambda text: text.startswith("└──"))
    if anchor_idx is None:
        anchor_idx = _paragraph_index(doc, lambda text: "BEFORE FULL DELIVERY" in text)
        if anchor_idx is not None and anchor_idx > 0:
            anchor_idx -= 1
    if anchor_idx is None:
        return
    anchor = doc.paragraphs[anchor_idx]
    new_para = _insert_paragraph_after(anchor)
    _write_paragraph_from_template(new_para, note, anchor)


def _insert_vendor_notes_section(doc: docx.Document, config: ShowConfig) -> None:
    notes = (config.delivery.vendor_notes or "").strip()
    if not notes:
        return

    placeholder = "[Vendor Notes]"
    for para in doc.paragraphs:
        if placeholder in para.text:
            _replace_in_paragraph(para, {placeholder: notes})
            return

    key_rules_idx = _paragraph_index(doc, lambda text: "KEY RULES" in text)
    if key_rules_idx is None:
        return
    key_rules_para = doc.paragraphs[key_rules_idx]
    header = _insert_paragraph_before(key_rules_para)
    _write_paragraph_from_template(header, "  VENDOR NOTES", key_rules_para)
    body = _insert_paragraph_before(key_rules_para)
    style_source = doc.paragraphs[4] if len(doc.paragraphs) > 4 else key_rules_para
    _write_paragraph_from_template(body, notes, style_source)


def _paragraph_index(doc: docx.Document, predicate) -> int | None:
    for index, para in enumerate(doc.paragraphs):
        if predicate(para.text):
            return index
    return None


def _delete_paragraph(para: Paragraph) -> None:
    """Remove a paragraph element from the document body."""
    element = para._element
    parent = element.getparent()
    if parent is not None:
        parent.remove(element)


def _insert_paragraph_after(paragraph) -> Paragraph:
    new_p = OxmlElement("w:p")
    paragraph._p.addnext(new_p)
    return Paragraph(new_p, paragraph._parent)


def _insert_paragraph_before(paragraph) -> Paragraph:
    new_p = OxmlElement("w:p")
    paragraph._p.addprevious(new_p)
    return Paragraph(new_p, paragraph._parent)


def _write_paragraph_from_template(target, text: str, style_source) -> None:
    if style_source.runs:
        run = target.add_run(text)
        _copy_run_format(style_source.runs[0], run)
    else:
        target.add_run(text)


def _update_video_specs_table(table: Table, config: ShowConfig) -> None:
    """Fill codec, framerate, color space, and audio rows from the show config."""
    for row in table.rows:
        if len(row.cells) < 2:
            continue
        label = row.cells[0].text.strip()
        para = row.cells[1].paragraphs[0]
        if label == "Frame Rate":
            _set_paragraph_text_preserve_style(para, _frame_rate_text(config))
        elif label == "Codec":
            codecs = _format_codec_list(config)
            _set_paragraph_text_preserve_style(para, codecs or "As agreed with operator")
        elif label == "Color Space":
            _set_paragraph_text_preserve_style(para, _color_space_text(config))
        elif label == "Audio":
            _set_paragraph_text_preserve_style(para, _audio_text(config))


def _rebuild_screens_table(table: Table, config: ShowConfig) -> None:
    """Replace example screen rows; always retain the SCRall row from the template."""
    if len(table.rows) < 2:
        return

    scrall_template_row: _Row | None = None
    for row in table.rows[1:]:
        if row.cells[0].text.strip() == "SCRall":
            scrall_template_row = row
            break

    template_row = table.rows[1]
    while len(table.rows) > 1:
        table._tbl.remove(table.rows[-1]._tr)

    video_differs = _video_specs_differ(config)
    for screen in config.screens:
        row = _append_cloned_row(table, template_row)
        _fill_configured_screen_row(row, screen, template_row, config, video_differs)

    scrall_row = (
        _append_cloned_row(table, scrall_template_row)
        if scrall_template_row is not None
        else _append_cloned_row(table, template_row)
    )
    _fill_scrall_row(scrall_row, scrall_template_row or template_row)


def _fill_configured_screen_row(
    row: _Row,
    screen,
    template_row: _Row,
    config: ShowConfig,
    video_differs: bool,
) -> None:
    _write_cell_from_template(row.cells[0], screen.id, template_row.cells[0])
    for placeholder in ("[e.g. House Left]", "[e.g. Center]", "[e.g. House Right]"):
        if placeholder in row.cells[1].text:
            _replace_in_cell(row.cells[1], {placeholder: screen.name or ""})
            break
    else:
        _write_cell_from_template(row.cells[1], screen.name or "", template_row.cells[1])
    _replace_in_cell(row.cells[2], {"[#### x ####]": screen.resolution or "N/A"})
    note = _notes_for_screen(screen, config, video_differs)
    _write_cell_from_template(row.cells[3], note, template_row.cells[3])


def _fill_scrall_row(row: _Row, template_row: _Row) -> None:
    _write_cell_from_template(row.cells[0], "SCRall", template_row.cells[0])
    for placeholder in ("[e.g. All Screens]", "[e.g. House Left]"):
        if placeholder in row.cells[1].text:
            _replace_in_cell(row.cells[1], {placeholder: "All Screens"})
            break
    else:
        _write_cell_from_template(row.cells[1], "All Screens", template_row.cells[1])
    _replace_in_cell(row.cells[2], {"[#### x ####]": "N/A"})
    _write_cell_from_template(row.cells[3], "", template_row.cells[3])


def _fill_optional_screen_notes_paragraph(doc: docx.Document, config: ShowConfig) -> None:
    """Fill the single optional-notes block below the screen configuration table."""
    configured = (config.delivery.optional_screen_notes or "").strip()
    text = configured or DEFAULT_SCREEN_NOTES
    for para in doc.paragraphs:
        if "[Optional Notes]" in para.text:
            _replace_in_paragraph(para, {"[Optional Notes]": text})
            return


def _is_tree_line(para: Paragraph) -> bool:
    return para.text.startswith("├──") or para.text.startswith("└──")


def _rebuild_folder_structure(doc: docx.Document, config: ShowConfig) -> None:
    """Rebuild the folder tree for routed intake; compact flat layout in folder section.

    The template ships a short example tree. Extra lines are cloned from a template
    tree paragraph (so shading, spacing, and the monospace font carry over) and
    inserted right after the tree. Nothing outside the tree is ever overwritten.
    """
    if is_flat_intake(config):
        _apply_flat_folder_structure(doc)
        return

    lines = _folder_structure_lines(config)
    tree_paras = [para for para in doc.paragraphs if _is_tree_line(para)]
    if not tree_paras:
        _LOGGER.warning("Spec template has no folder tree to fill; skipping the folder section.")
        return

    template_element = deepcopy(tree_paras[0]._p)
    last: Paragraph | None = None
    for offset, line in enumerate(lines):
        if offset < len(tree_paras):
            para = tree_paras[offset]
        else:
            new_p = deepcopy(template_element)  # last is set: tree_paras is not empty
            last._p.addnext(new_p)
            para = Paragraph(new_p, last._parent)
        _set_paragraph_text_preserve_style(para, line)
        last = para

    for extra in tree_paras[len(lines) :]:
        _delete_paragraph(extra)


def _apply_flat_folder_structure(doc: docx.Document) -> None:
    """Keep the folder section header; place flat delivery text in the grey content area."""
    tree_indices = [
        index
        for index, para in enumerate(doc.paragraphs)
        if para.text.startswith("├──") or para.text.startswith("└──")
    ]
    if not tree_indices:
        return

    root_idx = tree_indices[0] - 1
    if root_idx >= 0:
        _set_paragraph_text_preserve_style(doc.paragraphs[root_idx], _INTAKE_NOTE_FLAT)

    for index in reversed(tree_indices):
        _delete_paragraph(doc.paragraphs[index])


def _folder_structure_lines(config: ShowConfig) -> list[str]:
    example = build_example_filename(config)
    reference_screen = config.screens[0].id if config.screens else "SCR01"
    entries: list[tuple[str, str, str]] = []

    for index, screen in enumerate(config.screens, start=1):
        folder = f"{index:02d}_{screen.id}"
        file_example = example.replace(reference_screen, screen.id)
        entries.append((folder, screen.id, file_example))

    scrall_index = len(config.screens) + 1
    scrall_example = example.replace(reference_screen, "SCRall")
    entries.append((f"{scrall_index:02d}_SCRall", "SCRall", scrall_example))

    aud_index = len(config.screens) + 2
    aud_example = _example_aud_filename(example, reference_screen)
    entries.append((f"{aud_index:02d}_AUD", "AUD", aud_example))

    lines: list[str] = []
    for idx, (folder, _prefix, file_example) in enumerate(entries):
        branch = "└──" if idx == len(entries) - 1 else "├──"
        lines.append(f"{branch} {folder}/ {file_example}")
    return lines


def _example_aud_filename(example: str, reference_screen: str) -> str:
    if reference_screen and example.startswith(f"{reference_screen}_"):
        return f"AUD_{example[len(reference_screen) + 1:]}"
    slug = "AudioExample"
    if "_v" in example:
        suffix = example.split("_v", 1)[1]
        return f"AUD_{slug}_v{suffix}"
    return "AUD_AudioExample_v01_20260425.mov"


def _rebuild_filename_convention_table(table: Table, config: ShowConfig) -> None:
    """Rebuild filename token rows using raw token names and saved token order."""
    if len(table.rows) < 2:
        return
    template_row = table.rows[1]
    convention = config.filename_convention
    tokens = convention.tokens if convention.enabled else list(_LEGACY_FILENAME_TOKENS)

    while len(table.rows) > 1:
        table._tbl.remove(table.rows[-1]._tr)

    for token in tokens:
        row = _append_cloned_row(table, template_row)
        fmt = _TOKEN_FORMAT.get(token, "")
        if token == "content" and convention.allow_loop_suffix:
            fmt += ". Append -LOOP to the slug for seamless loop content"
        _write_cell_from_template(row.cells[0], token, template_row.cells[0])
        _write_cell_from_template(row.cells[1], fmt, template_row.cells[1])
        example = example_value_for_token(token, config)
        _write_cell_from_template(row.cells[2], example, template_row.cells[2])


def _format_codec_list(config: ShowConfig) -> str:
    preferred = [_codec_display_name(codec) for codec in config.preferred_codecs]
    return ", ".join(preferred)


def _screen_effective_pairs(config: ShowConfig):
    return [
        (screen, effective_specs_for_screen(screen, config))
        for screen in config.screens
    ]


def _video_specs_differ(config: ShowConfig) -> bool:
    signatures = [
        (eff.framerate, eff.color_space, eff.color_range)
        for _screen, eff in _screen_effective_pairs(config)
    ]
    return len(set(signatures)) > 1


def _frame_rate_text(config: ShowConfig) -> str:
    pairs = _screen_effective_pairs(config)
    if not pairs:
        return _single_frame_rate(config.expected_specs.framerate)
    rates = [eff.framerate for _screen, eff in pairs]
    if len(set(rates)) == 1:
        return _single_frame_rate(rates[0])
    parts = []
    for screen, eff in pairs:
        shown = _format_framerate(eff.framerate) if eff.framerate is not None else "as agreed"
        parts.append(f"{screen.id}: {shown}")
    return "; ".join(parts)


def _single_frame_rate(framerate: float | None) -> str:
    body = _format_framerate(framerate) if framerate is not None else "As agreed with operator"
    return f"{body} - {_FRAME_RATE_SUFFIX}"


def _color_space_text(config: ShowConfig) -> str:
    pairs = _screen_effective_pairs(config)
    if not pairs:
        specs = config.expected_specs
        return _uniform_color_text(specs.color_space, specs.color_range)
    signatures = [(eff.color_space, eff.color_range) for _screen, eff in pairs]
    if len(set(signatures)) == 1:
        space, color_range = signatures[0]
        return _uniform_color_text(space, color_range)
    return "; ".join(
        f"{screen.id}: {_color_list_phrase(eff)}" for screen, eff in pairs
    )


def _uniform_color_text(color_space: str | None, color_range: str | None) -> str:
    label = _color_space_label(color_space) if color_space else "As agreed with operator"
    if color_range == "tv":
        return f"{label} - {_COLOR_RANGE_TEXT['tv']}"
    if color_range == "pc":
        return f"{label} - {_COLOR_RANGE_TEXT['pc']}"
    if color_range:
        return f"{label} - {color_range}"
    return label


def _color_list_phrase(eff) -> str:
    range_label = _short_color_range(eff.color_range)
    if not eff.color_space and not range_label:
        return "as agreed"
    if not eff.color_space:
        return range_label or "as agreed"
    label = _color_space_label(eff.color_space)
    if range_label:
        return f"{label}, {range_label}"
    return label


def _audio_text(config: ShowConfig) -> str:
    pieces = _show_audio_pieces(config.expected_specs)
    head = "As agreed with operator" if pieces is None else ", ".join(pieces)
    exceptions = []
    for screen in config.screens:
        parts = _audio_override_parts(screen, config)
        if parts:
            exceptions.append(f"{screen.id}: {', '.join(parts)}")
    if exceptions:
        return f"{head}. {'; '.join(exceptions)}. {_AUDIO_TAIL}"
    return f"{head}. {_AUDIO_TAIL}"


def _show_audio_pieces(specs) -> list[str] | None:
    rate = specs.audio_sample_rate
    channels = specs.audio_channels
    depth = _configured_bit_depth(specs)
    if rate is None and channels is None and depth is None:
        return None
    pieces: list[str] = []
    if rate is not None:
        pieces.append(_format_sample_rate(rate))
    else:
        pieces.append("sample rate as agreed")
    if depth is not None:
        pieces.append(f"{depth}-bit")
    if channels is not None:
        pieces.append(_audio_channels_label(channels))
    else:
        pieces.append("channel count as agreed")
    return pieces


def _audio_override_parts(screen, config: ShowConfig) -> list[str]:
    override = getattr(screen, "expected_specs", None)
    if override is None:
        return []
    show = config.expected_specs
    parts: list[str] = []
    rate = override.audio_sample_rate
    channels = override.audio_channels
    if rate is not None and rate != show.audio_sample_rate:
        parts.append(_format_sample_rate(rate))
    if channels is not None and channels != show.audio_channels:
        parts.append(_audio_channels_label(channels))
    return parts


def _notes_for_screen(screen, config: ShowConfig, video_differs: bool) -> str:
    parts: list[str] = []
    if video_differs:
        eff = effective_specs_for_screen(screen, config)
        if eff.framerate is not None:
            parts.append(_format_framerate(eff.framerate))
        if eff.color_space:
            parts.append(_color_space_label(eff.color_space))
        range_label = _short_color_range(eff.color_range)
        if range_label:
            parts.append(range_label)
        if not parts:
            parts.append("As agreed with operator")
    parts.extend(_audio_override_parts(screen, config))
    return ", ".join(parts)


def _format_framerate(value: float) -> str:
    return f"{value:g} fps"


def _format_sample_rate(sample_rate: int) -> str:
    if sample_rate % 1000 == 0:
        text = str(sample_rate // 1000)
    else:
        text = f"{sample_rate / 1000:.3f}".rstrip("0").rstrip(".")
    return f"{text} kHz"


def _configured_bit_depth(specs) -> int | None:
    value = getattr(specs, "audio_bit_depth", None)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        _LOGGER.warning(
            "Ignoring audio bit depth %r because it is not a positive whole number",
            value,
        )
        return None
    return value


def _short_color_range(value: str | None) -> str | None:
    if not value:
        return None
    if value == "tv":
        return "legal range"
    if value == "pc":
        return "full range"
    return str(value)


def _codec_display_name(codec_id: str) -> str:
    return _CODEC_DISPLAY_NAMES.get(codec_id, codec_id.replace("_", " ").title())


def _normalize_color_key(value: str) -> str:
    return value.strip().lower().replace(" ", "").replace("_", "-")


def _color_space_label(value: str | None) -> str:
    if value is None:
        return "As agreed with operator"
    raw = str(value).strip()
    if not raw:
        return "As agreed with operator"
    return _COLOR_SPACE_NAMES.get(_normalize_color_key(raw), raw)


def _audio_channels_label(channels: int) -> str:
    if channels == 1:
        return "mono (1.0)"
    if channels == 2:
        return "stereo (2.0)"
    return f"{channels} channels"


def _show_date_yyyymmdd(config: ShowConfig) -> str:
    return config.show_date.replace("-", "")


def _is_filename_pattern_line(text: str) -> bool:
    if not text.endswith(".ext"):
        return False
    if re.fullmatch(r"(\{[a-z_]+\}_?)+\.ext", text):
        return True
    return bool(re.fullmatch(r"[a-z_]+\.ext", text))


def _set_full_example_line(para, example: str) -> None:
    if len(para.runs) >= 2:
        para.runs[-1].text = example
        return
    _replace_in_paragraph(para, {para.text: f"Full example: {example}"})


def _set_paragraph_text_preserve_style(para, text: str) -> None:
    if not para.runs:
        para.add_run(text)
        return
    para.runs[0].text = text
    for run in para.runs[1:]:
        run.text = ""


def _write_cell_from_template(cell, text: str, template_cell) -> None:
    """Write cell text using the first run style from a template cell."""
    template_para = template_cell.paragraphs[0]
    para = cell.paragraphs[0] if cell.paragraphs else cell.add_paragraph()
    template_run = template_para.runs[0] if template_para.runs else None
    if para.runs:
        target_run = para.runs[0]
    else:
        target_run = para.add_run("")
    if template_run is not None:
        _copy_run_format(template_run, target_run)
    target_run.text = text
    for run in para.runs[1:]:
        run.text = ""


def _clear_run_color(run) -> None:
    """Remove explicit font color so Word uses the style default."""
    r_pr = run._element.get_or_add_rPr()
    for color_elem in r_pr.findall(qn("w:color")):
        r_pr.remove(color_elem)


def _copy_run_format(source, target) -> None:
    """Copy visible run formatting from source to target."""
    target.bold = source.bold
    target.italic = source.italic
    target.underline = source.underline
    if source.font.name:
        target.font.name = source.font.name
    if source.font.size:
        target.font.size = source.font.size
    if source.font.color and source.font.color.rgb:
        target.font.color.rgb = source.font.color.rgb


def _replace_in_cell(cell, replacements: dict[str, str]) -> None:
    for para in cell.paragraphs:
        _replace_in_paragraph(para, replacements)


def _append_cloned_row(table: Table, template_row: _Row) -> _Row:
    new_tr = deepcopy(template_row._tr)
    table._tbl.append(new_tr)
    return table.rows[-1]


def _iter_document_paragraphs(doc: docx.Document):
    """Yield every paragraph in the document body, tables, headers, and footers."""
    for para in doc.paragraphs:
        yield para
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                for para in cell.paragraphs:
                    yield para
    for section in doc.sections:
        for para in section.header.paragraphs:
            yield para
        for para in section.footer.paragraphs:
            yield para


def _replace_in_paragraph(para, replacements: dict[str, str], count: int = 0) -> None:
    """Replace substrings in a paragraph while preserving run formatting where possible."""
    for old, new in replacements.items():
        if old not in para.text:
            continue
        _replace_once_multirun(para, old, new)
        if count == 1:
            break


def _replace_once_multirun(para, old: str, new: str) -> bool:
    """Replace the first occurrence, including one split across runs.

    A later run that happens to hold the whole token must not win over an
    earlier token that Word split. That swap was writing the show date into
    Delivery Target and leaving Show Date as a placeholder.
    """
    runs = para.runs
    full = para.text
    start = full.find(old)
    if start == -1:
        return False
    end = start + len(old)
    if not runs:
        para.add_run(full[:start] + new + full[end:])
        return True

    offsets: list[tuple[int, int]] = []
    for run_index, run in enumerate(runs):
        for char_index in range(len(run.text)):
            offsets.append((run_index, char_index))

    if end > len(offsets):
        return False

    start_run, start_char = offsets[start]
    end_run, end_char = offsets[end - 1]

    prefix = runs[start_run].text[:start_char]
    suffix = runs[end_run].text[end_char + 1 :]

    runs[start_run].text = prefix + new
    for run_index in range(start_run + 1, end_run):
        runs[run_index].text = ""
    if end_run != start_run:
        runs[end_run].text = suffix
    elif suffix:
        runs[start_run].text += suffix

    return True
