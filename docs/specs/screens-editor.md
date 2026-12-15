# Screens editor

The Screens tab in Config is where an operator defines the outputs a show routes media to. This spec adds reordering, duplication, bulk add, a named delete, and a to-scale aspect card. It does not change intake, the delivery spec, or the `show_config.json` schema.

The GUI collects input and draws the result. The rules below live in `modules/screen_editor.py`. The React code calls `POST /api/shows/screens/next-token` and `POST /api/shows/screens/preview-range` instead of reimplementing them.

## What stays the same

- Screen order is the order of the `screens` array. There is no new `order` field and no other new key.
- An old config loads as it does today. Saving still goes through the existing Save Configuration button and `PUT /api/shows/config`, which validates with `validate_config` and writes schema version 2.
- Reordering, duplicating, bulk-adding, and deleting only change the in-memory `screens` array until that save. Other sections of the config are not rewritten by these actions.
- Empty `screens` remains valid, except the existing flat-intake check that already requires one screen.
- Unsaved-changes behavior stays the one Config already has: the "Unsaved changes" badge, Cancel asking before discard, and the same confirm when leaving the show. Those confirms stay `window.confirm`. New controls do not add another confirm style.
- `frontend/src/lib/configValidation.ts` already repeats screen id, name, and resolution checks. This work does not add more copies of those rules. Save still runs that existing check, then the backend runs `validate_config`.

## Layout

The screen table moves out of `ConfigView.tsx` into `frontend/src/components/screens/`. ConfigView only mounts the editor and keeps the screen-notes field.

Each screen is a card, not a denser spreadsheet row. The card has:

- A drag handle.
- Screen id, display name, and resolution (the same presets as today, plus custom text).
- When output specs are per screen, framerate, color space, and color range.
- A small stage with a rectangle in the screen's true aspect ratio, the pixel size, and the reduced ratio (3840×1080, 32:9).
- Move up, move down, Duplicate, and Delete.

The header has Add screen and Bulk add. With no screens, the list says to add one or a range such as SCR01–SCR12.

Colors for the new UI use variables on `.screens-editor`, taken from the existing dark palette (`#1a1a1a`, `#242424`, `#5aacda`, `#f08080`, `#e8d060`).

Drag-and-drop does not add a library. The list is one vertical column, so a pointer-down / pointer-move / pointer-up handler on the handle is enough. A kit such as `@dnd-kit` would own keyboard and hit-testing we can do in a few functions.

## Reorder

Dragging the handle moves that card. A line shows where it will land. Releasing the pointer reorders the array. Nothing else on the card changes.

Move up and Move down do the same reorder. They are real buttons, disabled on the first and last card. The handle also accepts Alt+Arrow Up and Alt+Arrow Down so the keyboard path is not only the buttons. Arrow keys inside a text field still edit the field.

The new order is what Save writes. A round trip must not sort the array or touch any other key.

## Duplicate

Duplicate copies that card's name, resolution, and per-screen specs, and inserts the copy directly under it. The new id comes from the backend.

`suggest_next_token(existing_ids, source_id)`:

- The source must be letters, digits, hyphens, and underscores, the same `FILENAME_SAFE` rule as a saved screen id.
- If it ends in digits, the next id keeps the prefix and the zero-padding, then increments until the id is free. SCR04 becomes SCR05. SCR04 with SCR05 already present becomes SCR06. SCR99 becomes SCR100. SCR004 becomes SCR005.
- If it does not end in digits, the suggestion is the id plus `2`, then `3`, and so on. MAIN becomes MAIN2.
- Comparison is case-insensitive (`casefold`). `scr05` already in the list blocks `SCR05`. Two ids that differ only by case are refused with "SCR04 and scr04 would share a folder on Windows. Rename one." An exact repeat still says it is a duplicate.
- The search stops after 10000 tries with a sentence the operator can act on.

Add screen uses the same call. The source is the last non-empty id, or `SCR00` when the list has none, so the first add suggests SCR01. The new card uses 1920x1080, the same default as the old Add Screen button. In per-screen mode it also copies the show's framerate, color space, and color range, as today.

If the request fails, no card is added. The tab shows the backend's sentence.

## Bulk add

Bulk add opens a themed modal.

| Field | Uniform specs | Per-screen specs |
| --- | --- | --- |
| Start and end | Required. Same prefix, end number not lower than the start. Example: SCR01 and SCR12. | Same. |
| Resolution | Written onto each new screen. Blank leaves resolution unset. `1920X1080` and `1920×1080` are accepted and stored as `1920x1080`. Each side has to be from 1 to 32768. | Same. |
| Frame rate | Shown from Expected Specs and not edited here. It is not copied onto the screen, because the schema stores one frame rate for the show. | Edited, and written to each new screen's `expected_specs.framerate`, with color space and color range copied from the show. |
| Codec defaults | Read-only chips of `expected_codecs`. Not stored on the screen. | Same. |

