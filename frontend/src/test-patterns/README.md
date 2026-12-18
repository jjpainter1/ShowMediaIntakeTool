# Test Pattern Renderer

Self-contained HTML5 Canvas renderer for Show Media Intake Tool test patterns.

## Isolation rule

Files in `frontend/src/test-patterns/` MUST NOT import from outside this folder:
- No React, no Tauri, no `fetch`, no app state or `src/lib/` imports.
- Only plain data in, pixels out (`CanvasRenderingContext2D` / `OffscreenCanvas`).
- Enforced by ESLint `no-restricted-imports` in `frontend/eslint.config.js`.

This allows the folder to be lifted directly into a standalone web page or tool later.

## Public API

- `drawPattern(ctx, settings, options?)` — draws any of the four styles onto a 2D canvas context
- `renderPreview(canvas, settings, maxW, maxH)` — draws a scaled live preview
- `renderPngBlob(settings)` — renders a full-resolution PNG `Blob` (throws `LimitError` above limits)
- `settingsKey(settings)` — stable cache key for previews and thumbnails
- `derive(settings)` — pure geometry derivation (cross-checked against `docs/specs/fixtures/test_pattern_cases.json`)
- `loadPatternFonts()` — loads the bundled Inter variable font (falls back to `sans-serif`)
