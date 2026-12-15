import type { ScreenExpectedSpecs, ScreenRangePreview, ShowConfigData } from '../../lib/api'

export type ScreenDraft = ShowConfigData['screens'][number]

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

export function duplicateScreen(source: ScreenDraft, token: string): ScreenDraft {
  return {
    ...source,
    id: token,
    ...(source.expected_specs ? { expected_specs: { ...source.expected_specs } } : {}),
  }
}

export function undoDelete(
  screens: readonly ScreenDraft[],
  deleted: DeletedScreen,
): { ok: true; screens: ScreenDraft[] } | { ok: false; message: string } {
  const id = deleted.screen.id.trim()
  if (id && screens.some((screen) => screen.id.trim() === id)) {
    return {
      ok: false,
      message: `${id} is already in the list, so it was not put back.`,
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
      const screen: ScreenDraft = { id: row.id, name: '' }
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
