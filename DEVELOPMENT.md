# Development Guide — Show Media Intake Tool v2

[![CI](https://github.com/jjpainter1/ShowMediaIntakeTool/actions/workflows/ci.yml/badge.svg)](https://github.com/jjpainter1/ShowMediaIntakeTool/actions/workflows/ci.yml)

This document is for **developers** modifying the tool from source. Operators installing the released zip should use [README.md](README.md) and [README-INSTALL.txt](README-INSTALL.txt) instead.

**Stack:** Tauri + React (desktop shell) · FastAPI (local API) · Python `modules/` (business logic)

Implementation status: [PROGRESS.md](PROGRESS.md) · Full spec: [DESIGN-V2.md](DESIGN-V2.md)

---

## Prerequisites

- Python 3.10+
- Node.js 20+
- [Rust](https://rustup.rs/) (for Tauri desktop builds)
- ffprobe on PATH for local dev (packaged releases bundle FFmpeg)

---

## Quick start

**First time:**

```powershell
cd path\to\ShowMediaIntakeTool_v2
scripts\setup-dev.cmd
```

`setup-dev.cmd` creates `.venv` from `requirements-lock.txt`, then runs `npm ci` in `frontend` so the release build has vitest and the rest of the pinned frontend toolchain.

**One command (backend + frontend in browser):**

```powershell
scripts\dev.cmd
```

Opens http://localhost:1420. Vite proxies `/api` (including WebSockets) to http://127.0.0.1:18080. Press **Ctrl+C** to stop both. The dev frontend stop only ends a Node process on port 1420. The backend stop only ends the Python process this tool started. Nothing else listening on those ports is killed.

**Tauri desktop shell (optional):**

```powershell
cd frontend
npm run tauri:dev
```

---

## Development setup (detail)

### Python backend

`scripts\start-backend.ps1` uses `.venv` when developing from source. Packaged installs use `scripts\setup.cmd` and `python-packages\` instead.

```powershell
scripts\start-backend.ps1
```

Manual equivalent:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-lock.txt
$env:SMIT_AUTH = "off"
python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 18080
```

Dev mode keeps the port in `version.json` and turns token checks off (`SMIT_AUTH=off`). A packaged launch uses `python -m backend.serve`, which always checks the token, prefers port 18080, and picks another free port if something else already has 18080. It writes `%LOCALAPPDATA%\ShowMediaIntakeTool\runtime.json` (port, token, instance id) and does not stop the other program.

### React frontend

The Node project lives in **`frontend/`**.

```powershell
cd frontend
npm install
npm run dev
```

From the **repo root**:

```powershell
npm run install:frontend   # first time only
npm run dev                # delegates to frontend/
# or:
scripts\npm-dev.cmd
```

> **Note:** `npm run dev` at the repo root requires the root `package.json` helpers. There is no root Vite app—only `frontend\`.

**Folder picker in browser dev:** Browse calls `GET /api/system/pick-folder` (Windows dialog via Python). Use `npm run tauri:dev` for the native Tauri dialog.

### Tests

```powershell
.\scripts\run-tests.ps1
# A git worktree with no .venv of its own:
.\scripts\run-tests.ps1 -Python D:\Dev\ShowMediaIntakeTool\.venv\Scripts\python.exe
# or: $env:SMIT_PYTHON = that path, then run the script with no arguments
```

Runs the Python scripts registered in `scripts\run-tests.ps1` (filename parser, intake routing, media intake, config resilience, spec generator, screen editor, intake safety, runtime discovery, API smoke, CLI, media validation, and folder picker API). The runner points `LOCALAPPDATA` at a temporary directory. The API smoke test starts its own backend on an ephemeral port and does not bind port **18080** or read the developer profile. Frontend checks: `npm test` in `frontend` (vitest).

Test pattern rules live in `modules/test_patterns.py` (and PNG export/validation in `modules/test_pattern_export.py`), covered by `scripts\test_test_patterns.py`. The self-contained HTML5 Canvas renderer lives in `frontend/src/test-patterns/` (enforced by ESLint `no-restricted-imports` with no outside or package imports) and is cross-checked against `docs/specs/fixtures/test_pattern_cases.json` in Vitest. Approved mockups and the feature spec are in [docs/specs/test-patterns/](docs/specs/test-patterns/).

Delivery-spec wording is defined in [docs/specs/spec-sheet-accuracy.md](docs/specs/spec-sheet-accuracy.md). `scripts\test_spec_generator.py` builds sample documents and reads the cell text back.

To simulate a crash after a config file has been written but before it replaces the live file, set `SMIT_ENABLE_FAULTS=1` and `SMIT_FAULT=config_before_replace`. The process exits after the temporary file is flushed. The next save removes that leftover part file. Leave both variables unset in normal use.

### Manual two-terminal workflow

```powershell
# Terminal 1
.\scripts\start-backend.ps1

# Terminal 2
cd frontend
npm run dev
```

---

## API endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/health` | ffprobe + user data readiness |
| GET | `/api/recent-shows` | Recent shows list (max 5) |
| GET | `/api/shows/load?path=` | Load show; 409 if v1 config needs migration |
| GET | `/api/shows/dashboard?path=` | Dashboard snapshot |
| GET | `/api/shows/config?path=` | Raw `show_config.json` |
| PUT | `/api/shows/config` | Save config (`{ path, config }`) |
| POST | `/api/shows/screens/next-token` | Next free screen id (`{ existing_ids, source_id }`). Ids are compared case-insensitively, and an id longer than 64 characters is refused. |
| POST | `/api/shows/screens/validate` | Check a screen list with the rules a save uses (`{ screens, intake_mode }`). Returns `{ ok, errors, warnings }`, each `{ index, field, message, level }`. A blank display name is a warning. |
| POST | `/api/shows/screens/preview-range` | Preview a screen id range. Existing ids are skipped, including ids that differ only by case. Each resolution side has to be from 1 to 32768. |
| POST | `/api/shows/migrate?path=` | v1 → v2 migration with backup |
| POST | `/api/shows/create` | Create folder + starter config |
| POST | `/api/intake/scan` | Build intake plan (sync) |
| POST | `/api/intake/execute` | Execute intake plan (sync) |
| WS | `/api/intake/scan/ws` | Scan with live progress |
| WS | `/api/intake/execute/ws` | Execute with live progress |
| GET | `/api/system/pick-folder?title=` | Native folder picker |
| POST | `/api/test-patterns/check` | Check and resolve test pattern settings for the editor's current values (`{ show_name, screens, test_patterns }`). Returns `{ ok, errors, warnings, folder, screens }`; each screen has its canvas, resolved settings, derived counts, info block text, file name, and `render` (`ok`, `warn_large`, `too_large`). Nothing is written to disk. |
| POST | `/api/test-patterns/plan` | Re-validate screens, check existing PNGs in `Media\_REFERENCE\TestPatterns`, and store an in-memory export plan (15-min TTL, max 4 plans). Body: `{ path, show_name, screens, test_patterns, screen_ids?, on_exists }`. With `on_exists: "ask"` and existing files, returns `needs_decision: true` and `plan_id: null`. |
| PUT | `/api/test-patterns/plan/{plan_id}/items/{index}` | Upload a rendered `image/png` raw body (streamed, 512 MB cap). Validates PNG signature, IHDR dimensions/depth/interlace, IEND framing, and path safety, then writes atomically via `.smit-part` + `os.replace` (plain overwrite when `on_exists: "replace"`, no `_replaced` folder). |

CORS allows `http://localhost:1420` and Tauri origins (`http://tauri.localhost`).

---

## Project layout

```
ShowMediaIntakeTool_v2/
├── backend/           # FastAPI routes → modules/
├── modules/           # Business logic (intake, config, presets, …)
├── templates/         # Starter config, presets, spec template
├── frontend/          # React + Tauri shell
├── scripts/           # Dev, packaging, and test utilities
├── assets/branding/   # Source app icon (icon_1024.png, AppIcon.ico)
├── cli_intake.py      # Power-user CLI fallback
├── version.json       # App version (read by packaging scripts)
└── DESIGN-V2.md       # Full UI/workflow specification
```

---

## Building a release

Recommended install path for operators: `C:\Tools\ShowMediaIntakeTool\`

```powershell
# Requires Rust + Node. Builds Tauri exe, bundles FFmpeg, creates dist\ zip.
.\scripts\build-release.ps1
```

Output: `dist\ShowMediaIntakeTool-v{version}-win64.zip` + `.sha256`

See [PACKAGING.md](PACKAGING.md) for the full distribution spec.

---

## CLI fallback

No arguments opens the same menu as before:

```powershell
python cli_intake.py
```

A command line can drive one intake without a keyboard or a folder dialog. It uses the same scan and copy code as the menu. It does not update the recent-shows list, and it does not open an editor or ask a question. Human sentences go to the console. The plan is one row per file, sized to the terminal (never narrower than 80 columns). A long name keeps its start and its frame count, and ends with an ellipsis. Extra reasons show as `(+2 more)` on that row, with one footer line telling you to pass `--verbose` for the rest. With `--json`, stdout is one JSON object and stderr is the one-line summary plus warnings, unless `--verbose` is also set. The log path is only the `log_path` field, and it is the file this run wrote. `--verbose` prints every per-file reason. A dry run, and a run that exits 5 because `--yes` was left off, do not write a file under `Media\_LOGS`. A real copy still does.

From a checkout at `D:\Dev\ShowMediaIntakeTool`:

```powershell
cd D:\Dev\ShowMediaIntakeTool
.\.venv\Scripts\python.exe cli_intake.py --help
.\.venv\Scripts\python.exe cli_intake.py --version

.\.venv\Scripts\python.exe cli_intake.py validate-config --show D:\Shows\MyShow_20260618

.\.venv\Scripts\python.exe cli_intake.py intake `
  --show D:\Shows\MyShow_20260618 `
  --source D:\Deliveries\Morning `
  --dry-run

.\.venv\Scripts\python.exe cli_intake.py intake `
  --show D:\Shows\MyShow_20260618 `
  --source D:\Deliveries\Morning `
  --yes

.\.venv\Scripts\python.exe cli_intake.py intake `
  --show D:\Shows\MyShow_20260618 `
  --source D:\Deliveries\Morning `
  --yes --json --fail-on-review
```

`--dry-run` prints the plan and copies nothing. Without `--yes` (and without `--dry-run`) the plan is printed and the process exits 5 so a script cannot copy by accident. Neither of those runs writes an intake log.

Exit codes:

| Code | Meaning |
| --- | --- |
| 0 | Finished. Files sent to `_REVIEW` are still success unless `--fail-on-review`. |
| 1 | Bad arguments, a missing folder, a delivery folder inside `Media`, or ffprobe is missing. |
| 2 | `show_config.json` is missing, still v1, or not valid. |
| 3 | Another copy is already running into this show. |
| 4 | One or more files failed to copy, or the copy was refused. |
| 5 | The plan is ready, but `--yes` was not given, so nothing was copied. |
| 6 | A file went to `_REVIEW` and `--fail-on-review` was passed. |

If a copy failed and a file also went to `_REVIEW`, the exit code is 4.

A file that is still being written is not copied and is not a failure. The plan table labels it `Still writing` and the destination `(left in drop)`. `--json` sets that item's `destination` to `null`. `--json` adds `results.waiting` and may set an item's `outcome` to `waiting` and its `action` to `HOLD`. With `--json`, that count stays on the one summary line; the extra "left in place" sentence is only in the JSON `message`. Partial download names are left out of the plan entirely. Neither case changes the exit codes above, and `--dry-run` still exits 0.

Each plan item's reasons may now include the pixel format, bit depth, alpha, and a variable-frame-rate warning. `specs` on the scan API adds `codec_label`, `profile`, `pix_fmt`, `bit_depth`, `has_alpha`, `variable_frame_rate`, and `avg_framerate`. The existing `codec` field is still the config id.

The growing-file check waits `STABILITY_WINDOW_SEC` (2 seconds) once per scan and once per copy. Tests pass `stability_window=0` or set that constant to `0` so they do not wait.

## Test Pattern Generator

- **Rules & validation (Python):** `modules/test_patterns.py` owns defaults, merge order (`defaults → show → screen`), panel/square/blend derivation, file naming, size limits (`16384 px` / `268 MP`), and strict validation via `POST /api/test-patterns/check`.
- **Self-contained renderer (TypeScript):** `frontend/src/test-patterns/` renders all four styles on HTML5 Canvas (and off-thread via `render.worker.ts`), isolated by an ESLint `no-restricted-imports` rule.
- **Config → Test Patterns tab:** `frontend/src/components/testPatterns/` provides the live preview, show-wide defaults, per-screen overrides, Horizontal line & Info Block controls, and per-screen / Export All workflow backed by `POST /api/test-patterns/plan` and `PUT /api/test-patterns/plan/{plan_id}/items/{index}`.

## Media validation

Codec identity, alpha, bit depth, and variable frame rate are decided in `modules/media_validation.py`. Growing files and partial download names are decided in `modules/file_stability.py`. The intake table only displays those results. The behavior and the edge cases are in [docs/specs/media-validation.md](docs/specs/media-validation.md).

```powershell
python scripts/test_media_validation.py
```

`scripts\run-tests.ps1` runs that file with the rest of the suite.

---

## Continuous integration

GitHub Actions workflow [`.github/workflows/ci.yml`](.github/workflows/ci.yml) runs on pull requests and on pushes to `main`, on `windows-latest`.

The **ci** job installs Python 3.12 from `requirements-lock.txt`, puts ffprobe on `PATH` (the copy under `tools\ffmpeg\bin` when the repo has one, otherwise the pinned FFmpeg 8.1.1 essentials build), runs `scripts\run-tests.ps1`, then in `frontend/` runs `npm ci`, `npm test`, and `npm run build`. It installs stable Rust and runs `cargo check` in `frontend\src-tauri`. `npm run lint` is reported but does not fail the job while the existing lint errors are still open.

The **security** job runs [OSV-Scanner](https://google.github.io/osv-scanner/) against `requirements-lock.txt`, `frontend/package-lock.json`, and `frontend/src-tauri/Cargo.lock`. It prints every finding. Patch and minor upgrades that keep the build and tests green are applied in the repo. Findings that are still unfixed, or whose fix needs a semver-incompatible upgrade, are reported and do not fail the job. That job runs on `ubuntu-latest` because the scanner action is a Linux container.

---

## Troubleshooting

### Vite `EBUSY` when the repo is in Dropbox

Dropbox can lock files under `node_modules` while syncing. This project sets Vite `cacheDir` to `%LOCALAPPDATA%\ShowMediaIntakeTool\vite-cache` (outside Dropbox). If errors persist:

1. Stop dev servers (Ctrl+C).
2. Pause Dropbox sync briefly; delete `frontend/node_modules/.vite` if it remains.
3. Retry `npm run dev` from `frontend`.

### Backend not reachable in dev

- Confirm `scripts\start-backend.ps1` is running (or use `scripts\dev.cmd`). Dev auth is off; the browser talks to the Vite proxy and does not read `runtime.json`.
- If port 18080 is already taken by another program, leave that program running. A packaged launch moves to a free port. Dev mode still uses 18080, so stop the dev backend from its own window (Ctrl+C) rather than killing the other program.

---

## Related docs

- [README.md](README.md) — operator-facing overview
- [PACKAGING.md](PACKAGING.md) — zip contents and setup scripts
- [CHANGELOG.md](CHANGELOG.md) — release notes
- [AGENT-INTEGRATION.md](AGENT-INTEGRATION.md) — future headless agent goals
