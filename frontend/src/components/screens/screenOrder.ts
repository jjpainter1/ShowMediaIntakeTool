export type RowRect = {
  top: number
  bottom: number
}

export function moveScreen<T>(items: readonly T[], from: number, to: number): T[] {
  if (
    from === to ||
    from < 0 ||
    to < 0 ||
    from >= items.length ||
    to >= items.length
  ) {
    return items.slice()
  }
  const next = items.slice()
  const [item] = next.splice(from, 1)
  next.splice(to, 0, item)
  return next
}

/** Where a dragged row should land, given pointer Y and the current row boxes. */
export function dropIndex(pointerY: number, rects: readonly RowRect[], fromIndex: number): number {
  if (rects.length === 0) {
    return 0
  }
  let insertAt = 0
  for (let index = 0; index < rects.length; index += 1) {
    const mid = (rects[index].top + rects[index].bottom) / 2
    if (pointerY > mid) {
      insertAt = index + 1
    }
  }
  const destination = insertAt > fromIndex ? insertAt - 1 : insertAt
  return Math.max(0, Math.min(destination, rects.length - 1))
}

export function indexAfterAltArrow(
  key: string,
  altKey: boolean,
  index: number,
  length: number,
): number | null {
  if (!altKey || length < 2) {
    return null
  }
  if (key === 'ArrowUp' && index > 0) {
    return index - 1
  }
  if (key === 'ArrowDown' && index < length - 1) {
    return index + 1
  }
  return null
}
