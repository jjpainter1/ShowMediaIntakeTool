# Changelog

All notable changes to Show Media Intake Tool v2 are documented here for GitHub releases and handoff notes.

## Unreleased

### Test patterns (PR 3: Config → Test Patterns tab)

- Added the **Test Patterns** tab inside **Edit Config** (between Screens and Validation) with a live true-aspect-ratio Canvas preview, show-wide **Defaults for all screens** editor, and per-screen override controls with **Use show defaults** switches.
- Added full GUI controls for all four styles (`LED colour`, `LED gray`, `Projection`, `Blended projection`), screen type and non-square LED panel size (`W × H`), blended projection layout with **Set resolution from blend layout**, master **Info block** toggle (`info.enabled`) + line toggles + size slider, **Layers**, **Horizontal line** (color + quick swatches, thickness, vertical position %, and **Below info block** / **On top of info block** layering), and style-specific options.
- Added per-screen export (`⤓`) alongside **Export all**, sharing the overwrite confirmation modal (Replace / Skip existing / Cancel) and result banner with **Open folder**.
- Updated `buildConfigPayload` so top-level `test_patterns` and per-screen `screen_type`, `panel_resolution`, `blend`, and `test_pattern` persist cleanly when saving `show_config.json`.

### Test patterns (PR 2: Canvas renderer and PNG export)

- Added the self-contained HTML5 Canvas renderer in `frontend/src/test-patterns/` (enforced by ESLint `no-restricted-imports`) supporting all four styles: LED colour panels, LED gray checker, Projection, and Blended projection, plus the master Info Block toggle and horizontal alignment line (above or below the info block).
- Bundled the Inter variable font (SIL OFL 1.1, credited in `THIRD-PARTY-NOTICES.txt`) with graceful fallback to `sans-serif`, and added a Web Worker (`render.worker.ts`) for off-thread PNG encoding.
- Added `POST /api/test-patterns/plan` and `PUT /api/test-patterns/plan/{plan_id}/items/{index}` with stdlib PNG validation (magic bytes, IHDR dimensions/8-bit/non-interlaced RGB/RGBA, IEND), path-traversal/symlink checks, and atomic `.smit-part` + `os.replace` writes (plain overwrite after confirmation, no `_replaced` folder).
- Added a minimal **Export test patterns** button on the Config → Screens tab with overwrite confirmation, progress, over-limit refusal (> 16384 px / > 268 MP), and **Open folder** action.

### Test patterns (PR 1: data model and rules)

- `show_config.json` accepts optional test pattern settings: `screen_type`, `panel_resolution`, `blend`, and `test_pattern` on each screen, and `test_patterns` for the whole show. Schema stays 2. Shows without these keys load and save exactly as before.
- Show-wide defaults include the info block with a master on/off switch, the layers, projection square size, LED gray colors and line widths, and an optional solid horizontal alignment line (color, thickness, vertical position, and whether it is drawn above or below the info block).
- Loading ignores missing keys silently. A value that is not recognized falls back to its default with one plain note. Saving refuses invalid values with a plain-English message. Unknown keys are kept.
- Display names may now contain spaces and `. ( ) &`, up to 64 characters, with no leading, trailing, or doubled spaces. Screen ids keep the strict letters, digits, hyphen, and underscore rule.
- New `POST /api/test-patterns/check` validates and resolves settings and returns derived counts, info block text, file names, and size warnings. Nothing is written to disk. There is no visible change in the app yet.

### Screens

