"""One source for codec identity, alpha, bit depth, and variable frame rate.

The intake screen displays these fields. It does not decide them.
Config identifiers match show_config expected_codecs / preferred_codecs.
"""

from __future__ import annotations

import logging
import re

logger = logging.getLogger("smit.media")

# Relative gap above which two frame rates are not the same nominal rate.
# 30 vs 29.97 is about 0.1 percent and stays constant. 60 vs 23.976 does not.
VFR_RELATIVE_TOLERANCE = 0.01
# Frame-count timing is noisy on very short clips.
VFR_MIN_FRAMES = 8
VFR_MIN_DURATION_SEC = 0.5

# codec_tag_string (lower-cased) -> config identifier.
# codec_tag_to_identifier normalises the tag before lookup.
CODEC_TAG_MAP: dict[str, str] = {
    # ProRes family
    "apco": "prores_422_proxy",
    "apcs": "prores_422_lt",
    "apcn": "prores_422",
    "apch": "prores_422_hq",
    "ap4h": "prores_4444",
    "ap4x": "prores_4444_xq",
    # NotchLC
    "nclc": "notchlc",
    # H.264 / AVC
    "avc1": "h264",
    "avc3": "h264",
    "h264": "h264",
    "x264": "h264",
    # H.265 / HEVC
    "hvc1": "h265",
    "hev1": "h265",
    "hevc": "h265",
    # DNxHD / DNxHR
    "avdh": "dnxhd",
    "avd1": "dnxhd",
    # MPEG-4
    "mp4v": "mpeg4",
    # Windows Media Video 9
    "wmv3": "wmv3",
    # HAP family (fourcc)
    "hap1": "hap",
    "hap5": "hap_alpha",
    "hapy": "hap_q",
    "hapm": "hap_q_alpha",
    "hap7": "hap7",
    # DXV family. One config id; the profile is display-only.
    "dxdi": "dxv",
    "dxv1": "dxv",
    "dxv3": "dxv",
}

# On-screen names. Keys are the config identifiers.
CODEC_LABELS: dict[str, str] = {
    "prores_422_proxy": "ProRes Proxy",
    "prores_422_lt": "ProRes LT",
    "prores_422": "ProRes 422",
    "prores_422_hq": "ProRes 422 HQ",
    "prores_4444": "ProRes 4444",
    "prores_4444_xq": "ProRes 4444 XQ",
    "notchlc": "NotchLC",
    "h264": "H.264",
    "h265": "H.265",
    "dnxhd": "DNxHD",
    "mpeg4": "MPEG-4",
    "wmv3": "WMV",
    "hap": "HAP",
    "hap_alpha": "HAP Alpha",
    "hap_q": "HAP Q",
    "hap_q_alpha": "HAP Q Alpha",
    "hap7": "HAP 7",
    "dxv": "DXV",
    "png": "PNG",
    "jpeg": "JPEG",
    "tiff": "TIFF",
    "tga": "TGA",
    "exr": "OpenEXR",
    "bmp": "BMP",
    "gif": "GIF",
    "webp": "WebP",
}

# codec_name alone is enough. ProRes and HAP need a profile or a tag.
_NAME_ONLY: dict[str, str] = {
    "h264": "h264",
    "avc": "h264",
    "hevc": "h265",
    "h265": "h265",
    "dxv": "dxv",
    "notchlc": "notchlc",
    "notch_lc": "notchlc",
    "png": "png",
    "apng": "png",
    "jpeg": "jpeg",
    "mjpeg": "jpeg",
    "tiff": "tiff",
    "tga": "tga",
    "exr": "exr",
    "bmp": "bmp",
    "gif": "gif",
    "webp": "webp",
}

