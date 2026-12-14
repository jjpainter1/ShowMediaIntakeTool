"""ffprobe integration for video/audio tech spec extraction."""

from __future__ import annotations

import json
import logging
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from modules.config import ShowConfig

from modules.media_formats import derive_media_kind
from modules.media_validation import (
    CODEC_TAG_MAP,
    codec_display_label,
    codec_tag_to_identifier,
    get_known_codecs,
    identify_codec,
    presentation_bit_depth,
    resolve_alpha,
    variable_frame_rate_reason,
)

logger = logging.getLogger("smit.ffprobe")

__all__ = [
    "CODEC_TAG_MAP",
    "MediaSpecs",
    "check_ffprobe_available",
    "codec_tag_to_identifier",
    "get_known_codecs",
    "probe_file",
    "specs_from_ffprobe_data",
]


# ---------------------------------------------------------------------------
# Data class
# ---------------------------------------------------------------------------

@dataclass
class MediaSpecs:
    """Technical spec fields extracted from a single media file via ffprobe."""
    # Video
    width:            int   | None
    height:           int   | None
    framerate:        float | None
    codec_name:       str   | None
    codec_tag:        str   | None   # 4-char tag, e.g. "apch"
    color_space:      str   | None
    color_range:      str   | None
    # Audio
    audio_sample_rate: int  | None
    audio_channels:    int  | None
    # Container
    duration_seconds: float | None
    # Probe status
    probe_succeeded:  bool
    probe_error:      str   | None
    media_kind: str = "video"  # video | image | image_sequence | unknown
    # Filled by media_validation. Defaults keep older constructors working.
    profile: str | None = None
    pix_fmt: str | None = None
    bit_depth: int | None = None
    # Set when bit_depth is only how the decoder unpacked the frame, not the master.
    bit_depth_label: str | None = None
    has_alpha: bool | None = None
    codec_id: str | None = None
    codec_label: str | None = None
    avg_framerate: float | None = None
    variable_frame_rate: bool = False
    vfr_reason: str | None = None
    nb_frames: int | None = None


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def check_ffprobe_available() -> bool:
    """Return True if ffprobe is on PATH and responds to -version."""
    try:
        result = subprocess.run(
            ["ffprobe", "-version"],
            capture_output=True,
            timeout=10,
        )
        return result.returncode == 0
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False


