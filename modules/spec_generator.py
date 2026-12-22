"""Generate a filled-in delivery specification Word document from show config."""

from __future__ import annotations

import logging
import re
from copy import deepcopy
from dataclasses import dataclass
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


class SpecGenerationError(Exception):
    """The delivery spec could not be created. The message is plain English."""

    def __init__(self, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass
class SpecSheetOptions:
    """Optional sections of the delivery spec. All included by default."""

    folder_structure: bool = True
    naming_convention: bool = True
    test_render: bool = True
    screen_notes_column: bool = True

    @classmethod
    def from_mapping(cls, data: object) -> "SpecSheetOptions":
        if not isinstance(data, dict):
            return cls()
        return cls(
            folder_structure=bool(data.get("folder_structure", True)),
            naming_convention=bool(data.get("naming_convention", True)),
            test_render=bool(data.get("test_render", True)),
            screen_notes_column=bool(data.get("screen_notes_column", True)),
        )


def generate_spec(
    show_root: Path,
    config: ShowConfig,
    *,
    version: str | None = None,
    initials: str = "",
    options: SpecSheetOptions | dict | None = None,
) -> Path:
    """Fill the spec template from *config* and save a versioned spec to the show root.

    version None picks the next unused version (v1, v2, ...) so earlier spec
    documents are never overwritten by accident.
    """
    _require_generatable_config(config)
    if not _TEMPLATE_PATH.is_file():
        _LOGGER.error("Spec template is missing: %s", _TEMPLATE_PATH)
        raise SpecGenerationError(
            "The delivery spec template is missing, so the document could not be created.",
            status_code=500,
        )
    try:
        if isinstance(options, dict) or options is None:
            options = SpecSheetOptions.from_mapping(options)
        return _write_spec(show_root, config, version=version, initials=initials, options=options)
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


def _write_spec(
    show_root: Path,
    config: ShowConfig,
    *,
    version: str | None,
    initials: str,
    options: SpecSheetOptions,
) -> Path:
    doc = docx.Document(str(_TEMPLATE_PATH))

    _apply_header_replacements(doc, config)
    _apply_literal_replacements(doc, config)
    screens_table = doc.tables[0]
    video_table = doc.tables[1]
    naming_table = doc.tables[2] if len(doc.tables) > 2 else None
    _rebuild_screens_table(screens_table, config)
    _fill_optional_screen_notes_paragraph(doc, config)
    _rebuild_folder_structure(doc, config)
    _update_video_specs_table(video_table, config)
    _apply_delivery_color_space(video_table, config)
    if naming_table is not None:
        _rebuild_filename_convention_table(naming_table, config)
    _apply_supplemental_sections(doc, config)
    _omit_na_video_rows(video_table, config)
    _apply_spec_sheet_options(doc, screens_table, naming_table, config, options)

    if version is None or not str(version).strip():
        version_number = next_spec_version(show_root, config.show_name)
    else:
        version_number = parse_spec_version(version)
    output_path = show_root / spec_doc_filename(config.show_name, version_number, initials)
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


def _apply_delivery_color_space(table: Table, config: ShowConfig) -> None:
    """Apply the optional spec sheet Color Space (delivery.color_space).

    Absent: leave the automatic Color Space row as it is.
    Empty text: remove the Color Space row.
    Non-empty text: print that text in the Color Space row, inserting the row
    right below Codec when the table has no Color Space row.
    """
    value = getattr(getattr(config, "delivery", None), "color_space", None)
    if value is None:
        return
    rows = list(table.rows)
    color_row = next(
        (row for row in rows if len(row.cells) >= 2 and row.cells[0].text.strip() == "Color Space"),
        None,
    )
    if value == "":
        if color_row is not None:
            table._tbl.remove(color_row._tr)
        return
    if color_row is not None:
        _set_paragraph_text_preserve_style(color_row.cells[1].paragraphs[0], value)
        return
    codec_row = next(
        (row for row in rows if len(row.cells) >= 2 and row.cells[0].text.strip() == "Codec"),
        None,
    )
    source = codec_row or (rows[-1] if rows else None)
    if source is None:
        return
    new_tr = deepcopy(source._tr)
    source._tr.addnext(new_tr)
    new_row = _Row(new_tr, table)
    _write_cell_from_template(new_row.cells[0], "Color Space", source.cells[0])
    _write_cell_from_template(new_row.cells[1], value, source.cells[1])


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
    auto = ", ".join(parts)
    custom = str(getattr(screen, "notes", "") or "").strip()
    if custom and auto:
        return f"{custom}. {auto}"
    return custom or auto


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


# ---------------------------------------------------------------------------
# Versioned spec document file names
# ---------------------------------------------------------------------------

SPEC_DOC_INFIX = "_DeliverySpec"
_MAX_SPEC_VERSION = 9999


def parse_spec_version(value: object) -> int:
    """Turn 'v2', 'V2', or '2' into 2. Raises SpecGenerationError for anything else."""
    text = str(value if value is not None else "").strip()
    if text[:1] in ("v", "V"):
        text = text[1:].strip()
    if not text.isdigit() or int(text) < 1 or int(text) > _MAX_SPEC_VERSION:
        raise SpecGenerationError(
            "The spec document version must be v1, v2, v3, and so on."
        )
    return int(text)


def _sanitize_initials(initials: object) -> str:
    text = str(initials or "").strip()
    cleaned = re.sub(r'[<>:"/\\\\|?*\x00-\x1f\s]', "", text)
    return cleaned.strip(".")


def spec_doc_filename(show_name: str, version: int, initials: str = "") -> str:
    """<ShowName>_DeliverySpec_v<N>.docx, or _v<N>_<Initials>.docx when initials are set."""
    base = f"{show_name}{SPEC_DOC_INFIX}_v{int(version)}"
    ini = _sanitize_initials(initials)
    if ini:
        base += f"_{ini}"
    return base + ".docx"


def spec_doc_version(filename: str, show_name: str) -> int | None:
    """Version of a spec doc file name for this show.

    Returns the version number for <Show>_DeliverySpec_vN[_Initials].docx,
    0 for the legacy unversioned <Show>_DeliverySpec.docx, and None otherwise.
    """
    name = filename
    if not name.lower().endswith(".docx") or name.startswith("~$"):
        return None
    stem = name[: -len(".docx")]
    prefix = f"{show_name}{SPEC_DOC_INFIX}"
    if stem.lower() == prefix.lower():
        return 0
    match = re.fullmatch(
        re.escape(prefix) + r"_v(\d+)(?:_[^_]+)?",
        stem,
        flags=re.IGNORECASE,
    )
    if not match:
        return None
    return int(match.group(1))


def list_spec_doc_versions(show_root: Path, show_name: str) -> list[tuple[int, Path]]:
    """Return (version, path) for every delivery spec of this show in the show folder."""
    found: list[tuple[int, Path]] = []
    try:
        entries = list(show_root.iterdir())
    except OSError:
        return found
    for entry in entries:
        if not entry.is_file():
            continue
        version = spec_doc_version(entry.name, show_name)
        if version is not None:
            found.append((version, entry))
    return found


def next_spec_version(show_root: Path, show_name: str) -> int:
    """Next unused spec version: v1 when none exist, otherwise highest + 1.

    A legacy unversioned <Show>_DeliverySpec.docx counts as v1.
    """
    versions = [max(v, 1) for v, _path in list_spec_doc_versions(show_root, show_name)]
    return (max(versions) + 1) if versions else 1


def newest_spec_doc(show_root: Path, show_name: str) -> Path | None:
    """Newest delivery spec: highest version, then most recently modified."""
    found = list_spec_doc_versions(show_root, show_name)
    if not found:
        return None

    def sort_key(item: tuple[int, Path]):
        version, path = item
        try:
            mtime = path.stat().st_mtime
        except OSError:
            mtime = 0.0
        return (version, mtime)

    return max(found, key=sort_key)[1]


# ---------------------------------------------------------------------------
# N/A rows and optional sections
# ---------------------------------------------------------------------------


def _is_na(value: object) -> bool:
    """True when a spec value is not set or is the text N/A."""
    if value is None:
        return True
    if isinstance(value, str):
        text = value.strip().lower().replace(" ", "")
        return text in ("", "n/a", "na", "none")
    return False


def _effective_all_na(config: ShowConfig, field: str) -> bool:
    pairs = _screen_effective_pairs(config)
    if not pairs:
        return _is_na(getattr(config.expected_specs, field, None))
    return all(_is_na(getattr(eff, field, None)) for _screen, eff in pairs)


def _omit_na_video_rows(table: Table, config: ShowConfig) -> None:
    """Remove Video Specifications rows whose configured value is N/A (not set)."""
    specs = config.expected_specs
    drop: set[str] = set()
    if _effective_all_na(config, "framerate"):
        drop.add("Frame Rate")
    legacy_color = getattr(getattr(config, "delivery", None), "color_space", None)
    if _effective_all_na(config, "color_space") and not (
        isinstance(legacy_color, str) and legacy_color.strip()
    ):
        drop.add("Color Space")
    if _is_na(specs.audio_sample_rate) and _is_na(specs.audio_channels) and _is_na(
        getattr(specs, "audio_bit_depth", None)
    ):
        overrides = any(_audio_override_parts(screen, config) for screen in config.screens)
        if not overrides:
            drop.add("Audio")
    if not drop:
        return
    for row in list(table.rows):
        if len(row.cells) >= 2 and row.cells[0].text.strip() in drop:
            table._tbl.remove(row._tr)


def _paragraphs_between(doc: docx.Document, start_pred, end_pred) -> list[Paragraph]:
    """Body paragraphs from the first match of start_pred up to (not including) end_pred."""
    paras = doc.paragraphs
    start = next((i for i, p in enumerate(paras) if start_pred(p.text.strip())), None)
    if start is None:
        return []
    end = next(
        (i for i in range(start + 1, len(paras)) if end_pred(paras[i].text.strip())),
        len(paras),
    )
    return paras[start:end]


def _remove_notes_column(table: Table) -> None:
    """Remove the Notes column (last column) from the screen configuration table."""
    tbl = table._tbl
    grid = tbl.tblGrid
    cols = grid.findall(qn("w:gridCol"))
    if len(cols) < 4:
        return
    notes_width = 0
    try:
        notes_width = int(cols[-1].get(qn("w:w")) or 0)
    except ValueError:
        notes_width = 0
    grid.remove(cols[-1])
    if notes_width:
        remaining = grid.findall(qn("w:gridCol"))
        try:
            last_width = int(remaining[-1].get(qn("w:w")) or 0)
            remaining[-1].set(qn("w:w"), str(last_width + notes_width))
        except ValueError:
            pass
    for tr in tbl.findall(qn("w:tr")):
        cells = tr.findall(qn("w:tc"))
        if len(cells) >= 4:
            tr.remove(cells[-1])


def _apply_spec_sheet_options(
    doc: docx.Document,
    screens_table: Table,
    naming_table: Table | None,
    config: ShowConfig,
    options: SpecSheetOptions,
) -> None:
    """Omit optional sections that the user unchecked on the Spec Doc tab."""
    if not options.screen_notes_column:
        _remove_notes_column(screens_table)

    if not options.naming_convention:
        block = _paragraphs_between(
            doc,
            lambda text: text.upper().startswith("FILENAME CONVENTION"),
            lambda text: text.upper().startswith("FOLDER STRUCTURE")
            or text.upper().startswith("BEFORE FULL DELIVERY")
            or text.upper().startswith("KEY RULES"),
        )
        for para in block:
            _delete_paragraph(para)
        if naming_table is not None:
            naming_table._tbl.getparent().remove(naming_table._tbl)

    if not options.folder_structure:
        block = _paragraphs_between(
            doc,
            lambda text: text.upper().startswith("FOLDER STRUCTURE"),
            lambda text: text.upper().startswith("BEFORE FULL DELIVERY")
            or text.upper().startswith("KEY RULES"),
        )
        for para in block:
            _delete_paragraph(para)
        # The intake mode note sits right after the folder tree.
        for note in (_INTAKE_NOTE_ROUTED, _INTAKE_NOTE_FLAT):
            for para in doc.paragraphs:
                if para.text.strip() == note:
                    _delete_paragraph(para)
        if is_flat_intake(config):
            pass

    if not options.test_render:
        block = _paragraphs_between(
            doc,
            lambda text: text.upper().startswith("BEFORE FULL DELIVERY"),
            lambda text: text.upper().startswith("KEY RULES"),
        )
        for para in block:
            _delete_paragraph(para)
