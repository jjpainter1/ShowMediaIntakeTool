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

export type DragEndReason = 'up' | 'cancel' | 'lostcapture' | 'escape'

/** Only a pointer-up commits the move. Cancel, lost capture, and Escape put the list back. */
export function dragCommitsMove(reason: DragEndReason): boolean {
  return reason === 'up'
}

const DRAG_SCROLL_EDGE = 48
const DRAG_SCROLL_STEP = 16

/** Pixels to scroll while a drag is near the top or bottom of the viewport. */
export function dragScrollDelta(
  clientY: number,
  viewHeight: number,
  edge = DRAG_SCROLL_EDGE,
  step = DRAG_SCROLL_STEP,
): number {
  if (viewHeight <= edge * 2 || clientY < 0 || clientY > viewHeight) {
    return 0
  }
  if (clientY < edge) {
    return -step
  }
  if (clientY > viewHeight - edge) {
    return step
  }
  return 0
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
