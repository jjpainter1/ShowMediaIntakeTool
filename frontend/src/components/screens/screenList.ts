import type { ScreenExpectedSpecs, ScreenRangePreview, ShowConfigData } from '../../lib/api'
import { windowsScreenFolderClash } from '../../lib/configValidation'

export type ScreenDraft = ShowConfigData['screens'][number]

let nextScreenUid = 0

export function newScreenUid(): string {
  nextScreenUid += 1
  return `s${nextScreenUid.toString(36)}${Math.random().toString(36).slice(2, 8)}`
}

/** React key for a screen card. The saved id is not used, so typing it does not remount the card. */
export function screenRowKey(screen: { uid?: string }, index: number): string {
  return screen.uid ?? `pending-${index}`
}

export function ensureScreenUids(
  screens: readonly ScreenDraft[],
  previous: readonly ScreenDraft[] = [],
): ScreenDraft[] {
  const byId = new Map<string, string>()
  for (const screen of previous) {
    const id = screen.id.trim().toLowerCase()
    if (screen.uid && id && !byId.has(id)) {
      byId.set(id, screen.uid)
    }
  }
  return screens.map((screen, index) => {
    if (screen.uid) {
      return screen
    }
    const prior = previous[index]
    const sameId =
      prior?.uid && prior.id.trim().toLowerCase() === screen.id.trim().toLowerCase()
        ? prior.uid
        : undefined
    const reused = sameId ?? byId.get(screen.id.trim().toLowerCase())
    return { ...screen, uid: reused ?? newScreenUid() }
  })
}

/** Drop client-only uids so dirty checks and saves ignore them. */
export function configForCompare(config: ShowConfigData): ShowConfigData {
  return {
    ...config,
    screens: config.screens.map((screen) => withoutUid(screen)),
  }
}

export function screenIdClash(screens: readonly { id: string }[], token: string): string | null {
  const trimmed = token.trim()
  if (!trimmed) {
    return null
  }
  const found = screens.find((screen) => screen.id.trim().toLowerCase() === trimmed.toLowerCase())
  if (!found) {
    return null
  }
  if (found.id.trim() === trimmed) {
    return `${trimmed} is already in the list.`
  }
  return windowsScreenFolderClash(found.id.trim(), trimmed)
}

export type DeletedScreen = {
  screen: ScreenDraft
  index: number
}

export function insertScreen<T>(items: readonly T[], index: number, item: T): T[] {
  const next = items.slice()
  const at = Math.max(0, Math.min(index, next.length))
  next.splice(at, 0, item)
  return next
}

export function removeScreen<T>(items: readonly T[], index: number): T[] {
  if (index < 0 || index >= items.length) {
    return items.slice()
  }
  return items.filter((_, row) => row !== index)
}

export function screenLabel(screen: { id: string; name?: string }): string {
  const id = screen.id.trim()
  const name = screen.name?.trim()
  if (id && name) {
    return `${id} (${name})`
  }
  if (id) {
    return id
  }
  if (name) {
    return name
  }
  return 'this screen'
}

export function deleteScreenMessage(screen: ScreenDraft): string {
  const id = screen.id.trim()
  const name = screen.name?.trim()
  if (!id) {
    return 'Delete this screen? It does not have an id yet. It stays in the file until you save.'
  }
  const named = name ? `${id} (${name})` : id
  return `Delete ${named}? It stays in the file until you save. Undo brings back the last delete until you leave configuration.`
}

export function nextSourceId(screens: readonly ScreenDraft[]): string {
  for (let index = screens.length - 1; index >= 0; index -= 1) {
    const id = screens[index].id.trim()
    if (id) {
      return id
    }
  }
  return 'SCR00'
}

/** A copy of a screen without its client-only uid. */
export function withoutUid<T extends { uid?: string }>(screen: T): Omit<T, 'uid'> {
  const rest: T = { ...screen }
  delete rest.uid
  return rest
}

export function duplicateScreen(source: ScreenDraft, token: string): ScreenDraft {
  return {
    ...withoutUid(source),
    uid: newScreenUid(),
    id: token,
    ...(source.expected_specs ? { expected_specs: { ...source.expected_specs } } : {}),
  }
}

export function undoDelete(
  screens: readonly ScreenDraft[],
  deleted: DeletedScreen,
): { ok: true; screens: ScreenDraft[] } | { ok: false; message: string } {
  const id = deleted.screen.id.trim()
  const clash = id ? screenIdClash(screens, id) : null
  if (clash) {
    const exact = screens.some((screen) => screen.id.trim() === id)
    return {
      ok: false,
      message: exact ? `${id} is already in the list, so it was not put back.` : clash,
    }
  }
  return {
    ok: true,
    screens: insertScreen(screens, deleted.index, deleted.screen),
  }
}

export function screensFromPreview(
  preview: ScreenRangePreview,
  perScreen: boolean,
  template: ScreenExpectedSpecs,
): ScreenDraft[] {
  return preview.rows
    .filter((row) => !row.skipped)
    .map((row) => {
      const screen: ScreenDraft = { uid: newScreenUid(), id: row.id, name: '', screen_type: 'projection' }
      if (preview.resolution) {
        screen.resolution = preview.resolution
      }
      if (perScreen) {
        screen.expected_specs = {
          ...template,
          framerate: preview.framerate,
        }
      }
      return screen
    })
}
