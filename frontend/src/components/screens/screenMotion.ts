import { useLayoutEffect, useRef, type RefObject } from 'react'

/** Muted accents that read on the dark theme without shouting.

No red, pink, or yellow: the app uses red for errors (duplicate ids) and yellow
for notes, so a card accent must never look like either state.
*/
export const SCREEN_ACCENTS = [
  '#4f9dde', // blue
  '#d9894a', // orange
  '#5fb37c', // green
  '#b77fd6', // purple
  '#7040d8', // indigo
  '#4fb8b0', // teal
  '#a6d8f0', // ice blue
  '#8d9be0', // periwinkle
] as const

/** A stable accent per screen. It follows the screen when it moves. */
export function screenAccent(uid: string | undefined, index: number): string {
  if (!uid) {
    return SCREEN_ACCENTS[index % SCREEN_ACCENTS.length]
  }
  let hash = 2166136261
  for (let i = 0; i < uid.length; i += 1) {
    hash ^= uid.charCodeAt(i)
    hash = Math.imul(hash, 16777619)
  }
  return SCREEN_ACCENTS[(hash >>> 0) % SCREEN_ACCENTS.length]
}

/** How far each card has to start from to slide into its new place. */
export function flipOffsets(
  before: ReadonlyMap<string, number>,
  after: ReadonlyMap<string, number>,
): Map<string, number> {
  const offsets = new Map<string, number>()
  for (const [uid, top] of after) {
    const previous = before.get(uid)
    if (previous === undefined) {
      continue
    }
    const delta = previous - top
    if (Math.abs(delta) >= 1) {
      offsets.set(uid, delta)
    }
  }
  return offsets
}

export function prefersReducedMotion(): boolean {
  return (
    typeof window !== 'undefined' &&
    typeof window.matchMedia === 'function' &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches
  )
}

export const FLIP_DURATION_MS = 220

function measure(list: HTMLElement): Map<string, number> {
  const tops = new Map<string, number>()
  list.querySelectorAll<HTMLElement>('[data-screen-uid]').forEach((node) => {
    const uid = node.dataset.screenUid
    if (uid) {
      tops.set(uid, node.offsetTop)
    }
  })
  return tops
}

/** Slide cards from their old place to their new one when the order changes.

offsetTop is relative to the list, so scrolling between moves does not count
as movement. Nothing animates when the operator asks for reduced motion.
*/
export function useFlipAnimation(listRef: RefObject<HTMLElement | null>, orderKey: string): void {
  const positions = useRef<Map<string, number>>(new Map())
  const lastOrder = useRef(orderKey)

  useLayoutEffect(() => {
    const list = listRef.current
    if (!list) {
      positions.current = new Map()
      lastOrder.current = orderKey
      return
    }
    const now = measure(list)
    if (orderKey !== lastOrder.current && !prefersReducedMotion()) {
      const offsets = flipOffsets(positions.current, now)
      offsets.forEach((delta, uid) => {
        const node = list.querySelector<HTMLElement>(`[data-screen-uid="${CSS.escape(uid)}"]`)
        if (!node) {
          return
        }
        node.style.transition = 'none'
        node.style.transform = `translateY(${delta}px)`
        // Read layout so the start position is applied before the slide.
        void node.offsetHeight
        node.style.transition = `transform ${FLIP_DURATION_MS}ms cubic-bezier(0.2, 0, 0, 1)`
        node.style.transform = ''
        const clear = () => {
          node.style.transition = ''
          node.removeEventListener('transitionend', clear)
        }
        node.addEventListener('transitionend', clear)
      })
    }
    positions.current = now
    lastOrder.current = orderKey
  })
}
