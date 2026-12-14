# Delivery spec sheet accuracy

The delivery spec (`modules/spec_generator.py`) is a vendor-facing Word document. Every technical cell must state a value the show config actually holds. Placeholder sentences and hard-coded defaults that the config cannot check are removed.

## Per-screen frame rate and color

`output_specs.mode` of `per_screen` means each screen has its own frame rate, color space, and color range (`screens[].expected_specs`, falling back through `effective_specs_for_screen`). The video-spec table used to say "see Notes" and then write `[Optional Notes]` in every Notes cell.

Decision: put the real values in the cells vendors read, and also on each screen row when the screens do not all match. Do not point at Notes.

- When every screen shares one frame rate, the Frame Rate cell is `{rate} fps - must match across all deliverables for this show`. A missing rate is `As agreed with operator` with that same clause. The rate includes the `fps` unit.
- When frame rates differ, the cell lists them and drops the "must match" clause, because that clause would be false: `SCR01: 30 fps; SCR02: 60 fps`. A screen with no rate is `as agreed`.
- Color works the same way. One shared value keeps the existing house wording: `Rec. 709 - video/legal range (luma 16-235). Not full range`, or `Rec. 709 - full range` for `pc`. A missing range does not claim legal range. Differing screens use a short list: `SCR01: Rec. 709, legal range; SCR02: Rec. 2020 (NCL), full range`.
- When those video values differ across screens, each screen's Notes cell repeats that screen's own line: `60 fps, Rec. 2020 (NCL), full range`. A screen with no video values says `As agreed with operator`. When every screen matches, Notes stays blank.
- A screen that sets `audio_sample_rate` or `audio_channels` to something other than the show value appends that override to its Notes cell, and the Audio row names the exception (`SCR02: 96 kHz, 6 channels`). Show-level audio stays on the Audio row.
- `SCRall` is not an output. Its Notes cell is blank.
- The paragraph under the screen table is unchanged: `delivery.optional_screen_notes`, or the existing diagram sentence. The literal `[Optional Notes]` is never written into a cell.

Uniform shows (and per-screen shows whose screens all match) use the single-value cells and blank Notes.

## Sample rate

| Hz | Printed |
|---|---|
| 44100 | 44.1 kHz |
| 48000 | 48 kHz |
| 96000 | 96 kHz |

Any other positive rate is the same rule: divide by 1000 and strip trailing zeros (`88200` → `88.2 kHz`). There is a space before `kHz`.

## Audio bit depth

`expected_specs` has no required bit-depth field, and intake does not check one. The generator used to print `24-bit` anyway.

`expected_specs.audio_bit_depth` is optional. When it is a positive whole number, the audio line includes it (`16-bit`, `24-bit`). When the key is missing or null, the line does not mention bit depth. A value that is not a positive whole number is refused while the config is read, with a plain-English error.

The editor does not have a bit-depth control. A show file that already contains the key is honored, and saving from the editor keeps unknown keys it loaded. This spec does not add a new required config field.

When sample rate, channel count, and bit depth are all unset, the audio line is `As agreed with operator.` It does not keep the template sentence that invented 48 kHz, 24-bit, and stereo. If only some of those are set, the missing sample rate or channel count says it is as agreed. Bit depth is omitted rather than filled in.

The rest of the sentence stays: `Audio extracted at intake - embed in videos, don't deliver separately`.

## Color space names

Known ffprobe and config tokens map to a friendly label. Lookup is case-insensitive and treats `_` like `-`. Anything else is printed unchanged.

| Token | Label |
|---|---|
| bt709, rec709, rec.709 | Rec. 709 |
| bt2020, rec2020, rec.2020 | Rec. 2020 |
| bt2020nc, bt2020ncl | Rec. 2020 (NCL) |
| bt2020c, bt2020cl | Rec. 2020 (CL) |
| smpte170m, bt470bg, bt470m | Rec. 601 |
| smpte240m | SMPTE 240M |
| gbr, rgb | RGB |
| srgb, iec61966-2-1 | sRGB |
| smpte431, dci-p3 | DCI-P3 |
| smpte432, display-p3 | Display P3 |

`gbr` is the config and ffprobe name for RGB. It is not labeled sRGB. sRGB is reserved for `srgb` and `iec61966-2-1`.

## Other corrections

These were wrong on the generated document and are fixed with the rules above:

- Show Date is the show's date. Delivery Target stays `[YYYY-MM-DD]` so the operator can fill it in before sending. The two placeholders were swapped because the show-date placeholder is split across Word runs, and replacement hit the first run that contained the whole token.
- The folder root uses the show date (`ShowName_20261214/`). It was left as `ShowName_YYYYMMDD/` after the project name was substituted.
- The codec cell is only the codec list. The template's `(Additional Info goes here if needed)` is not left in.
- The key-rules line reads "are not the same content".
- Screen numbering reads "from the audience's view, left to right, starting with the screen furthest away". The cloud-delivery rule says "please organize by screen".
- Example filenames still use the sample date `20260425` from the filename helper. That date is an example slug, not the show date.

## Failures

`generate_spec` raises `SpecGenerationError`. The message is one plain sentence an operator can read. A missing show name or missing expected specs is refused before a document is written. A missing `screens` key and `screens: []` are the same case: no document is written, and the error is "Add at least one screen in Config before generating the delivery spec." `POST /api/spec/generate` returns that sentence as HTTP 400 `detail`. The spec screen shows `detail` for a 400, so the operator sees that sentence. Any other failure while building the document is logged with the traceback on the `smit` logger and re-raised as that same plain error. Callers do not see a traceback as the error text.