- Config → Screens reorders screens by dragging a handle, or with Up, Down, and Alt+Arrow. The new order is the order of the `screens` array in `show_config.json`. A reorder does not change anything else in the file.
- Duplicate copies a screen and suggests the next free id, such as SCR05 after SCR04.
- Bulk add previews a range such as SCR01–SCR12. Ids already in the show are marked and skipped. The backend checks the range before anything is added.
- Delete asks in the app's own dialog and names the screen. The last delete can be undone until you leave configuration.
- Each screen shows a small rectangle in its real aspect ratio, with the pixel size beside it.
- Typing a screen id no longer rebuilds the card. The card keeps a temporary id in the editor that is not saved in `show_config.json`.
- Screen ids that differ only by case are refused. SCR04 and scr04 would share a folder on Windows.
- Letting go of a drag is the only way it reorders the list. A cancelled drag, a lost pointer, or Escape puts the cards back. The page scrolls a little when the pointer is near the top or bottom of the window.
- Screen ids can be at most 64 characters. Resolution width and height have to be from 1 to 32768. A trailing newline is not a valid id.
- Add and Duplicate use the list as it is when the answer comes back. The bulk-add dialog stays open if you click the dimmed page after changing the form. Escape closes a dialog once.
- A custom frame rate can be typed as 29.97 or 59.94. The number is checked when you leave the field.
- Each screen card shows its position number and a color stripe. The same color outlines its aspect preview. A moved card flashes briefly, and cards slide to their new place after a drag or Up/Down. Both are off when Windows asks for reduced motion.
- A blank display name shows "Display name (optional)" and a yellow note. It does not block saving.
- Screen problems such as a duplicate id show while you type. The backend checks the list with the same rules a save uses. The input gets a red outline, a summary sits above Save, and Save stays off until the problems are fixed.
- The Screens list no longer appears under Expected Specs or other tabs after saving.
- Expected Specs: the custom frame rate box accepts 29.97 and 59.94. Frame rates outside 1 to 240 are refused with a plain sentence. Only the label text opens a dropdown, and the Framerate and Audio Sample Rate fields line up.
- Screens: a Sort button next to Bulk add orders the list by Screen ID, ascending or descending (SCR2 before SCR10). Sorting counts as an unsaved change, like a drag. Cards have no order numbers; the preview shows the Screen ID, and the display name under it when there is one. The card background is a little closer to the panel behind it.
- Screens: each card is tinted with its own accent color at 10%, so the bar, the card, and the preview border match. Card accents no longer use red, pink, yellow, or yellow-green, which could look like errors or notes.

### Command line

- The plan is one row per file, sized to the terminal and never narrower than 80 columns. An image sequence stays one row and keeps its frame count when the name is shortened. Extra reasons show as `(+2 more)` until you pass `--verbose`. `--json` stderr is the one-line summary plus warnings; the log path is only in the JSON, and it is the file that run wrote. A dry run, and a run that stops because `--yes` was left off, do not write an intake log. End of input at the menu exits with a short sentence. The menu banner and `--version` read `version.json`. An invalid filename prefix is a complete sentence. `scripts\run-tests.ps1` accepts `-Python` or `SMIT_PYTHON` when the checkout has no `.venv` of its own.
- A file that is still being written is a "Still writing" row in that table, with destination `(left in drop)`. `--json` sets `destination` to `null` and adds `results.waiting`. That is not a failed copy. Exit codes stay 0–6, and `--dry-run` still exits 0. The note column leads with a rejection or the hold reason. A variable-frame-rate warning is one sentence. DXV alpha follows the texture name (DXT1, DXT5, YCG6, YG10). An rgba file with no texture name, including tag DXD3, says "DXV, alpha can't be read from the file header." ProRes 4444 shows the profile and "12-bit decode" instead of calling the decoder depth the master depth.

### Added

- Codec checks use ffprobe's codec name and profile, with the container tag only as a fallback. HAP, HAP Alpha, HAP Q, HAP Q Alpha, HAP 7, DXV, NotchLC, ProRes profiles, H.264, and H.265 are recognized, including inside MKV and AVI. Existing codec ids in a show config still match.
- The intake plan shows the codec, resolution, frame rate, bit depth, and an alpha badge. A file whose timing looks variable gets a VFR warning.
- Pixel format, bit depth, and alpha are reported as information. They do not change where a file is copied. A future config setting could require or reject alpha.
- A file that is still growing, or a partial download name (`.tmp`, `.part`, `.crdownload`, `~$`, `.dropbox.cache`), is not copied. The operator is asked to run intake again when the transfer finishes. That is not a failed copy, and the command-line exit codes are unchanged.

### Fixed