_PRORES_PROFILES: dict[str, str] = {
    "proxy": "prores_422_proxy",
    "0": "prores_422_proxy",
    "apple prores 422 proxy": "prores_422_proxy",
    "lt": "prores_422_lt",
    "1": "prores_422_lt",
    "apple prores 422 lt": "prores_422_lt",
    "standard": "prores_422",
    "2": "prores_422",
    "422": "prores_422",
    "apple prores 422": "prores_422",
    "hq": "prores_422_hq",
    "3": "prores_422_hq",
    "apple prores 422 hq": "prores_422_hq",
    "4444": "prores_4444",
    "4": "prores_4444",
    "apple prores 4444": "prores_4444",
    "xq": "prores_4444_xq",
    "5": "prores_4444_xq",
    "4444 xq": "prores_4444_xq",
    "apple prores 4444 xq": "prores_4444_xq",
}

# Profile strings and fourccs, lower-cased, with spaces collapsed.
_HAP_VARIANTS: dict[str, str] = {
    "hap1": "hap",
    "hap": "hap",
    "hap5": "hap_alpha",
    "hap alpha": "hap_alpha",
    "hapy": "hap_q",
    "hap q": "hap_q",
    "hapm": "hap_q_alpha",
    "hap q alpha": "hap_q_alpha",
    "hap7": "hap7",
    "hap 7": "hap7",
    "hap r": "hap7",
    "bc7": "hap7",
}

# These HAP variants carry alpha even when pix_fmt does not say so.
HAP_ALPHA_IDS = frozenset({"hap_alpha", "hap_q_alpha"})

# Profiles that are a flavor of one config id, shown after the base name.
_PROFILE_ON_LABEL = frozenset({"h264", "h265", "dxv"})

_ALPHA_PREFIXES = ("yuva", "rgba", "argb", "bgra", "abgr", "gbrap", "ayuv")

_PIX_FMT_DEPTH = re.compile(r"p(\d{1,2})(?:le|be)?$")
_PACKED_DEPTH = (
    ("rgba64", 16),
    ("bgra64", 16),
    ("argb64", 16),
    ("abgr64", 16),
    ("rgb48", 16),
    ("bgr48", 16),
    ("ya16", 16),
    ("ya8", 8),
)


def codec_tag_to_identifier(tag: str) -> str | None:
    """Return the config identifier for a codec_tag_string, or None if unknown."""
    cleaned = tag.strip().lower()
    if not cleaned or cleaned.startswith("["):
        return None
    return CODEC_TAG_MAP.get(cleaned)


def get_known_codecs() -> list[str]:
    """Sorted config identifiers the editor can add. Stills are not in this list.

    Stills are recognized for display, and codec checks are skipped for them.
    """
    stills = {"png", "jpeg", "tiff", "tga", "exr", "bmp", "gif", "webp"}
    names = set(CODEC_TAG_MAP.values()) | (set(CODEC_LABELS) - stills)
    return sorted(names)


def _norm_token(value: str | None) -> str:
    if not value:
        return ""
    text = str(value).strip().lower()
    if text in {"unknown", "n/a", "-99", "-1"}:
        return ""
    return re.sub(r"\s+", " ", text)


def _clean_tag(tag: str | None) -> str:
    if not tag:
        return ""
    text = tag.strip()
    if not text or text.startswith("["):
        return ""
    return text


def identify_codec(
    codec_name: str | None,
    profile: str | None = None,
    codec_tag: str | None = None,
) -> str | None:
    """Return the config identifier, or None when the file is not a known codec.

    codec_name + profile win. codec_tag is the fallback. A container tag that
    is not in the map does not override a known codec_name.
    """
    name = _norm_token(codec_name)
    prof = _norm_token(profile)
    tag = _clean_tag(codec_tag)
    tag_id = codec_tag_to_identifier(tag) if tag else None

    from_signal: str | None = None
    if name == "prores" and prof:
        from_signal = _PRORES_PROFILES.get(prof)
    elif name == "hap" and prof:
        from_signal = _HAP_VARIANTS.get(prof)
    elif name in _NAME_ONLY:
        from_signal = _NAME_ONLY[name]

    if from_signal:
        if tag_id and tag_id != from_signal:
            logger.info(
                "Codec profile and tag disagree codec_name=%s profile=%s tag=%s "
                "profile_id=%s tag_id=%s; using the profile",
                codec_name,
                profile,
                tag,
                from_signal,
                tag_id,
            )
        return from_signal

    if tag_id:
        return tag_id

    # HAP fourcc that was not a profile string (name missing, tag present but
    # already handled). A bare codec_name of hap with no variant is the family.
    if tag:
        hap_id = _HAP_VARIANTS.get(tag.lower())
        if hap_id:
            return hap_id
    if name == "hap":
        return "hap"
    return None


