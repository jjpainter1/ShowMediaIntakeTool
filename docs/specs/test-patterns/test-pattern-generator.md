# Test Pattern Generator — feature spec

**Status:** Draft for JJ's review. Nothing is built yet and no repo has been changed.
**Written:** Dec 15, 2026 · **Based on:** `main` at a4efff6 (PR #11 merged) plus `feat/screens-editor` at 61d3cdc (PR #9, not merged yet).
**Mockups (approved, round 3):** `/workspace/smit_mockups/testpatterns/`
- `overview.png` — all four styles side by side
- `led_color_SCR01_2688x1152.png` (A) · `led_gray_SCR01_2688x1152.png` (B) · `proj_SCR02_1920x1080.png` (C) · `proj_blend_SCR03_3640x1080.png` (D)
- `card_mockup.png` — Screens-tab cards with a pattern thumbnail

---

## 1. Plain-English summary (for JJ)

**What you get.** Show Media Intake Tool will draw test patterns for every screen you have defined in the show, at the exact pixel size of that screen, and save them as PNG files inside the show folder. It replaces the Cinema 4D / Xpresso rig.

**Four looks, one family.**
1. **LED colour panels** (A): coloured panels with C01·R1 labels, circles, diagonals, centre crosshair.
2. **LED gray checker** (B): your C4D look with every control you rigged (panel count and size, grid line thickness, crosshair, the five colours).
3. **Projection** (C): red grid on black, white circles, edge numbers and letters.
4. **Blended projection** (D): ONE big canvas for all projectors, with the overlap bands tinted blue, labelled "BLEND 200 px", and P1, P2… labels. You load it into Pixera and split it there.

**The info block** shows project name, Screen ID, display name, resolution, panel or square count, ratio and a "Generated <date> · type" line. **Every line can be switched on or off**, and one size slider makes the whole block bigger or smaller.

**Where it lives.** A new **Test Patterns** tab in Config. Left: your screens. Right: the settings and a big live preview that updates as you type. An **Export test patterns** button writes all screens at once; each screen also has its own **Export** button. Later (low priority) each Screens-tab card gets a small pattern thumbnail.

**Where files go.** `<show>\Media\_REFERENCE\TestPatterns\SCR01_DemoShowTemplate_TestPattern_2688x1152.png`. The tool will **never silently overwrite** a file: it asks, and "Replace" moves the old file aside instead of deleting it.

**Safe for your existing shows.** The new settings are all optional. A show file from today opens exactly as before, with no new banners. Nothing about intake, validation or the delivery spec changes unless you switch it on.

**How we build it.** Four small PRs you can test one at a time (section 12). The drawing code is its own self-contained folder so it could become a stand-alone web page later.

**Things I need from you** are in section 14 (nine questions, each with my recommended answer).

Everything below is technical detail.

---

## 2. Goals and non-goals

**Goals**
- Pixel-exact PNG test patterns per screen, generated from the show config, with no Cinema 4D.
- A live preview in the GUI that is guaranteed to match the exported file (same drawing code).
- One source of rules in Python (validation, naming, paths, overwrite handling). The GUI only displays.
- Backward compatible: old `show_config.json` files load and save unchanged. Schema version stays 2.
- No new runtime dependencies (npm or pip).

**Non-goals (this spec)**
- Not a Pixera integration: we write PNGs; importing them is manual.
- No video, animated or moving patterns, no audio sync pattern.
- No dome (domemaster) or metric patterns. The Vioso "Metric" and "Domemaster" tabs are out of scope.
- No per-projector crop export, no warping or edge-blend curves. Blend zones are marked only.
- No image upload, logos or custom artwork in v1.
- No tiled export of canvases over the single-canvas limit in the first release (clear refusal instead; tiled design is in section 9 as an optional phase).

---

## 3. What exists today (checked in the repo)

| Area | Finding | Consequence |
|---|---|---|
| Stack | Tauri 2, React 19.2.7, TS 6, Vite 8.4.3, vitest 5.1.2 (`environment: 'node'`), FastAPI 0.168.0, Pydantic 2.14.4, python-docx 1.2.0. All pinned exactly. No Pillow, no canvas, no jsdom. | We add nothing. Browser canvas draws; Python handles files. Tests must not need a canvas library. |
| Screens in config | `ScreenConfig(id, name, resolution, expected_specs)` in `modules/config.py`. `screen_issues()` is the one source of screen rules (also served by `POST /api/shows/screens/validate`). | New screen keys are validated in `screen_issues`. Same live-validation path as today. |
| Unknown keys | `_build_show_config` ignores unknown keys; `validate_config` does not reject them; both the current editor (`{...screen}` spread, `withoutUid`) and PR #9's editor keep them on save. | Additive keys are safe. An older install that opens and saves a show keeps them. |
| Schema | `schema_version` must be `2`; anything else is refused. | We do **not** bump it. Optional keys only. |
| Load notes | `load_notes` (the banner) only appears for real problems, such as a resolution rewritten to canonical form. | Missing new keys produce no note. Present-but-invalid new keys produce one plain note. |
| Names | `show_name`, screen `id` and display `name` all must match `FILENAME_SAFE` (`[A-Za-z0-9_-]+`). Screen id max 64 chars. Resolution sides 1 to 32768. | Filenames built from them are safe already. **But a display name like "Center Blend" (with a space) is refused today**, and the mockup used it. See question 4. |
| Show folders | `Media` holds one folder per screen plus `_LOGS`, `_REVIEW`, `_REFERENCE`, `_INCOMING`. `modules/setup.py` `_MANAGED_FOLDERS` makes those never stale and never routed. `ensure_media_structure` creates them. | `Media\_REFERENCE` already exists for "operator-placed reference materials". A subfolder there needs no changes to intake or stale-folder detection. |
| Atomic writes | `modules/fsutil.py` writes via a same-folder `.smit-part` temp file and `os.replace`, retrying on Windows locks. | Reuse the same pattern for PNGs (add a streaming variant). |
| Server-side state | `backend/scan_store.py` keeps intake scans in memory with a TTL, so execute uses the server's copy, not the client's. | Same pattern for export plans. |
| Auth | `TokenMiddleware` requires `X-SMIT-Token` on everything except `/api/health`. | New endpoints are protected automatically. |
| Screens editor (PR #9) | Cards already have the soft fill, no number badges, Sort, and an aspect preview that shows Screen ID and display name. | The "pattern thumbnail" later replaces the plain label in that preview box. |
| Spec sheet | Table columns are Screen / Name / Resolution / Notes. Notes is blank unless per-screen video or audio values differ. `DEFAULT_SCREEN_NOTES` already says "…and template files for each screen's exact pixel dimensions". `docs/specs/spec-sheet-accuracy.md` says every technical cell must state a value the config holds. | The exported PNGs are literally those "template files". See section 10. |

---

## 4. User experience

### 4.1 Config → new **Test Patterns** tab (after Screens)

```
 Show Info | Expected Specs | Screens | Test Patterns | Validation
┌───────────────────────────────────────────────────────────────────────────────┐
│ Test Patterns                       [ Defaults for all screens ▾ ] [Export all…]│
├──────────────────────┬────────────────────────────────────────────────────────┤
│ ▌SCR01  HouseLeft    │  Style   (LED panels)(LED gray)(Projection)(Blended)   │
│   LED · gray    [⤓]  │  Type  LED ▾   Panel size 192 x 192    Panels 14 x 6   │
│ ▌SCR02  HouseRight   │ ┌────────────────────────────────────────────────────┐ │
│   Projection    [⤓]  │ │            live preview, true aspect ratio         │ │
│ ▌SCR03  CenterBlend  │ │                                                    │ │
│   Blended 2x1   [⤓]  │ └────────────────────────────────────────────────────┘ │
│                      │  Info block  [x] Project  [x] Screen ID  [x] Name      │
│                      │              [x] Resolution [x] Count [x] Ratio        │
│                      │              [x] Generated       Size ──●───── 100 %   │
│                      │  Layers  [x] Labels [x] Circles [x] Diagonals [x] Cross│
│                      │  Style options (colours, line thickness, blend…)       │
└──────────────────────┴────────────────────────────────────────────────────────┘
```

- **Left:** the show's screens in their Screens-tab order, each with an accent stripe (same colour as its Screens card), its pattern style and a small ⤓ export button. Adding, removing or sorting screens on the Screens tab is reflected here immediately.
- **Right:** settings for the selected screen, grouped: Style, Screen type and panel size (LED), Blend layout (blended only), Info block, Layers, Style options. A **Use show defaults** switch per group; only changed values are stored as overrides.
- **Defaults for all screens** (top) edits the show-wide defaults once: info toggles, size, layers, colours, grid size.
- **Preview** is drawn by the same renderer as the export, at the screen's true aspect ratio, and re-draws as you type. If a setting is invalid it keeps the last good picture and shows the plain-English reason under the field.
- **Export** buttons: per screen (⤓) and **Export all**. Both use the overwrite dialog in 8.3. After exporting, a green banner says what was written and offers **Open folder**.
- It follows the GUI-first rule: same dark palette and variables as `.screens-editor`, real controls (segmented buttons, switches, slider), keyboard accessible, no raw JSON anywhere.

### 4.2 Screens tab (later, low priority)

Each card gets a **Pattern** dropdown (style) and its right-hand preview box shows a small live thumbnail instead of the plain label, with resolution and ratio beside it (`card_mockup.png`). Clicking the thumbnail jumps to that screen on the Test Patterns tab. If a thumbnail looks wrong at small size it falls back to the current plain label. Per JJ: no big time spent on this; it is its own PR at the end.

### 4.3 Info block rules (round-3 sizes)

Sizes below are for a 1080-px-tall canvas. The block scales with `canvasHeight / 1080` (clamped 0.4 to 4) times the **Size** slider (50 to 200 %), and shrinks further if the plate would cover more than 80 % of the width or height (the UI says "Info block shrunk to fit").

| Line | Shown when | Font | Size | Gap above |
|---|---|---|---|---|
| Project name (upper case, accent colour) | Project on | SemiBold | 46 | 0 |
| **Screen ID** (white) | Screen ID on | ExtraBold | **104** | 14 |
| Display name | Name on and not blank | Medium | 50 | 26 |
| Resolution, e.g. `2688 × 1152 px` | Resolution on | Medium | 46 | 34 |
| Count, e.g. `Panels: 14 × 6 (192 × 192 px)` or `Squares: 16 × 9 = 144 (120 px)` | Count on | Medium | 46 | 20 |
| Ratio, e.g. `Ratio: 2.33 : 1` (decimal, two places) | Ratio on | Medium | 46 | 20 |
| Blend summary (blended only), e.g. `2 projectors · 1920 × 1080 · overlap 200 px` | Count on | Medium | 46 | 20 |
| `Generated 2026-12-15 · LED` (grey) | Generated on | Regular | 30 | 32 |

Plate: padding 48 px top and bottom, 76 px left and right, corner radius 26, 4 px outline in the style's accent (gold for LED colour, red for the other three), fill near-black at 87 % opacity, centred on the canvas. A switched-off line and its gap simply disappear. If every line is off, no plate is drawn. These values are constants in the renderer, so tuning the look later is a one-file change.

---

## 5. Data model and `show_config.json` changes

All new keys are **optional**. Missing key = default, silently. Schema stays `2`.

### 5.1 Per screen

| Key | Type | Default when missing | Meaning |
|---|---|---|---|
| `screen_type` | `"led"` \| `"projection"` \| `"display"` | `"display"` | What the screen physically is. Picks the default pattern style. |
| `panel_resolution` | `"WxH"` | `"192x192"` (LED only) | Pixels per LED panel. Panel count is **derived**: `ceil(width / panelW)` by `ceil(height / panelH)`. |
| `blend` | object | none | Blended projection layout (below). Only valid on a screen with style `projection_blend`. |
| `test_pattern` | object | none | `{ "style": …, "overrides": {…} }`. Style default: `led` → `led_color`, `projection` or `display` → `projection`. |

`blend`:
```json
"blend": { "displays": { "cols": 2, "rows": 1 }, "display_resolution": "1920x1080", "overlap": { "x": 200, "y": 0 } }
```
The canvas is derived: `width = cols·dw − (cols−1)·overlapX`, same for height. For the example, 2·1920 − 200 = **3640** × 1080. The screen's own `resolution` must equal that canvas. The editor has a **Set resolution from blend layout** button so you never type it.

### 5.2 Show-wide defaults (top level, optional)

```json
"test_patterns": {
  "info":   { "project_name": true, "screen_id": true, "display_name": true, "resolution": true,
              "count": true, "ratio": true, "generated": true, "size_percent": 100 },
  "layers": { "panel_labels": true, "edge_labels": true, "circles": true, "diagonals": true,
              "crosshair": true, "grid": true },
  "projection": { "square_px": 120 },
  "led_gray":   { "panel_color_1": "#9c9c9c", "panel_color_2": "#525252", "grid_color": "#d62828",
                  "text_color": "#ffffff", "crosshair_color": "#ffffff",
                  "grid_line_px": 3, "crosshair_px": 4, "crosshair_length_px": null },
  "reference_in_spec": false
}
```
`crosshair_length_px: null` means full width/height (as in the approved mockups); a number draws a short "+" like the C4D rig. A screen's `test_pattern.overrides` has the same shape and replaces values group by group. **Python merges (defaults ← show ← screen) and returns the fully resolved settings**, so the renderer never merges anything itself.

### 5.3 Examples

Old show, unchanged and still valid:
```json
{ "id": "SCR01", "name": "HouseLeft", "resolution": "1920x1080" }
```
LED gray wall with one override:
```json
{ "id": "SCR01", "name": "HouseLeft", "resolution": "2688x1152",
  "screen_type": "led", "panel_resolution": "192x192",
  "test_pattern": { "style": "led_gray", "overrides": { "info": { "display_name": false } } } }
```
Blended canvas:
```json
{ "id": "SCR03", "name": "CenterBlend", "resolution": "3640x1080", "screen_type": "projection",
  "blend": { "displays": { "cols": 2, "rows": 1 }, "display_resolution": "1920x1080", "overlap": { "x": 200, "y": 0 } },
  "test_pattern": { "style": "projection_blend" } }
```

### 5.4 Compatibility rules
- **Load is permissive** (like `_build_show_config` today): a missing key uses its default with no note. A present-but-unrecognised value falls back to the default and adds **one** plain note, e.g. `screens[1].screen_type "ledd" was not recognised; using display.`
- **Save is strict**: invalid values are refused with the messages in 7.2. Same split as resolution today.
- **Unknown keys are preserved** on save. Hand edits survive.
- New Python fields: `ScreenConfig.screen_type`, `.panel_resolution`, `.blend`, `.test_pattern`; `ShowConfig.test_patterns`. `ScreenDraft` / `ShowConfigData` in `api.ts` get the same optional fields.
- A show saved by a newer build and opened by an older build loads normally; the extra keys are ignored and kept.

---

## 6. Renderer module (frontend)

### 6.1 Rules
- Lives in its own folder, **`frontend/src/test-patterns/`**. **No imports from anywhere outside the folder**, no React, no Tauri, no `fetch`. Only plain data in, pixels out. An ESLint `no-restricted-imports` rule enforces this, so the folder can be lifted into a stand-alone web page later.
- One drawing function serves the live preview, the thumbnails and the full-size export. Same code, so they cannot drift apart.
- Needs only `CanvasRenderingContext2D` / `OffscreenCanvas` (present in WebView2).

### 6.2 Layout
```
frontend/src/test-patterns/
  README.md          the "no outside imports" rule and how to use it from a plain web page
  types.ts           PatternSettings, ResolvedInfoLine, Limits (plain data, no logic)
  limits.ts          MAX_SIDE = 16384, MAX_PIXELS = 268_435_456, WARN_PIXELS = 100_000_000
  geometry.ts        pure maths: panel grid, square grid, partial edges, blend zones, circles, diagonals, label cells
  palette.ts         LED colour panel palette (neighbours never match) and accent colours per style
  infoBlock.ts       plate layout from section 4.3; text measuring is passed in, so it is testable
  styles/ledColor.ts  styles/ledGray.ts  styles/projection.ts  styles/projectionBlend.ts
  draw.ts            drawPattern(ctx, settings, options)
  render.ts          renderPreview, renderPngBlob, settingsKey
  fonts.ts           loads the bundled font, falls back to sans-serif
  render.worker.ts   runs renderPngBlob off the UI thread
  *.test.ts          vitest
```

### 6.3 API (the only things other code may call)
```ts
// types.ts: everything the renderer needs, already resolved by Python
interface PatternSettings {
  style: 'led_color' | 'led_gray' | 'projection' | 'projection_blend'
  width: number; height: number
  panel?: { w: number; h: number }             // LED
  squarePx?: number                             // projection
  blend?: { cols: number; rows: number; displayW: number; displayH: number; overlapX: number; overlapY: number }
  info: { enabled: Record<InfoKey, boolean>; sizePercent: number; lines: Record<InfoKey, string> } // text from Python
  layers: { panelLabels: boolean; edgeLabels: boolean; circles: boolean; diagonals: boolean; crosshair: boolean; grid: boolean }
  colors: { /* led_gray colours, line widths, crosshair length */ }
}

drawPattern(ctx: Ctx2D, s: PatternSettings, o?: { scale?: number; region?: Rect }): void
renderPreview(canvas: HTMLCanvasElement | OffscreenCanvas, s: PatternSettings, maxW: number, maxH: number): void
renderPngBlob(s: PatternSettings): Promise<Blob>        // refuses above limits with a LimitError
settingsKey(s: PatternSettings): string                  // stable hash, used to cache previews and thumbnails
derive(s: PatternSettings): Derived                      // counts, partials, blend zones (used for the runtime cross-check)
```

### 6.4 Drawing rules (so the PNG is pixel-exact for the media server)
- The export canvas is exactly `width × height` device-independent pixels (`OffscreenCanvas`, never tied to the screen's DPI scaling).
- Panel borders, grid lines and the crosshair sit on whole-pixel positions (half-pixel offset for odd line widths). Circles and diagonals are anti-aliased.
- `imageSmoothingEnabled = false` for anything copied; no resampling of the finished canvas on export.
- Opaque output: black or style background drawn first, then PNG written as 8-bit sRGB with no embedded colour profile.
- Panel labels use `C<col>·R<row>`, padded to the digit count of the largest column and row (C01…C14, R1…R6; C001 for 100+ columns). Projection edge labels are columns `1..n` top and bottom and rows `A..` left and right (`AA` after `Z`).
- Corner circles have radius = height / 4 on projection and 1.5 panels on LED, as in the mockups; centre circle radius = height / 2, inner ring half of that.
- The blend band is drawn from `(i+1)·(displayW − overlapX)` for `overlapX` px per seam; where horizontal and vertical seams cross, the corner is tinted twice so it reads darker. Projector labels run left to right, top to bottom (P1…Pn) and show their pixel range.

---

## 7. Backend (Python owns the rules)

New module **`modules/test_patterns.py`** holds every rule. New router **`backend/routes/test_patterns.py`** (included in `backend/main.py` under `/api`) is thin and calls it. Pattern field rules are also added to `screen_issues()`, so the existing live Screens validation reports them.

### 7.1 Endpoints

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/test-patterns/check` | Live check, no disk writes. Body: `{ show_name, screens, test_patterns }` (the editor's current, possibly unsaved values). Returns issues plus, per screen: canvas size, effective settings, derived counts, the ready-to-draw text lines, the file name it would get, and `render: "ok" \| "warn_large" \| "too_large"`. The GUI debounces this at 300 ms like `/screens/validate`. |
| POST | `/api/test-patterns/plan` | Start an export. Body: `{ path, show_name, screens, test_patterns, screen_ids, on_exists }`. Re-validates everything, checks the target folder and which files already exist, stores a **plan** in memory and returns `{ plan_id, folder, items[] }` (each item: screen id, size, final file name, `exists`, `action`). `on_exists` is `"ask"` (default), `"version"`, `"replace"` or `"skip"`. With `"ask"` and any existing file, nothing is writable yet and the reply lists the files that need a decision. |
| PUT | `/api/test-patterns/plan/{plan_id}/items/{index}` | Upload the finished PNG as the raw request body (`Content-Type: image/png`). Python checks it against the plan and writes it. Returns `{ file, bytes, replaced_to }`. Raw body, not multipart, so no new package (`python-multipart`) is needed. |

Folder to open after export: the existing "Open folder" behaviour with the `folder` value from the plan. The plan store copies `scan_store.py`: in memory, unguessable ids (uuid4), expires after 15 minutes, at most 4 plans, bound to one show path.

### 7.2 Validation rules and messages (all plain English, no tracebacks)

| Rule | Message |
|---|---|
| `screen_type` not led/projection/display | `Screen type has to be LED, Projection or Display.` |
| `panel_resolution` not `WxH`, or a side < 1 | `Panel size 0x192 isn't valid. Use two whole numbers like 192x192.` |
| Panel bigger than the screen | `SCR01 is 2688 px wide but its panels are 4000 px wide.` |
| More than 20,000 panels | `That would be 40,000 panels. Check the panel size.` |
| Not a whole number of panels | Warning only: `2690 isn't a multiple of 192. The last column is 2 px wide.` The partial panel is drawn cut off. |
| Style needs a type (blend needs `blend`) | `Blended projection needs a blend layout for SCR03.` |
| Blend layout invalid (cols/rows outside 1 to 16, total displays > 64, overlap < 0 or ≥ display size) | `Overlap has to be smaller than the display (1920 px).` |
| Blend canvas smaller than the screen resolution | `The blend layout makes a 3640x1080 canvas, which can't cover SCR03 at 3840x1080. Add projectors or reduce the overlap.` |
| Blend canvas larger than the screen resolution (overscan) | Allowed. Warning only: `Blend raster is 8800 x 1080, centered on 8640 x 1080 (80 px overscan per side).` The projector layout is centered on the screen. |
| Square size outside 40 to 480 px | `Square size has to be from 40 to 480 px.` |
| Info size outside 50 to 200 % | `Info block size has to be from 50 to 200 %.` |
| Colour not `#RRGGBB` | `Colour '#12' isn't valid. Use six digits like #D62828.` |
| Line thickness outside 1 to 64 px, crosshair length < 1 | `Line thickness has to be from 1 to 64 px.` |
| Canvas over limits (export only, not a save error) | `SCR05 is 20000 x 4000 px. One test pattern can be at most 16384 px on a side and 268 million pixels in total. Large-canvas export isn't available yet.` |
| Canvas over 100 MP | Warning: `SCR07 is 66 megapixels. Exporting will take a while and the file will be large.` |
| Resolution missing on the screen | `SCR02 has no resolution yet, so a pattern can't be made.` |

Errors in pattern fields block **Save** the same way other screen errors do (Save disabled with a summary). "Too large" never blocks saving; it only blocks that screen's export.

### 7.3 Naming, folder and overwrite behaviour

- **Folder:** `<show>\Media\_REFERENCE\TestPatterns\`. Created on the first export only (never at show setup, so existing shows are untouched). It is inside a managed folder, so intake, stale-folder detection and the dashboard ignore it.
- **File name:** `{ScreenID}_{ShowName}_TestPattern_{W}x{H}.png`, e.g. `SCR01_DemoShowTemplate_TestPattern_2688x1152.png`. Built only from values that already pass `FILENAME_SAFE`, plus digits.
- **Never silently overwrite.** If the file exists, the plan reports it and the GUI asks once for all affected screens:
  - **Keep both** → new file gets the next free version: `..._2688x1152_v02.png`, `_v03`… (up to 99).
  - **Replace** → the old file is moved to `TestPatterns\_replaced\SCR01_..._2688x1152_20261215-141530.png` first, then the new one is written. Nothing is deleted.
  - **Skip** → leave the file alone.
  - **Cancel** → nothing is written.
- A file is written only after the upload passes the checks in 7.4. It is written to a `.smit-part` temp file in the same folder and swapped in with `os.replace` (same approach as `fsutil.atomic_write_text`), so a crash or full disk never leaves a half-written PNG under a real name. Stray `.smit-part` files are cleaned on the next export.
- Total path length is checked (limit 240 characters, to stay under Windows' 260): `That file name would make the path too long for Windows. Use a shorter show folder or screen id.`

### 7.4 Upload checks (no image library needed)
Python reads the PNG header with the standard library and refuses the file unless all of these hold:
- starts with the PNG signature, first chunk is a valid IHDR, and it ends with an IEND chunk;
- width and height **equal the planned canvas size** (`The image sent is 2688 x 1000 but SCR01 should be 2688 x 1152. Nothing was saved.`);
- 8-bit, no interlacing, colour type RGB or RGBA;
- body size is within the cap (streamed and counted, never loaded whole into memory; cap 512 MB);
- the plan exists, has not expired, and this item has not already been written.

Every refusal says "Nothing was saved." and logs the reason to `smit.log` under logger `smit.testpatterns`.

---

## 8. Security

- **Path traversal:** the client never sends a file name or sub-path. The server builds the name from validated parts and the folder from the show path it was given. It resolves the final path and refuses anything that is not inside `<show>\Media\_REFERENCE\TestPatterns` (this also catches a junction or symlink pointing elsewhere): `That folder points outside the show. Nothing was saved.`
- **Show path:** same `_resolve_show_root` checks as other routes, plus the folder must contain `show_config.json`.
- **Sizes:** body cap, header check, pixel caps, panel and display count caps, plan caps (200 items, 4 plans). Prevents a bad or huge request from filling the disk or memory.
- **Auth:** all three endpoints sit behind the existing `X-SMIT-Token` check. Plan ids are uuid4 and short-lived.
- **No secrets, no network:** nothing is sent anywhere. No new dependencies means nothing new to scan; OSV-Scanner still runs on the lock files in CI.
- **Hex colours** are validated strictly (no CSS strings reach the canvas).
- The font file is a bundled asset, never loaded from a URL.

---

## 9. Performance and limits

- **Preview:** drawn at preview size only (never the full canvas). Re-draw is debounced 120 ms after the last change and cached by `settingsKey`, so unchanged screens are never redrawn. The backend check is debounced 300 ms and the preview keeps the last good text lines while waiting; toggling an info line is instant because its text is already known.
- **Thumbnails (phase 4):** drawn one at a time during idle time, only for cards on screen, from the same cache.
- **Export:** runs in a Web Worker on an `OffscreenCanvas`, one screen at a time, with progress ("Exporting 3 of 8"). The UI stays responsive. Typical 2688 × 1152 takes well under a second. Rough upper bound for the largest allowed canvas is some seconds of PNG encoding and about 1 GB of memory, which is why the single-canvas limit is firm.
- **Limits:** 16384 px per side and 268,435,456 pixels (16384²) per canvas; a warning above 100 MP. Python is the source of these numbers (`render` field in the check reply); `limits.ts` repeats them as a safety stop.
- **Runtime cross-check:** before uploading, the app compares `derive(settings)` from the renderer with the numbers Python sent. A mismatch cancels that export with `The pattern drawing and the rules disagree for SCR01. Nothing was saved. Details are in the log.` (this should never happen; the shared fixtures in section 11 are there to keep it that way).
- **Optional later phase — tiled export of bigger canvases.** The renderer can draw any rectangle of the pattern (`region`). The app would render full-width bands (e.g. 64 rows), send each band's raw pixels to Python, and Python would assemble the PNG with the standard library (`zlib` + `struct`), still with no new dependency. This removes the canvas limit entirely (up to the app's existing 32768 px resolution cap). Only worth building if your canvases pass 16384 px; see question 7.

---

## 10. Using the PNGs as screen templates in the delivery spec

**How the spec sheet works today.** `modules/spec_generator.py` fills `templates/spec_template.docx`. The screen table has four columns (Screen, Name, Resolution, Notes). Notes stays blank unless per-screen video or audio values differ (`_notes_for_screen`). The paragraph under the table defaults to "See attached screen diagram … and template files for each screen's exact pixel dimensions". There is no image or file column. `spec-sheet-accuracy.md` requires that cells only state values the config holds.

**Recommendation (opt-in, no change unless switched on).**
1. **Default: no change.** Delivery specs generate exactly as today. The exported PNGs are simply the "template files" that sentence already mentions; you attach them when you send the spec.
2. **Opt-in setting** `test_patterns.reference_in_spec` (a switch on the Test Patterns tab, default off). When on, a screen's Notes cell gets `Template: SCR01_DemoShowTemplate_TestPattern_2688x1152.png`, added to any existing notes, **only if that file exists** in `TestPatterns` (newest version). Screens without a file are unchanged. This needs a small edit to `spec-sheet-accuracy.md` ("Notes stays blank when every screen matches" gets an exception for this switch) and tests in `test_spec_generator.py`.
3. **Later, optional:** an **Export vendor pack** button that zips the current PNGs into `<ShowName>_TestPatterns.zip` in the show folder (standard-library `zipfile`), ready to attach to the spec email.
4. **Not recommended now:** embedding picture thumbnails in the Word table. It means redesigning the Word template and the accuracy rules for little gain over the file name.

---

## 11. Test plan

Conformance fixtures: one file, `docs/specs/fixtures/test_pattern_cases.json`, lists settings and the expected derived values (panel counts, partials, blend zones, canvas size, label text, file name). **Both** vitest and pytest read it. That is how the two small implementations of the same arithmetic stay identical.

**vitest** (`frontend/src/test-patterns/*.test.ts`, runs in the existing node environment, no canvas library):
- `geometry`: 14×6 panels at 192 px; partial last column; 120 px squares with a 40 px partial column on 3640 wide; blend zones for 2×1, 3×1, 2×2 with overlap 0 and 200 px; circle and diagonal endpoints; label padding (C01 / C001); `A..Z, AA` row letters.
- `palette`: no two neighbouring LED panels share a colour (checked on 40×20).
- `infoBlock`: layout with a fake fixed-width text measurer; no line overlaps another; a disabled line removes its gap; all-off draws no plate; shrink-to-fit kicks in on small canvases; ID is 104 px tall at 1080.
- `draw`: a recording fake context checks the draw-call list for each style (e.g. gray style draws 84 panel rects; crosshair absent when the layer is off; blend band at x 1720 to 1920). The call list is hashed so accidental look changes fail a test.
- `limits`: 16384 and 268,435,456 boundaries, `LimitError` message, `settingsKey` stable and changes on any field.
- ESLint rule test: importing from outside the folder fails lint.

**pytest** (`scripts/test_test_patterns.py`, registered in `scripts/run-tests.ps1`):
- Defaults and merging: show defaults ← screen overrides; unknown keys survive a load/save round trip.
- **Backward compatibility:** a config with none of the new keys loads with **no** `load_notes` and saves byte-for-byte equal in the screens section; schema stays 2; an older-style config with a blank screen name still only gets the existing warning.
- Validation: every row of 7.2, including boundaries (square 39/40/480/481, size 49/50/200/201, overlap = display size, panel 0).
- Derived values and file names against the shared fixtures.
- **Path safety:** screen ids and show names with `..`, slashes, drive letters, NUL, trailing dots; `CON`/`NUL` ids; a junction/symlink in `TestPatterns` pointing outside; read-only folder; path over 240 chars; show root without `show_config.json`.
- **Overwrite:** ask / keep both (v02, v03, …, v99 limit) / replace (old moved to `_replaced`, nothing lost) / skip / cancel; two exports racing for the same name.
- **Upload failure paths:** not a PNG; truncated file; wrong size; 16-bit or interlaced PNG; body over the cap; plan expired or unknown; item uploaded twice; disk full or `os.replace` denied (monkeypatched) leaves no partial file and keeps the old one; temp-file clean-up.
- API smoke with the real FastAPI app: token required, all three endpoints, plain-English `detail` strings, no traceback text in any response.
- Spec generator (phase 5): switch off = identical document to today; switch on = Notes line only for existing files.

**Manual on the Windows/Pixera machine** (a short checklist I will walk you through, one step at a time):
1. Export the three example screens; confirm the names and sizes in Explorer.
2. Export again: the dialog appears; try Keep both, Replace (check `_replaced`), Skip.
3. Import the PNGs into Pixera at 1:1; confirm the edge pixels, panel borders and the 200 px blend band land where expected on the output.
4. Open an old show: no new banners, nothing changed.

---

## 12. Phasing (small PRs, each reviewable and testable on its own)

All work happens on feature branches via PR. PR 1 changes `modules/config.py`, which PR #9 also touched heavily, so **PR #9 should merge first**.

| PR | Contents | You can test |
|---|---|---|
| **1. Data model and rules** | New optional keys; `screen_issues` rules; `modules/test_patterns.py` (merge, derive, naming, limits); `POST /test-patterns/check`; shared fixtures; pytest incl. back-compat. No visible UI. | Run the test script; open your existing shows: nothing changes. |
| **2. Renderer and export** | `frontend/src/test-patterns/` with all four styles, vitest, worker, bundled font + licence notice; `plan` and upload endpoints; overwrite handling; a minimal **Export test patterns** button on the Screens tab with default settings. Refuses over-limit canvases. | Export real PNGs for your shows and load them into Pixera. |
| **3. Test Patterns tab** | The full tab: style picker, screen type, panel size, blend layout (with "set resolution"), info toggles and size slider, layers, colours, live preview, per-screen export, overwrite dialog, export banner. | The real workflow, end to end. |
| **4. Card thumbnails** (low priority) | Pattern dropdown on Screens cards; live thumbnail in the preview box; click jumps to the tab. | Look at the cards. Drop it if it looks cramped. |
| **5. Optional extras** | Spec-sheet `Template:` note switch; vendor zip; tiled large-canvas export. Each can be its own PR or skipped. | Generate a spec with the switch on. |

Rough size: PR 1 small, PR 2 large, PR 3 large, PR 4 small, PR 5 small each. Docs (`DEVELOPMENT.md` endpoint table, `CHANGELOG.md`, `PROGRESS.md`) are updated in each PR. The approved mockups are copied to `docs/specs/test-patterns/` in PR 1.

---

## 13. Dependencies

**No new runtime dependencies**, npm or pip. Everything stays on the current exact pins (React 19.2.7, Vite 8.4.3, vitest 5.1.2, TypeScript 6.0.3, FastAPI 0.168.0, Pydantic 2.14.4, python-docx 1.2.0). `requirements-lock.txt` and `package-lock.json` should not change.

Only new asset: **one font file** so patterns look identical on every machine (including servers without Segoe UI and a future web page). I recommend **Inter** (SIL Open Font License, which allows bundling), added as a static file in the frontend assets and credited in `THIRD-PARTY-NOTICES.txt`. The mockups were drawn with Inter. The app's own UI font (Segoe UI) cannot be bundled. If the file fails to load, the renderer falls back to the system sans-serif and the export still works.

---

## 14. Open questions for JJ

1. **Folder:** save patterns in `Media\_REFERENCE\TestPatterns\` (my pick: the tool already ignores it and it is inside your Media folder for Pixera), or in a new `TestPatterns` folder next to the show file?
2. **Existing file:** is "ask each time: Keep both / Replace / Skip" right? Replace moves the old file to a `_replaced` folder instead of deleting it. Do you want that safety net, or a plain overwrite after confirmation?
3. **Delivery spec:** keep it unchanged by default (my pick) and add the opt-in `Template: <file>` note later? Do you also want the one-click vendor zip?
4. **Display names with spaces:** the tool refuses spaces in display names today (`Center Blend` fails; `CenterBlend` is fine), and the mockup used a space. Keep the rule and write `CenterBlend`, or allow spaces in display names? (Filenames only use the Screen ID, so either works for patterns.)
5. **Blended screens:** one canvas PNG only (as you described). Do you ever also want each projector's slice (P1 and P2 as separate 1920×1080 files)? I left it out of v1.
6. **Font:** OK to bundle Inter (free, open licence) so the patterns look identical everywhere?
7. **Biggest canvas:** what is the largest single pattern you expect (e.g. 15360×4320)? Anything up to 16384 px wide is covered. If you might go past that, I will schedule the tiled export; if not, a clear "too large" message is enough.
8. **LED panels that are not square** (for example 128×256): the data model already allows `WxH` panels. Do you want that exposed in the UI from the start (my pick) or square-only?
9. **Gray style crosshair:** the approved mockup has the white crosshair running across the whole screen, while your C4D rig draws a small "+" (size 50). Default to full-span (my pick, as approved) with a "Crosshair length" option for the small one?

*Not asked, decided:* PNGs have no transparency and no colour profile (sRGB 8-bit), dates are written as 2026-12-15, ratios are decimals, panel labels are `C01·R1`, and the info block uses your round-3 sizing. Tell me if any of those is wrong.

---

## 15. JJ's answers (Dec 15, 2026, 2:59 PM ET)

1. **Folder:** `Media\_REFERENCE\TestPatterns\` (as recommended).
2. **Existing file:** plain overwrite after a confirmation prompt. No `_replaced` folder.
3. **Delivery spec:** unchanged. No `Template:` note and no vendor zip for now.
4. **Display names with spaces:** allowed. Checked on main 7480d41: the display name is only written into the spec sheet (`spec_generator.py`) and drawn on the pattern. It is never used in a filename, folder or routing token, so it can't affect media playback on a server. Screen IDs keep the strict `FILENAME_SAFE` rule because they go into filenames and folders. New display-name rule (PR 1): letters, digits, spaces, `-`, `_`, `.`, `(`, `)`, `&`, max 64 chars, no leading or trailing spaces, no double spaces; still refuse `\ / : * ? " < > |` and control characters. Update `screen_issues()` and its tests to match.
5. **Blended:** one canvas PNG only. Keep per-projector slices possible for a later version.
6. **Font:** bundle Inter (OFL), with the licence file in the repo.
7. **Biggest canvas:** JJ's largest so far is 8640×1080. Over 16384 px per side, or over 268 MP, shows a clear "too large" message. No tiled export.
8. **Panels:** expose W×H pixels per panel (non-square) in the UI from the start.
9. **Gray crosshair:** full-span by default (the "Crosshair length" option is optional and low priority).

**Build status:** spec approved. Don't start building until JJ says go. He's running a big render on the Workstation tonight (Dec 15) and will check in on the morning of Dec 16.

---

## 16. Spec additions (Dec 17, 2026)

### 16.1 Solid-color horizontal alignment line (requested by JJ, Dec 17, 2026)
- **Use case:** Projection mapping on architectural facades (e.g., leveling projectors across the front of a mansion) where the projectionist needs a bold, solid-color horizontal reference line running edge-to-edge across the entire pattern.
- **Availability:** Optional layer available across all four pattern styles (`led_color`, `led_gray`, `projection`, `projection_blend`), **off by default**. Configurable both in show-wide defaults (`test_patterns.horizontal_line`) and per-screen overrides (`test_pattern.overrides.horizontal_line`).
- **Data model:**
  ```json
  "horizontal_line": {
    "enabled": false,
    "color": "#00ff00",
    "thickness_px": 4,
    "y_percent": 50
  }
  ```
- **Controls (Test Patterns tab):**
  - Toggle switch: **Horizontal line** (off by default)
  - **Color** picker (`#RRGGBB`, default `#00ff00` high-visibility green)
  - **Thickness (px)** number input / slider (`1` px up to canvas height, default `4` px)
  - **Vertical position (%)** slider / input (`0`–`100%`, default `50%` = vertical center) so the line can be centered or shifted to match an architectural reference edge
- **Drawing & validation rules:**
  - Spans full canvas width (`x = 0` to `width`) as a crisp, un-antialiased solid rectangle centered on the target Y pixel (`y = round((y_percent / 100) * (height - thickness_px))`, clamped to `[0, height - thickness_px]`).
  - Drawn above the grid, circles, diagonals, and blend zones, and underneath the info block plate (if enabled) so labels stay legible.
  - Python (`modules/test_patterns.py`) validates `enabled` (bool), `color` (`#RRGGBB`), `thickness_px` (int `1..canvas_height`), and `y_percent` (number `0..100`).
  - Included in PR 1 (data model & validation), PR 2 (renderer), and PR 3 (UI controls).

### 16.2 Horizontal line layering & master Info Block toggle (Dec 18, 2026)
- **Horizontal line above/below info block:** Add boolean `"above_info_block": false` to `horizontal_line` (`false` = drawn underneath the info block plate; `true` = drawn on top of the info block plate so the alignment line runs completely uninterrupted edge-to-edge even through the center). Exposed as a clear toggle/segmented control ("Below info block" / "On top of info block") in the Horizontal line controls.
- **Master Info Block toggle:** Add boolean `"enabled": true` to `test_patterns.info` (and per-screen `test_pattern.overrides.info`). When `false`, the entire info block plate and all its text lines are omitted from the rendered pattern without losing the user's individual line checkboxes. Exposed as a master switch at the top of the Info Block group in the Test Patterns tab.