- The Intake Complete summary no longer shows "Infinity GB". The backend now counts files and bytes (an image sequence counts every frame) and the screen only displays them. A size that is not a real number reads as 0 B.
- A file skipped because an identical one is already in the show folder is easy to spot: a muted row with a "SKIPPED - identical" badge in the plan, a skip count in the summary bar and on the results screen, and a skipped list that opens by default when it is short.
- Proceed with Copy is disabled, with a short reason underneath, when nothing would be copied (everything is already in the show folder, still being written, or there are no files). Files headed for _REVIEW still count as something to copy.
- The delivery spec's folder tree is complete and consistently styled for shows with more than five screens. Extra tree lines used to overwrite the test-render heading and the first key rule, and lost the tree's font and shading.
- The delivery spec states each screen's frame rate and color when screens differ. It no longer tells vendors to check a Notes column that only said "[Optional Notes]".
- Sample rates print as 44.1 kHz, 48 kHz, and 96 kHz. Bit depth is included only when `expected_specs.audio_bit_depth` is set.
- Common color-space names such as bt2020nc print as Rec. 2020 (NCL). An unknown name is left as written.
- Show Date is the show's date, and the delivery folder name uses that date. Delivery Target stays blank for the operator to fill in. The codec cell no longer keeps the template's "Additional Info goes here" placeholder.
- A show with no screens does not get a delivery spec. The screen says to add at least one screen in Config. Screen numbering is "from the audience's view, left to right, starting with the screen furthest away", and the cloud-delivery line says "please".

## 2.2.2 - 2026-12-14

A copy no longer replaces a file that is already in the show, the app finds its own backend without stopping another program on port 18080, and one intake can be run from the command line without the menu.

### Copying a show

- A file that is already in a screen folder or in `_REVIEW` is no longer overwritten. The new copy is saved under a new name, and the file that was already there is left as it was. This includes files that failed a probe and image sequences.
- A delivery is treated as already present only when the size and the modified time match. If the size matches but the time does not, the tool compares the file contents. Every frame of a sequence is checked. Frames that are already there are skipped; the missing ones are copied.
- If the same filename shows up twice in one delivery, every copy goes to `_REVIEW` so you can decide which one to keep. The warning names only the other folders that contain that same filename. The copy uses the scan the backend just made, not a plan sent back by the screen. A destination outside `Media/` is refused, and a file that changed after the scan is not copied.
- Only one copy can run into a show at a time, whether it was started from the app or the command line. A second copy is turned away and, on Windows, says who started the copy and when. Temporary-file cleanup only removes this tool's own part files.
- `show_config.json` and the recent-shows list are saved by writing a complete new file and then replacing the old one. A `.bak` copy is kept. A crash in the middle of a save leaves the previous file in place.
- A hand-edited config that is missing required strictness settings loads with the starter-template defaults, and the dashboard says so. The command-line menu prints that warning too. A config that is not valid JSON, or that was saved by a different version, explains what is wrong instead of crashing. If input ends at the "fix the config" prompt, the menu stops with a short message instead of a traceback.
- When a copy fails, the screen shows a plain-language sentence. The technical detail is written to the log.

### Finding the backend

- The backend prefers port 18080. If something else already has that port, this app picks a free one and leaves the other program running.
- Each launch writes a small file under `%LOCALAPPDATA%\ShowMediaIntakeTool` with the port, a token, and an id for this launch. Every request except the health check must send that token. A second backend exits instead of starting. Opening the desktop app again brings the window that is already open to the front.
- The desktop window is allowed to read that port and token, and to open the log folder.
- The launch screen says "Connecting to the backend…" and keeps trying while the helper starts, including when the window opens first. If it still can't connect, the message is plain language. Raw "Bad Gateway" and "connection refused" text is not shown.
- Stopping the backend uses the process id the Python process recorded for itself. The venv launcher and the real interpreter are not treated as the same process. Checking whether that process is still running does not send Ctrl+C.

### Command line

- `cli_intake.py intake --show --source` runs one intake with no menu, no folder dialog, and no prompt. Add `--dry-run` to print the plan without copying, or `--yes` to copy. No arguments still opens the menu.
- Checkmarks and warning marks print on a Windows console that is not using UTF-8.

---

## [2.2.1] — 2026-08-12

VM-verified patch release. Fixes first-time setup and backend startup on clean Windows machines.

### Fixed

