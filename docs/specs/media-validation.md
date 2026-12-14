# Media validation

Deeper checks for delivery files: which codec is actually inside the container, whether it has alpha, whether the frame rate looks variable, and whether the file is still being written. The intake screen only displays what Python decided. Config identifiers already used by shows (`prores_422_hq`, `h264`, `notchlc`, and the rest) stay the same.

## Where the rules live

| Rule | Module |
| --- | --- |
| Codec id, display name, pixel format, bit depth, alpha, variable frame rate | `modules/media_validation.py` |
| Reading ffprobe JSON into `MediaSpecs` | `modules/ffprobe_wrapper.py` (calls the module above) |
| Allowed-codec / preferred-codec routing, and attaching warnings and info lines | `modules/intake.py` |
| Growing-file and partial-name check | `modules/file_stability.py` |

The React app does not decide any of these. It renders fields the backend already filled in.

## Codec identification

ffprobe fields, in this order:

1. `codec_name` plus `profile`, when that pair names a known codec.
2. `codec_tag_string` (fourcc), when the name and profile do not.
3. `codec_name` alone, when the codec has no profile that changes the config id (H.264, HEVC, DXV, NotchLC, stills, or HAP with no variant).

A tag that is not a MOV/MP4 fourcc does not hide a known `codec_name`. That is the MKV and AVI case: `codec_name` `h264` with a tag such as `V_MPEG4/ISO/AVC` is `h264`, not "Unknown codec".

If the profile and the tag name two different codecs, the profile wins. The log records both values. The operator sees the plain-English result, not the disagreement.

`codec_tag_string` values that ffprobe prints as `[0][0][0][0]` mean "no tag" and are ignored.

### Config identifiers

These strings are what `expected_codecs` and `preferred_codecs` already use. New shows can add the new ids from the config editor. Existing show files do not need edits.

| ffprobe signal | Config id | On-screen name |
| --- | --- | --- |
| `prores` + profile Proxy / LT / Standard / HQ / 4444 / XQ (or the longer "Apple ProRes …" names, or profile numbers 0–5) | `prores_422_proxy`, `prores_422_lt`, `prores_422`, `prores_422_hq`, `prores_4444`, `prores_4444_xq` | ProRes Proxy, ProRes LT, ProRes 422, ProRes 422 HQ, ProRes 4444, ProRes 4444 XQ |
| Same family, profile missing | fourcc fallback `apco` `apcs` `apcn` `apch` `ap4h` `ap4x` | same names |
| `prores` with no profile and no known tag | none | the file is an unrecognized ProRes |
| `h264` or `avc`; tags `avc1` `avc3` `h264` `x264` | `h264` | H.264, plus the profile word when ffprobe names one (High, Main, Baseline) |
| `hevc` or `h265`; tags `hvc1` `hev1` `hevc` | `h265` | H.265 |
| `hap` + profile or fourcc Hap1 / Hap | `hap` | HAP |
| Hap5 / HAP Alpha | `hap_alpha` | HAP Alpha |
| HapY / HAP Q | `hap_q` | HAP Q |
| HapM / HAP Q Alpha | `hap_q_alpha` | HAP Q Alpha |
| Hap7, or a profile string HAP 7 / HAP R / BC7 | `hap7` | HAP 7 |
| `hap` with no variant | `hap` | HAP |
| `dxv`, or tags `dxdi` `dxv1` `dxv3` | `dxv` | DXV. A profile word from ffprobe is shown after the name. It does not create a second config id. |
| `notchlc` or `notch_lc`, or tag `nclc` | `notchlc` | NotchLC |
| Existing tags `avdh` `avd1` | `dnxhd` | DNxHD |
| `mp4v` | `mpeg4` | MPEG-4 |
| `wmv3` | `wmv3` | WMV |
| Still codecs already accepted (`png`, `apng`, `jpeg`, `mjpeg`, `tiff`, `tga`, `exr`, `bmp`, `gif`, `webp`) | the still id (`png`, `jpeg`, …) | PNG, JPEG, TIFF, TGA, OpenEXR, BMP, GIF, WebP |

HAP 7 is included because some files carry the Hap7 fourcc. FFmpeg does not always put a stable profile name on it. The fourcc is enough. HAP 7 is not treated as having alpha unless the pixel format says so.

DXV stays one config id. ffprobe's DXV profile text is not stable enough to split DXV / DXV3 / High into separate allowed-codec entries. Operators who allow `dxv` allow the family.