Preview asks the backend before anything is added. The preview lists every id in the range. An id that is already in the editor is marked skipped and is not added. The others show the resolution and the reduced ratio the backend computed. Changing any field clears the preview so a stale list cannot be applied.

Add N screens appends only the rows the backend did not skip. It does not save the file. Save Configuration does that, and the dirty badge comes on as soon as the list changes.

The range is capped at 200 ids. SCR05 through SCR05 is one screen. A backwards range, a mismatched prefix (`SCR01` and `LED12`, or `scr01` and `SCR12`), a missing number, or a bad resolution is a 400 whose `detail` is one plain sentence.

Codec ids in the preview must be text made of letters, digits, and underscores (the ids Expected Specs already stores, such as `prores_422_hq`). The preview echoes them so the operator can see what the new screens inherit. It does not change `expected_codecs`.

## Delete and undo

Delete opens the existing modal shell. The title is "Delete screen". The body names the id and, when it is set, the display name: `Delete SCR04 (HouseLeft)?` A screen with no id yet says so. Cancel is focused first. Escape and the backdrop close the modal. The confirm button is labeled with the id.

Confirming removes that card from the editor state only.

The last delete in this visit to Config can be undone from a banner on the Screens tab. Undo puts that same screen object back at its old index, clamped to the list. If that id is already in the list, undo does not insert a second copy and the banner says the id is already there. A newer delete replaces the one undo remembers. Leaving Config, or loading the show again, drops it. Undo is not written anywhere.

Switching to another Config tab does not unmount the editor, so the undo banner survives the tab change.

## Aspect card

The card is a small stage (128×72) with the screen rectangle fitted inside it, centered, at the true width:height. A 32:9 wall is a wide bar. A portrait resolution is a tall bar. The rectangle never shrinks below 8px on a side, so a very thin wall stays visible; the text beside it is still the real size and the reduced ratio.

The ratio is `width / gcd` by `height / gcd`. 3840×1080 is 32:9. 1920×1080 is 16:9. 0 or a half-typed value (`3840x`) draws an empty stage and the line "Aspect appears with a resolution like 1920x1080". That empty state is display, not a second validation message. Save still uses the existing checks.

The live card reduces the ratio in the browser so typing does not wait on the network. `reduce_aspect` in Python is the copy used by the bulk preview. Both are tested with the same sizes. The card does not decide whether a resolution can be saved.

This stage is the piece a later layout or test-pattern view can reuse. This change does not add that view.

## Requests

Both posts take the editor's current ids, not a show path, because unsaved rows count. Neither request writes a file.

`POST /api/shows/screens/next-token`

```json
{ "existing_ids": ["SCR01", "SCR04"], "source_id": "SCR04" }
```

```json
{ "token": "SCR05" }
```

`POST /api/shows/screens/preview-range`

```json
{
  "existing_ids": ["SCR03"],
  "start": "SCR01",
  "end": "SCR12",
  "resolution": "3840x1080",
  "framerate": 30,
  "codecs": ["prores_422_hq"]
}
```

```json
{
  "resolution": "3840x1080",
  "aspect": { "width": 32, "height": 9, "label": "32:9" },
  "framerate": 30,
  "codecs": ["prores_422_hq"],
  "create_count": 11,
  "skip_count": 1,
  "rows": [
    { "id": "SCR01", "exists": false, "skipped": false, "reason": "" },
    { "id": "SCR03", "exists": true, "skipped": true, "reason": "SCR03 is already in this show, so it will be left as it is." }
  ]
}
```

A refused call is HTTP 400 with a string `detail`. It is not 404, because the app treats 404 as an old backend. The sentence must not contain the words the GUI already treats as a leaked server error (`not found`, `bad gateway`, and the rest of that list in `describeApiError`).

Frame rate, when sent, is a number from 1 to 240, not a boolean. Null means the template has no frame rate. More than 200 ids is refused. The count in the sentence is the size the operator asked for.

## Logging

The route logger is `smit.screens`.

- A suggestion logs the source id, the suggested id, and how many ids were considered.
- A preview logs the start, the end, how many are new, and how many are skipped.
- A refusal logs the sentence at info, without a traceback.
- Anything else is logged with the traceback. The GUI gets `unexpected_error_message("suggesting the next screen id")` or `unexpected_error_message("previewing the screen range")`. The exception text stays in the log.

## Keyboard and focus

Every new button, field, and select has a visible `:focus-visible` ring using `--screen-focus`. Icon buttons have an accessible name that includes the screen id ("Move SCR04 up", "Duplicate SCR04", "Delete SCR04", "Drag to reorder SCR04").