- **Backend port changed to 18080** — avoids conflict with Pixera Companion and other tools on port 8000. Port is centralized in `version.json` (`backend_port`) and used by launcher scripts, dev proxy, and the packaged desktop app. Legacy port 8000 checks removed.
- **Setup crash on Windows** — `setup.cmd` smoke test no longer redirects stdout and stderr to the same file (`Start-Process` limitation).
- **Backend failed to start** — `ShowConfig` `NameError` in `ffprobe_wrapper.py` on Python 3.12 (added `from __future__ import annotations`).
- **Incomplete release zip** — packaging now stages outside Dropbox, verifies required files (including `backend\main.py`) before zipping, and avoids empty `backend\` folders from file-lock failures.
- **Setup diagnostics** — failed backend health check prints log tails (`setup-backend-test.log`, `backend.log`) and shows version/port in the setup banner.

### Changed since v2.2.0

v2.2.0 introduced still images, dashboard sequence grouping, and copy progress but had install issues on clean VMs (port conflict, missing backend files, Python import error). **Use v2.2.1 for production installs.**

### Packaging

- Artifact: `dist/ShowMediaIntakeTool-v2.2.1-win64.zip` + `.sha256`
- Verified: clean VM `setup.cmd` + desktop launch (2026-08-12)

---

## [2.2.0] — 2026-07-28

> **Do not use this release.** First-time setup and backend startup fail on clean Windows installs. Use **[v2.2.1](https://github.com/jjpainter1/ShowMediaIntakeTool/releases/tag/v2.2.1)** instead.

Field-test release: still delivery formats, dashboard sequence grouping, and live copy progress.

### Added

- **Still images and image sequences** — Config → Expected Specs: accept still delivery formats (`.jpg`, `.png`, `.tga`, `.tiff`, `.exr`, …) and numbered sequences. ffprobe reads resolution; codec/framerate/audio checks are skipped for stills. Intake groups sequence frames, validates once, and copies all frames. Sequences are always detected as one asset during scan (fast), even when stills or a format are disabled.
- **Dashboard — image sequence grouping** — Screen file panel and card counts treat numbered still sequences as one logical asset (one row, aggregated size, frame count badge). Probes first frame only for fast load.
- **Intake copy progress** — Per-file/frame progress during multi-frame copies. Byte-level progress with live percent and transferred size for large files (chunked copy with throttled WebSocket updates).

### Fixed

- **Config — custom filename convention** — Custom patterns can include any subset of tokens (not all four defaults). Routed intake still requires the `screen` token for folder routing.
- **Intake execute** — `sequence_paths` preserved through API round-trip so all sequence frames copy on execute.
- **Dashboard** — FPS shows N/A for still images and sequences.
- **Frontend** — Fixed white screen on dev load (`copyProgressPercent` export).

### Packaging

- Artifact: `dist/ShowMediaIntakeTool-v2.2.0-win64.zip` + `.sha256`

---

## [2.1.1] — 2026-06-20

### Fixed

- **Config — filename pattern reorder** — custom token order now uses pointer-based drag instead of HTML5 drag-and-drop, which does not work in the Tauri WebView2 shell on Windows.

### Packaging

- Artifact: `dist/ShowMediaIntakeTool-v2.1.1-win64.zip` + `.sha256`

---

## [2.1.0] — 2026-06-19

### Added

- **Phase 6 — Generate Spec Doc** GUI screen (backend API + frontend).
- **Flat intake mode** — scan delivery folder; valid files copy to `Media\_INCOMING` with original names.
- **Per-screen spec overrides** when `output_specs.mode` is `per_screen`.
- **Configurable filename convention** — token order, version prefix, date format, loop suffix, show token.
- **Windows distribution** — versioned zip, `setup.cmd`, desktop launcher, bundled FFmpeg, per-user Python install (`PACKAGING.md`).

### Fixed

- Config load vs save validation split (open shows with incomplete fields; save still validates).
- Spec generator maps all template placeholders from saved config except manual Delivery Target date.

### Packaging

- Artifact: `dist/ShowMediaIntakeTool-v2.1.0-win64.zip` + `.sha256`

---

## [2.0.0] — 2026-06-18

- Initial Tauri + React + FastAPI v2 desktop app.
- Launch screen, dashboard, intake wizard, config editor.
- Flat intake union validation and `_INCOMING` routing (superseded by 2.1.0 release bundle).