DXV alpha is not read from `pix_fmt` alone. FFmpeg decodes both DXT1 (no alpha) and DXT5 (alpha) as `rgba`. The texture name decides it, from `profile` or `codec_tag_string` when that field is `DXT1`, `DXT5`, `YCG6`, or `YG10`:

| Texture | Alpha |
| --- | --- |
| DXT1, YCG6 | no |
| DXT5, YG10 | yes |
| `yuv420p` without a texture name | no (YCG6's pixel format) |
| `yuva420p` without a texture name | yes (YG10's pixel format) |
| `rgba` with no texture name, including a profile such as `High` | unknown |

Unknown is reported as "DXV, alpha can't be read from the file header." It is not shown as an alpha badge and it does not fail the file. Container tags `DXDI`, `dxv1`, and `DXD3` do not say which texture is inside. ffmpeg 8.1.1 reports an encoded DXV as `profile=unknown`, `codec_tag_string=DXD3`, and `pix_fmt=rgba`, with no texture name. `DXD3` is not treated as alpha, because a Resolume DXV3 file can carry alpha under the same tag.

H.264 profile (Baseline, Main, High) does not change the config id. The word is only part of the label.

### Routing

Unchanged strictness keys: `codec` and `codec_flavor`.

- Id missing: strictness `codec`. Plain sentence: the codec could not be matched to a delivery codec this show knows. The log line has `codec_name`, `profile`, and `codec_tag`.
- Id not in `expected_codecs`: strictness `codec`. Sentence names the on-screen codec and the config id, so the operator can add that id.
- Id in `expected_codecs` but not in `preferred_codecs`: strictness `codec_flavor`. Same wording as before, in plain language.
- Stills and image sequences still skip codec and frame-rate checks. Resolution checks stay. The still's format name is still reported for the badge.

## Pixel format, bit depth, and alpha

Stored on `MediaSpecs` and sent to the UI:

- `pix_fmt` — ffprobe's string, unchanged.
- `bit_depth` — `bits_per_raw_sample` when it is a positive number. Otherwise read from the pixel format: `p10` / `p12` / `p16`, `rgb48` and `rgba64` as 16-bit, and plain names such as `yuv422p` or `rgba` as 8-bit. Missing stays null. The UI shows nothing rather than a guessed depth. ProRes 4444 and ProRes 4444 XQ are the exception: ffprobe decodes them as 12-bit (`yuva444p12le`) even when the master was 10-bit, so `bit_depth` stays null and `bit_depth_label` is `12-bit decode` (or `10-bit decode` when the decoder reported 10). The info line is short: `ProRes 4444, alpha, 12-bit decode.`
- `has_alpha` — true, false, or null when it cannot be told.

Alpha is true when any of these hold:

- Pixel format starts with `yuva`, `ya` (but not `yuv`), `rgba`, `argb`, `bgra`, `abgr`, `gbrap`, or `ayuv`. Examples: `yuva444p10le`, `rgba`, `bgra`, `ya8`.
- The codec id is `hap_alpha` or `hap_q_alpha`, even if the pixel format does not say alpha. HAP often reports a format that omits it.
- ProRes 4444 counts as alpha only when the pixel format has an alpha channel. Profile 4444 by itself does not.

There is no strictness key for alpha, bit depth, or pixel format. They are one info line, for example: "Pixel format yuva444p10le, 10-bit, with an alpha channel." They do not change copy / review, and they do not change exit codes.

A future config key such as `validation_strictness.alpha` (`strict` / `warn` / `info` / `ignore`) could turn "alpha present" or "alpha missing" into a routed check. This version does not add that key, so old configs keep loading with the same defaults.

## Variable frame rate

Compared for video only (not stills, not image sequences):

- `r_frame_rate` (already stored as `framerate`) against `avg_frame_rate`.
- When `nb_frames` and `duration` are both present, `nb_frames / duration` is a third rate.

Two rates "disagree" when both are positive and the relative difference is greater than 1 percent. That keeps 29.97 and 30, and 23.976 and 24, as the same nominal rate. A phone variable-frame-rate file (container 60, average 23.976) is over that line.

Flagged as a **warning** (copy with a warning, not `_REVIEW`) when:

- Container rate and average rate disagree, or
- Those two agree, but the frame-count rate disagrees with both, and the file has at least 8 frames and at least 0.5 seconds. Shorter clips are too noisy to call from a frame count alone.

`avg_frame_rate` of `0/0` or missing is "no average", not variable. A missing pair is not variable.

The warning is not gated by `validation_strictness.framerate`. A show can ignore a wrong target frame rate and still needs to hear that the file's own timing moves. It is one sentence. When the header rate and the average disagree, the frame count is not repeated: `Variable frame rate: the header says 30 fps but it averages 16.09 fps. Playback may stutter on the media server.` Rates are shown to two decimal places. It is a warning even when other checks fail; failures still send the file to `_REVIEW`.

The frame-rate check against the show's expected fps is unchanged and still uses the container rate (`r_frame_rate`).

## Files that are still being written

Constant `STABILITY_WINDOW_SEC` in `modules/file_stability.py` is **2.0** seconds. `build_intake_plan` and `execute_plan` take `stability_window` and `stability_sleep` so tests can pass a no-wait sleep. Production callers leave them unset.

One sample of size and mtime is taken for every file in the delivery, the window elapses once, then a second sample is taken. A file whose size or mtime changed is unstable. The whole delivery waits about two seconds, not two seconds per file.

### Names that are not media yet

Skipped during the folder walk. They are not planned, not copied, and not counted as copied, skipped, review, failed, or waiting. Exit codes do not change. The log names each ignored path.

- Suffix `.tmp`, `.part`, `.crdownload` (any case).
- File name starting with `~$`.
- Any path component `.dropbox.cache`.

Hidden files (a path part starting with `.`) were already skipped. `.dropbox.cache` is also matched by name so the rule is explicit.

### What happens to an unstable file

It is not copied and not sent to `_REVIEW`.

- Plan action `HOLD`.
- Info line: `Still being written. Run intake again when the transfer finishes.`
- The command-line plan table labels that row `Still writing`, short enough to stay intact at 80 columns. The Destination column says `(left in drop)`. `--json` sets that item's `destination` to `null`, because the planned folder is often `_REVIEW` and the file is not copied there. The summary line counts those files. `--json` adds `results.waiting` and keeps stderr to the one summary line. Exit codes stay 0–6, and `--dry-run` still exits 0.
- A probe error on that file is logged and removed from the failure list. The operator sees the transfer sentence, not a traceback and not "could not read metadata". Other real failures (a bad name, a codec the show rejects) stay on the plan as text, but the action stays `HOLD` so nothing is copied.
- Execute checks again, with the same window, for every file that would otherwise be copied. A file that grew after a clean scan becomes `HOLD` at execute time.

### How they are counted

`HOLD` is not a failure and not a review.

| Count | Unstable file |
| --- | --- |
| copied | no |
| skipped (already delivered) | no |
| routed to `_REVIEW` | no |
| copy_failures | no |
| `results.waiting` (new) | yes |
| item outcome | `waiting` (new) |

Exit codes stay 0–6. A delivery that is only waiting files exits 0. `--fail-on-review` does not see them. A file that was stable during the execute window but no longer matches the scan signature is still a copy failure ("changed after the scan"), same as before. That is a file that was replaced, not one that was still growing during the check.

## API fields

Added. Nothing renamed or removed.

On each plan's `specs`:

- `codec` — config id, as today when the tag was known. Still the id (`h264`), not the display name.
- `codec_label` — display name.
- `profile`, `pix_fmt`, `bit_depth`, `has_alpha`.
- `variable_frame_rate` — boolean.
- `avg_framerate` — number or null.

On a plan: `action` may be `HOLD`.

On an execute result: `waiting` is a list of source paths. `results.waiting` is the count on the CLI JSON object. `items[].outcome` may be `waiting`.

CLI `--json` objects keep every existing key.

## Intake table

The plan table keeps its columns. Cells render compact badges from the backend fields:

- Codec: display name, bit depth (`10-bit`) when known, `Alpha` when `has_alpha` is true. No alpha badge when it is false or unknown.
- Resolution: `1920×1080`.
- Frame rate: the container rate, and a `VFR` badge when `variable_frame_rate` is true. Stills stay `N/A`.

`HOLD` uses a Wait badge, not the red review badge. The destination cell says `(left in drop)`, matching the command-line table. The summary counts files that are still being written.

The command-line Note column, and the lines under a GUI row, lead with a hold reason or a rejection, then warnings, then picture info. A long pixel-format line does not take the only visible note. Each command-line row stays on one line at 80 columns; further reasons are `(+N more)` until `--verbose`.

Colors for the new badges are CSS variables on `:root` in `frontend/src/App.css`.