def codec_display_label(
    identifier: str | None,
    *,
    profile: str | None = None,
    codec_name: str | None = None,
) -> str | None:
    """Operator-facing name. None when there is nothing to show."""
    if identifier and identifier in CODEC_LABELS:
        base = CODEC_LABELS[identifier]
    elif identifier:
        base = identifier
    elif codec_name:
        base = codec_name
    else:
        return None

    prof = (profile or "").strip()
    if (
        identifier in _PROFILE_ON_LABEL
        and prof
        and _norm_token(prof)
        and not prof.isdigit()
        and prof.lower() not in base.lower()
    ):
        return f"{base} {prof}"
    return base


def _pix_base(pix_fmt: str) -> str:
    return pix_fmt.lower().split("(", 1)[0].strip()


def pix_fmt_has_alpha(pix_fmt: str | None) -> bool:
    """True when the pixel format name includes an alpha channel."""
    if not pix_fmt:
        return False
    base = _pix_base(pix_fmt)
    if base.startswith("ya") and not base.startswith("yuv"):
        return True
    return base.startswith(_ALPHA_PREFIXES)


def bit_depth_from_pix_fmt(pix_fmt: str | None) -> int | None:
    """Component depth implied by a pixel-format name, or None if blank."""
    if not pix_fmt:
        return None
    base = _pix_base(pix_fmt)
    # Drop a trailing endian marker for the packed names, keep it for p10le via regex.
    stripped = re.sub(r"(le|be)$", "", base)
    match = _PIX_FMT_DEPTH.search(base)
    if match:
        return int(match.group(1))
    for prefix, depth in _PACKED_DEPTH:
        if stripped.startswith(prefix):
            return depth
    if stripped:
        return 8
    return None


def resolve_bit_depth(bits_per_raw_sample: object, pix_fmt: str | None) -> int | None:
    """Prefer ffprobe's bits_per_raw_sample. Fall back to the pixel format."""
    try:
        raw = int(bits_per_raw_sample)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        raw = 0
    if raw > 0:
        return raw
    return bit_depth_from_pix_fmt(pix_fmt)


def resolve_alpha(pix_fmt: str | None, codec_id: str | None) -> bool | None:
    """True, false, or None when the file does not say.

    HAP Alpha and HAP Q Alpha are alpha even if pix_fmt omits it.
    ProRes 4444 is alpha only when the pixel format says so.
    """
    if codec_id in HAP_ALPHA_IDS:
        if pix_fmt and not pix_fmt_has_alpha(pix_fmt):
            logger.info(
                "HAP alpha codec %s reported pix_fmt %s without an alpha channel; "
                "treating it as alpha",
                codec_id,
                pix_fmt,
            )
        return True
    if not pix_fmt:
        return None
    return pix_fmt_has_alpha(pix_fmt)


def picture_info_line(
    *,
    pix_fmt: str | None,
    bit_depth: int | None,
    has_alpha: bool | None,
) -> str | None:
    """One plain sentence for the plan. None when ffprobe reported nothing."""
    if not pix_fmt and bit_depth is None and has_alpha is None:
        return None
    details: list[str] = []
    if bit_depth is not None:
        details.append(f"{bit_depth}-bit")
    if has_alpha is True:
        details.append("with an alpha channel")
    elif has_alpha is False:
        details.append("no alpha channel")
    if pix_fmt and details:
        return f"Pixel format {pix_fmt}, {', '.join(details)}."
    if pix_fmt:
        return f"Pixel format {pix_fmt}."
    if details:
        return f"{', '.join(details).capitalize()}."
    return None


