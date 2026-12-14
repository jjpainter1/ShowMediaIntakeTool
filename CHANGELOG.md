# Changelog

All notable changes to Show Media Intake Tool v2 are documented here for GitHub releases and handoff notes.

## [Unreleased]

### Fixed

- A file that is already in a screen folder or in `_REVIEW` is no longer overwritten. The new copy is saved under a new name, and the file that was already there is left as it was. This includes files that failed a probe and image sequences.
- A delivery is treated as already present only when the size and the modified time match. If the size matches but the time does not, the tool compares the file contents. Every frame of a sequence is checked. Frames that are already there are skipped; the missing ones are copied.
- If the same filename shows up twice in one delivery, every copy goes to `_REVIEW` so you can decide which one to keep. The copy uses the scan the backend just made, not a plan sent back by the screen. A destination outside `Media/` is refused, and a file that changed after the scan is not copied.
- Only one copy can run into a show at a time, whether it was started from the app or the command line. A second copy is turned away. Temporary-file cleanup only removes this tool's own part files.
- `show_config.json` and the recent-shows list are saved by writing a complete new file and then replacing the old one. A `.bak` copy is kept. A crash in the middle of a save leaves the previous file in place.
- A hand-edited config that is missing required strictness settings loads with the starter-template defaults, and the dashboard says so. A config that is not valid JSON, or that was saved by a different version, explains what is wrong instead of crashing.
- When a copy fails, the screen shows a plain-language sentence. The technical detail is written to the log.
- A duplicate-filename warning names only the other folders that contain that same filename.
- The command-line tool prints a warning when a config loaded with default settings. If input ends at the "fix the config" prompt, it stops with a short message instead of a traceback.
- On Windows, a second copy can read who is already copying. The lock note is written at the start of the file, and the reader stops before the locked byte without reading ahead into it.
- Stopping the backend uses the process id the Python process recorded for itself. A venv launcher and the real interpreter are not treated as the same process. Checking whether that process is still running does not send Ctrl+C.
- `cli_intake.py` can run one intake from the command line (`intake --show --source`) without a menu, a folder dialog, or a prompt. No arguments still opens the menu. Checkmarks print on a Windows console that is not using UTF-8.
- The backend prefers port 18080 and, if something else already has that port, picks a free one. It does not stop the other program. Each launch writes a small runtime file (port, token, and instance id) under `%LOCALAPPDATA%\ShowMediaIntakeTool` and checks that token on every request. A second backend exits instead of starting. The desktop app reads the port from that file, and a second window focuses the one already open.
- The launch screen says "Connecting to the backend…" and keeps trying while the helper starts, including when the window opens first. If it still can't connect, the message is plain language. Raw "Bad Gateway" and "connection refused" text is not shown.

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