The delete modal and the bulk modal move focus inside the dialog when they open. Escape closes them once: the dialog handles it, and the screens list does not listen for Escape unless a drag is in progress. Bulk add is a form: Enter runs Preview, and the Add button stays disabled until the preview matches the fields on screen. A click on the dimmed page closes Bulk add only when the form is still the default. After a field, a preview, or an error, the backdrop leaves the dialog open. Cancel and Escape still close it. The pointer has to go down and up on the backdrop itself; a drag that starts inside the dialog does not close it.

## Edge cases

- Each draft screen has a client-side `uid`. The card's React key is that uid, so typing the screen id does not remount the card or drop the cursor. The uid is not written to `show_config.json` and is not part of the unsaved-changes compare. Reorder, duplicate, bulk add, and undo keep it. A duplicate and each bulk-added row get a new uid.
- Dragging a card onto itself does not change the array. A cancelled pointer, a lost pointer capture, or Escape during the drag restores the order and does not move the card. Pointer capture is attempted inside try/catch. While the pointer is near the top or bottom of the window, the page scrolls a short step.
- Move up on the first card and move down on the last card do nothing.
- Duplicate or add while the request is in flight cannot fire a second time. Add and Duplicate apply their result to the latest list, not the list from the moment of the click.
- Screen ids are at most 64 characters. A longer id, including a 5000-digit one, is refused with "Screen ids can be at most 64 characters." before any integer conversion.
- Bulk add of a range whose ids all exist adds nothing and explains that.
- Undo after the id has been typed onto another card does not create a duplicate id. A case-only clash is the same refusal as a save.
- A resolution the save rule rejects (`1920X1080` in the card field, or `0x1080`) can still draw. `1920X1080` draws as 16:9. `0x1080` draws the empty stage. Bulk add canonicalizes a usable resolution before the row is stored, so the appended cards already use `1920x1080`. Each side has to be from 1 to 32768.
- A custom frame rate stays as typed until the field is left, so 29.97 and 59.94 can be entered. The value is checked on blur.
- `buildConfigPayload` still drops a blank name and, outside per-screen mode, drops `expected_specs`. It also drops `uid`. That was already true for any extra key on save.

## Tests

`scripts/test_screen_editor.py` covers the token rules, the range rules (including skip, backwards range, bad resolution, frame rate, codec ids, and the 200 cap), log lines, the plain 400 text, a hidden unexpected error, and a save that reorders screens while every other key stays put. An old file with no extra order key loads in the order it was written.

Vitest covers move up/down, the drop index math, which drag endings commit a move, the edge scroll step, a uid that stays put while an id is typed, undo (including a case-only clash), applying a preview that skips existing ids, the aspect reduction and the fitted box, case-insensitive duplicate detection, the saved payload dropping `uid`, custom frame-rate text, and rendered markup for the aspect card, the delete modal (the screen is named), and a skipped bulk-add row. A failed preview surfaces the backend sentence; a dead backend surfaces the existing unreachable sentence. The vitest environment is Node, so a real focus test is not run here. The uid is the card key, which is what keeps the input mounted.

## Windows / Tauri follow-up

This editor is exercised in a browser against the FastAPI backend. Still to confirm on a show machine: the Tauri webview's pointer capture while dragging, focus rings under the desktop shell, and that saving a reordered config from the packaged app reloads in that order.

## Fix round (Dec 15 GUI test)

- **Position and accent.** Each card shows its 1-based position. A stable accent color, picked from the screen's client uid, colors the card stripe and the aspect preview outline. It follows the screen when it moves.
- **Motion.** After any reorder the moved card flashes for about a second, and every card that changed place slides from its old position (FLIP, 220 ms). With prefers-reduced-motion the slide is skipped and the flash becomes a static outline.
- **Display name.** The placeholder is "Display name (optional)". A blank name is a warning from `screen_issues`: a dashed yellow outline and a note. It does not block saving.
- **Live validation.** `modules/config.py` `screen_issues()` holds the screen rules. `validate_config` raises its first error, and `POST /api/shows/screens/validate` returns all of them. ConfigView sends the payload's screens (trimmed ids, no uids) 300 ms after typing stops and keeps only the newest answer. Offending inputs get a red outline, a summary sits above Save, and Save is disabled while errors remain. Save asks once more before writing. If the check can't reach the backend, a note says so and Save still goes through the backend's own check.
- **Tab panel.** The Screens tab stays mounted for undo and drag state. `ConfigTabPanel` adds `display: none` inline, because `.config-screens { display: grid }` overrode the `hidden` attribute and the list showed under other tabs.
- **Frame rate cap.** `framerate_problem()` refuses anything outside 1 to 240 for show-level and per-screen specs, and bulk add uses the same check.