def _format_fps(rate: float) -> str:
    rounded = round(rate, 3)
    text = f"{rounded:.3f}".rstrip("0").rstrip(".")
    return text


def rates_disagree(left: float | None, right: float | None) -> bool:
    """True when both rates are positive and differ by more than the tolerance."""
    if left is None or right is None or left <= 0 or right <= 0:
        return False
    return abs(left - right) / max(left, right) > VFR_RELATIVE_TOLERANCE


def variable_frame_rate_reason(
    container_rate: float | None,
    average_rate: float | None,
    nb_frames: int | None,
    duration_seconds: float | None,
) -> str | None:
    """Plain-English warning, or None when the file looks constant.

    container_rate is ffprobe r_frame_rate. average_rate is avg_frame_rate.
    """
    implied: float | None = None
    if (
        nb_frames is not None
        and nb_frames >= VFR_MIN_FRAMES
        and duration_seconds is not None
        and duration_seconds >= VFR_MIN_DURATION_SEC
    ):
        implied = nb_frames / duration_seconds

    container_vs_average = rates_disagree(container_rate, average_rate)
    if container_vs_average:
        sentence = (
            f"This file looks like variable frame rate. "
            f"The container timing says {_format_fps(container_rate or 0)} fps, "
            f"but the average is {_format_fps(average_rate or 0)} fps."
        )
        if implied is not None and (
            rates_disagree(container_rate, implied) or rates_disagree(average_rate, implied)
        ):
            sentence = (
                f"This file looks like variable frame rate. "
                f"The container timing says {_format_fps(container_rate or 0)} fps "
                f"and the average is {_format_fps(average_rate or 0)} fps, "
                f"while {nb_frames} frames over {duration_seconds:.3f} seconds "
                f"is about {_format_fps(implied)} fps."
            )
        return sentence + " Playback may stutter."

    if implied is not None and rates_disagree(container_rate, implied) and rates_disagree(
        average_rate if average_rate else container_rate, implied
    ):
        header = container_rate if container_rate else average_rate
        return (
            f"This file looks like variable frame rate. "
            f"The header says {_format_fps(header or 0)} fps, "
            f"but {nb_frames} frames over {duration_seconds:.3f} seconds "
            f"averages about {_format_fps(implied)} fps. Playback may stutter."
        )
    return None


def codec_rejection_message(
    *,
    identifier: str | None,
    label: str | None,
    codec_name: str | None,
    profile: str | None,
    codec_tag: str | None,
) -> str:
    """Plain sentence when the codec is unknown or not allowed. Logs the raw fields."""
    logger.info(
        "Codec not accepted identifier=%s codec_name=%s profile=%s tag=%s",
        identifier,
        codec_name,
        profile,
        codec_tag,
    )
    if identifier:
        shown = label or identifier
        if shown == identifier:
            return f"Codec '{identifier}' is not in the allowed list for this show."
        return (
            f"{shown} (config id '{identifier}') is not in the allowed list for this show."
        )
    name = codec_name or "unrecognized"
    bits = [f"codec {name}"]
    if profile:
        bits.append(f"profile {profile}")
    if codec_tag:
        bits.append(f"tag {codec_tag}")
    detail = ", ".join(bits)
    return (
        f"This file's codec could not be matched to a delivery codec this show knows ({detail})."
    )


def codec_flavor_message(identifier: str, label: str | None) -> str:
    shown = label or identifier
    if shown == identifier:
        return f"Codec '{identifier}' is allowed, but it is not a preferred codec for this show."
    return (
        f"{shown} (config id '{identifier}') is allowed, "
        "but it is not a preferred codec for this show."
    )
