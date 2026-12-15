/** Sort screens by Screen ID. Pure: the input list is not changed. */

export type SortDirection = 'asc' | 'desc'

// Natural order (SCR2 before SCR10) and case-insensitive (scr01 next to SCR01).
const collator = new Intl.Collator('en', { numeric: true, sensitivity: 'accent' })

function isBlank(id: string): boolean {
  return id.trim() === ''
}

/** Compare two screen ids. Blank ids always go last, in either direction. */
export function compareScreenIds(a: string, b: string, direction: SortDirection = 'asc'): number {
  const aBlank = isBlank(a)
  const bBlank = isBlank(b)
  if (aBlank || bBlank) {
    return aBlank === bBlank ? 0 : aBlank ? 1 : -1
  }
  const order = collator.compare(a.trim(), b.trim())
  return direction === 'desc' ? -order : order
}

/** A new list sorted by Screen ID. Ties and blank ids keep their current order. */
export function sortScreensById<T extends { id: string }>(
  screens: readonly T[],
  direction: SortDirection,
): T[] {
  return screens
    .map((screen, index) => ({ screen, index }))
    .sort((a, b) => {
      const order = compareScreenIds(a.screen.id, b.screen.id, direction)
      return order !== 0 ? order : a.index - b.index
    })
    .map((entry) => entry.screen)
}

/** True when sorting would not move any screen. */
export function isSortedById<T extends { id: string }>(
  screens: readonly T[],
  direction: SortDirection,
): boolean {
  const sorted = sortScreensById(screens, direction)
  return sorted.every((screen, index) => screen === screens[index])
}
