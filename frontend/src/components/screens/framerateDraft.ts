/** A custom frame rate stays text until the field is left.

Number("29.") is 29, so converting on each keystroke deletes the decimal
point before 29.97 or 59.94 can be typed.
*/
export function parseFramerateDraft(
  raw: string,
): { ok: true; value: number | null } | { ok: false } {
  const trimmed = raw.trim()
  if (!trimmed) {
    return { ok: true, value: null }
  }
  if (!/^\d+(?:\.\d+)?$/.test(trimmed) && !/^\d+\.$/.test(trimmed)) {
    return { ok: false }
  }
  const value = Number(trimmed)
  if (!Number.isFinite(value) || value <= 0) {
    return { ok: false }
  }
  return { ok: true, value }
}

/** Same idea for whole-number fields such as audio sample rate and channels. */
export function parseWholeNumberDraft(
  raw: string,
): { ok: true; value: number | null } | { ok: false } {
  const trimmed = raw.trim()
  if (!trimmed) {
    return { ok: true, value: null }
  }
  if (!/^\d+$/.test(trimmed)) {
    return { ok: false }
  }
  const value = Number(trimmed)
  if (!Number.isSafeInteger(value) || value <= 0) {
    return { ok: false }
  }
  return { ok: true, value }
}