def probe_file(
    path: Path,
    config: ShowConfig | None = None,
    *,
    sequence: bool = False,
) -> MediaSpecs:
    """Run ffprobe on path and return a MediaSpecs with all available fields.

    probe_succeeded is True when ffprobe exited cleanly and returned valid JSON,
    regardless of which stream types are present.  Individual fields are None
    when the corresponding stream does not exist (e.g. audio fields on a
    video-only file, or video fields on an audio-only file).
    """
    empty = _empty_specs

    if not path.exists():
        return empty(f"File not found: {path}")

    try:
        result = subprocess.run(
            [
                "ffprobe",
                "-v", "error",
                "-print_format", "json",
                "-show_streams",
                "-show_format",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
    except FileNotFoundError:
        return empty("ffprobe not found on PATH")
    except subprocess.TimeoutExpired:
        return empty(f"ffprobe timed out on: {path.name}")

    if result.returncode != 0:
        stderr = result.stderr.strip()
        return empty(f"ffprobe returned error: {stderr[:200]}" if stderr else "ffprobe returned non-zero exit code")

    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        return empty(f"Could not parse ffprobe output: {exc}")

    return specs_from_ffprobe_data(data, path=path, config=config, sequence=sequence)


def specs_from_ffprobe_data(
    data: dict,
    *,
    path: Path | None = None,
    config: ShowConfig | None = None,
    sequence: bool = False,
) -> MediaSpecs:
    """Build MediaSpecs from ffprobe's JSON. Used by probe_file and by tests."""
    streams = data.get("streams", [])
    fmt = data.get("format", {})

    video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    width = height = framerate = avg_framerate = None
    codec_name = codec_tag = color_space = color_range = None
    profile = pix_fmt = None
    bit_depth = None
    nb_frames = None

    if video_stream:
        width = _int_or_none(video_stream.get("width"))
        height = _int_or_none(video_stream.get("height"))
        framerate = _parse_framerate(video_stream.get("r_frame_rate"))
        avg_framerate = _parse_framerate(video_stream.get("avg_frame_rate"))
        codec_name = video_stream.get("codec_name") or None
        profile = _clean_profile(video_stream.get("profile"))
        raw_tag = video_stream.get("codec_tag_string", "")
        # ffprobe emits "[0][0][0][0]" when the codec has no registered 4CC
        codec_tag = raw_tag if (raw_tag and not str(raw_tag).startswith("[")) else None
        color_space = video_stream.get("color_space") or None
        color_range = video_stream.get("color_range") or None
        pix_fmt = video_stream.get("pix_fmt") or None
        nb_frames = _positive_int(video_stream.get("nb_frames"))

    audio_sample_rate = audio_channels = None
    if audio_stream:
        audio_sample_rate = _int_or_none(audio_stream.get("sample_rate"))
        audio_channels = _int_or_none(audio_stream.get("channels"))

    duration_seconds = _float_or_none(fmt.get("duration"))
    if duration_seconds is None and video_stream:
        duration_seconds = _float_or_none(video_stream.get("duration"))

    codec_id = identify_codec(codec_name, profile, codec_tag)
    codec_label = codec_display_label(codec_id, profile=profile, codec_name=codec_name)
    bit_depth = None
    bit_depth_label = None
    has_alpha = None
    if video_stream:
        bit_depth, bit_depth_label = presentation_bit_depth(
            codec_id,
            video_stream.get("bits_per_raw_sample"),
            pix_fmt,
        )
        has_alpha = resolve_alpha(pix_fmt, codec_id, profile, codec_tag)

    media_kind = "unknown"
    if config is not None and path is not None:
        media_kind = derive_media_kind(
            path,
            config,
            codec_name=codec_name,
            sequence=sequence,
        )
    elif codec_name and codec_name.lower() in {"png", "jpeg", "mjpeg", "tiff", "tga", "exr", "bmp", "gif", "webp", "apng"}:
        media_kind = "image"
    elif sequence:
        media_kind = "image_sequence"
    else:
        media_kind = "video" if video_stream else "unknown"

    vfr_reason = None
    variable = False
    if media_kind == "video":
        vfr_reason = variable_frame_rate_reason(
            framerate,
            avg_framerate,
            nb_frames,
            duration_seconds,
        )
        variable = vfr_reason is not None
        if variable:
            logger.info(
                "Variable frame rate path=%s r=%s avg=%s frames=%s duration=%s",
                path,
                framerate,
                avg_framerate,
                nb_frames,
                duration_seconds,
            )

    return MediaSpecs(
        width=width,
        height=height,
        framerate=framerate,
        codec_name=codec_name,
        codec_tag=codec_tag,
        color_space=color_space,
        color_range=color_range,
        audio_sample_rate=audio_sample_rate,
        audio_channels=audio_channels,
        duration_seconds=duration_seconds,
        media_kind=media_kind,
        probe_succeeded=True,
        probe_error=None,
        profile=profile,
        pix_fmt=pix_fmt,
        bit_depth=bit_depth,
        bit_depth_label=bit_depth_label,
        has_alpha=has_alpha,
        codec_id=codec_id,
        codec_label=codec_label,
        avg_framerate=avg_framerate,
        variable_frame_rate=variable,
        vfr_reason=vfr_reason,
        nb_frames=nb_frames,
    )


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _empty_specs(error: str) -> MediaSpecs:
    logger.info("ffprobe failed: %s", error)
    return MediaSpecs(
        width=None, height=None, framerate=None,
        codec_name=None, codec_tag=None,
        color_space=None, color_range=None,
        audio_sample_rate=None, audio_channels=None,
        duration_seconds=None,
        media_kind="unknown",
        probe_succeeded=False,
        probe_error=error,
    )


def _parse_framerate(value: str | None) -> float | None:
    """Parse a framerate string such as '30/1' or '30000/1001' into a float.

    '0/0' and other non-positive rates are missing, not a real rate.
    """
    if not value or value == "N/A":
        return None
    try:
        if "/" in value:
            num, den = value.split("/", 1)
            den_int = int(den)
            if den_int == 0:
                return None
            rate = round(int(num) / den_int, 6)
        else:
            rate = float(value)
    except (ValueError, ZeroDivisionError):
        return None
    if rate <= 0:
        return None
    return rate


def _clean_profile(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.lower() in {"unknown", "n/a", "-99", "-1"}:
        return None
    return text


def _positive_int(value: object) -> int | None:
    number = _int_or_none(value)
    if number is None or number <= 0:
        return None
    return number


def _int_or_none(value: object) -> int | None:
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def _float_or_none(value: object) -> float | None:
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
