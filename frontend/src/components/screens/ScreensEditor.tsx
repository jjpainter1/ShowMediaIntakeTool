import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import type { KeyboardEvent, PointerEvent } from 'react'
import { describeApiError, suggestNextScreenToken, type ShowConfigData } from '../../lib/api'
import type { FieldErrors } from '../../lib/configValidation'
import { BulkAddModal } from './BulkAddModal'
import { DeleteScreenModal } from './DeleteScreenModal'
import { ExportTestPatternsFeedback } from './ExportTestPatternsControl'
import { useTestPatternExport } from './useTestPatternExport'
import { ScreenCard } from './ScreenCard'
import { screenAccentFor, useFlipAnimation } from './screenMotion'
import { isSortedById, sortScreensById, type SortDirection } from './screenSort'
import {
  dragCommitsMove,
  dragScrollDelta,
  dropIndex,
  indexAfterAltArrow,
  moveScreen,
  type DragEndReason,
} from './screenOrder'
import {
  duplicateScreen,
  ensureScreenUids,
  insertScreen,
  newScreenUid,
  nextSourceId,
  removeScreen,
  screenIdClash,
  screenLabel,
  screenRowKey,
  undoDelete,
  type DeletedScreen,
  type ScreenDraft,
} from './screenList'

type ScreensEditorProps = {
  screens: ScreenDraft[]
  perScreen: boolean
  fieldErrors: FieldErrors
  fieldWarnings: FieldErrors
  showSpecs: ShowConfigData['expected_specs']
  codecs: string[]
  showPath?: string
  showName?: string
  testPatterns?: ShowConfigData['test_patterns']
  onScreensChange: (update: (screens: ScreenDraft[]) => ScreenDraft[]) => void
}

type DragState = {
  from: number
  over: number
  pointerId: number
}

export function ScreensEditor({
  screens,
  perScreen,
  fieldErrors,
  fieldWarnings,
  showSpecs,
  codecs,
  showPath,
  showName,
  testPatterns,
  onScreensChange,
}: ScreensEditorProps) {
  const patternExport = useTestPatternExport({
    showPath,
    showName,
    screens,
    testPatterns,
  })
  const listRef = useRef<HTMLDivElement>(null)
  const dragRef = useRef<DragState | null>(null)
  const screensRef = useRef(screens)
  useLayoutEffect(() => {
    screensRef.current = screens
  }, [screens])
  const [drag, setDrag] = useState<DragState | null>(null)
  const [pendingDelete, setPendingDelete] = useState<number | null>(null)
  const [deleted, setDeleted] = useState<DeletedScreen | null>(null)
  const [bulkOpen, setBulkOpen] = useState(false)
  const [busy, setBusy] = useState<'add' | number | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [announce, setAnnounce] = useState('')
  const [moved, setMoved] = useState<{ uids: string[]; nonce: number } | null>(null)
  const [sortOpen, setSortOpen] = useState(false)
  const sortRef = useRef<HTMLDivElement>(null)
  const sortToggleRef = useRef<HTMLButtonElement>(null)
  const orderKey = screens.map((screen, index) => screen.uid ?? `pending-${index}`).join('|')
  useFlipAnimation(listRef, orderKey)

  useEffect(() => {
    if (!moved) {
      return
    }
    const timer = window.setTimeout(() => setMoved(null), 1400)
    return () => window.clearTimeout(timer)
  }, [moved])

  useEffect(() => {
    if (!sortOpen) {
      return
    }
    function onPointer(event: globalThis.PointerEvent) {
      if (!sortRef.current?.contains(event.target as Node)) {
        setSortOpen(false)
      }
    }
    function onKey(event: globalThis.KeyboardEvent) {
      if (event.key === 'Escape') {
        setSortOpen(false)
        sortToggleRef.current?.focus()
      }
    }
    window.addEventListener('pointerdown', onPointer)
    window.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('pointerdown', onPointer)
      window.removeEventListener('keydown', onKey)
    }
  }, [sortOpen])

  function sortBy(direction: SortDirection) {
    setSortOpen(false)
    sortToggleRef.current?.focus()
    const current = screensRef.current
    const word = direction === 'asc' ? 'ascending' : 'descending'
    if (isSortedById(current, direction)) {
      setAnnounce(`Screens are already in Screen ID ${word} order.`)
      return
    }
    const sorted = sortScreensById(current, direction)
    const movedUids = sorted
      .filter((screen, index) => screen !== current[index])
      .map((screen) => screen.uid)
      .filter((uid): uid is string => Boolean(uid))
    setMoved((previous) => ({ uids: movedUids, nonce: (previous?.nonce ?? 0) + 1 }))
    commit(
      (latest) => (isSortedById(latest, direction) ? latest : sortScreensById(latest, direction)),
      `Sorted screens by Screen ID, ${word}.`,
    )
  }

  useEffect(() => {
    if (screens.every((screen) => screen.uid)) {
      return
    }
    onScreensChange((current) => (current.every((screen) => screen.uid) ? current : ensureScreenUids(current)))
  }, [screens, onScreensChange])

  useEffect(() => {
    function onKey(event: globalThis.KeyboardEvent) {
      if (event.key !== 'Escape' || !dragRef.current) {
        return
      }
      event.preventDefault()
      event.stopPropagation()
      dragRef.current = null
      setDrag(null)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  function commit(update: (current: ScreenDraft[]) => ScreenDraft[], announcement?: string) {
    onScreensChange(update)
    if (announcement) {
      setAnnounce(announcement)
    }
  }

  function patchScreen(index: number, partial: Partial<ScreenDraft>) {
    commit((current) =>
      current.map((screen, row) => (row === index ? { ...screen, ...partial } : screen)),
    )
  }

  function moveTo(index: number, to: number) {
    const current = screensRef.current
    if (to === index || to < 0 || to >= current.length || index < 0 || index >= current.length) {
      return
    }
    const label = screenLabel(current[index])
    const uid = current[index].uid
    if (uid) {
      setMoved((previous) => ({ uids: [uid], nonce: (previous?.nonce ?? 0) + 1 }))
    }
    commit(
      (latest) => {
        if (to === index || to < 0 || to >= latest.length || index < 0 || index >= latest.length) {
          return latest
        }
        return moveScreen(latest, index, to)
      },
      `Moved ${label} to position ${to + 1}.`,
    )
  }

  async function addScreen() {
    if (busy !== null) {
      return
    }
    setBusy('add')
    setNotice(null)
    const sourceScreens = screensRef.current
    try {
      const source = nextSourceId(sourceScreens)
      const result = await suggestNextScreenToken(
        screensRef.current.map((screen) => screen.id),
        source,
      )
      const created: ScreenDraft = {
        uid: newScreenUid(),
        id: result.token,
        name: '',
        resolution: '1920x1080',
        screen_type: 'projection',
      }
      if (perScreen) {
        created.expected_specs = {
          framerate: showSpecs.framerate,
          color_space: showSpecs.color_space,
          color_range: showSpecs.color_range,
          audio_sample_rate: null,
          audio_channels: null,
        }
      }
      const clash = screenIdClash(screensRef.current, result.token)
      commit((current) => (screenIdClash(current, result.token) ? current : [...current, created]))
      if (clash) {
        setNotice(clash)
      } else {
        setAnnounce(`Added ${result.token}.`)
      }
    } catch (err) {
      setNotice(describeApiError(err))
    } finally {
      setBusy(null)
    }
  }

  async function duplicateAt(index: number) {
    if (busy !== null) {
      return
    }
    const source = screensRef.current[index]
    if (!source) {
      return
    }
    const sourceUid = source.uid
    setBusy(index)
    setNotice(null)
    try {
      const result = await suggestNextScreenToken(
        screensRef.current.map((screen) => screen.id),
        source.id,
      )
      const latestSource =
        screensRef.current.find((screen) => sourceUid !== undefined && screen.uid === sourceUid) ??
        source
      const copy = duplicateScreen(latestSource, result.token)
      const clash = screenIdClash(screensRef.current, result.token)
      commit((current) => {
        if (screenIdClash(current, result.token)) {
          return current
        }
        const at = sourceUid
          ? current.findIndex((screen) => screen.uid === sourceUid)
          : current.findIndex((screen) => screen === source)
        return insertScreen(current, at === -1 ? current.length : at + 1, copy)
      })
      if (clash) {
        setNotice(clash)
      } else {
        setAnnounce(`Duplicated ${screenLabel(source)} as ${result.token}.`)
      }
    } catch (err) {
      setNotice(describeApiError(err))
    } finally {
      setBusy(null)
    }
  }

  function confirmDelete() {
    const index = pendingDelete
    const screen = index === null ? undefined : screensRef.current[index]
    if (index === null || !screen) {
      setPendingDelete(null)
      return
    }
    setDeleted({ screen, index })
    setPendingDelete(null)
    setNotice(null)
    commit(
      (current) => (current[index] ? removeScreen(current, index) : current),
      `Deleted ${screenLabel(screen)}.`,
    )
  }

  function undo() {
    if (!deleted) {
      return
    }
    const result = undoDelete(screensRef.current, deleted)
    if (!result.ok) {
      setNotice(result.message)
      return
    }
    const restored = deleted
    setDeleted(null)
    setNotice(null)
    commit(
      (current) => {
        const next = undoDelete(current, restored)
        return next.ok ? next.screens : current
      },
      `Put ${screenLabel(restored.screen)} back.`,
    )
  }

  function onDragPointerDown(event: PointerEvent<HTMLButtonElement>, index: number) {
    if (event.button !== 0) {
      return
    }
    try {
      event.currentTarget.setPointerCapture(event.pointerId)
    } catch {
      // The pointer can already be gone. Moves still update the drop target.
    }
    const next = { from: index, over: index, pointerId: event.pointerId }
    dragRef.current = next
    setDrag(next)
  }

  function onDragPointerMove(event: PointerEvent<HTMLButtonElement>) {
    const current = dragRef.current
    if (!current || event.pointerId !== current.pointerId) {
      return
    }
    const delta = dragScrollDelta(event.clientY, window.innerHeight)
    if (delta !== 0) {
      window.scrollBy({ top: delta, behavior: 'auto' })
    }
    const nodes = listRef.current?.querySelectorAll<HTMLElement>('[data-screen-index]')
    if (!nodes || nodes.length === 0) {
      return
    }
    const rects = Array.from(nodes).map((node) => {
      const rect = node.getBoundingClientRect()
      return { top: rect.top, bottom: rect.bottom }
    })
    const over = dropIndex(event.clientY, rects, current.from)
    if (over === current.over) {
      return
    }
    const next = { ...current, over }
    dragRef.current = next
    setDrag(next)
  }

  function onDragFinish(
    event: PointerEvent<HTMLButtonElement>,
    reason: Exclude<DragEndReason, 'escape'>,
  ) {
    const current = dragRef.current
    if (!current || event.pointerId !== current.pointerId) {
      return
    }
    // Clear before the browser fires lostpointercapture after pointerup, so that
    // follow-up does not undo a drop that just committed.
    dragRef.current = null
    setDrag(null)
    if (dragCommitsMove(reason) && current.over !== current.from) {
      moveTo(current.from, current.over)
    }
  }

  function onDragKeyDown(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    const next = indexAfterAltArrow(event.key, event.altKey, index, screens.length)
    if (next === null) {
      return
    }
    event.preventDefault()
    moveTo(index, next)
  }

  const deletedLabel = deleted ? screenLabel(deleted.screen) : ''

  return (
    <div className="screens-editor">
      <ExportTestPatternsFeedback
        pendingFiles={patternExport.pendingFiles}
        feedback={patternExport.feedback}
        onConfirm={patternExport.confirmDecision}
        onCancel={patternExport.cancelDecision}
        onDismissFeedback={patternExport.clearFeedback}
      />
      <div className="screens-editor-header">
        <p className="config-screens-lead">
          Define output screens. Ids must be unique, like SCR01.
          {perScreen
            ? ' Set framerate, color space, and color range on each screen.'
            : ' Video specs are shared. Configure them on the Expected Specs tab.'}
          {' '}
          Drag a handle to reorder, use Up and Down, or Sort by Screen ID. Save the configuration when the list is right.
        </p>
        <div className="screens-editor-actions">
          <button
            type="button"
            className="btn-secondary"
            onClick={() => void addScreen()}
            disabled={busy !== null}
          >
            {busy === 'add' ? 'Adding…' : '+ Add screen'}
          </button>
          <button
            type="button"
            className="btn-secondary"
            onClick={() => setBulkOpen(true)}
            disabled={busy !== null}
          >
            Bulk add
          </button>
          {showPath && (
            <button
              type="button"
              className="btn-secondary"
              onClick={patternExport.startExport}
              disabled={busy !== null || patternExport.running || screens.length === 0}
            >
              {patternExport.progressLabel ?? 'Export test patterns'}
            </button>
          )}
          <div className="screens-sort" ref={sortRef}>
            <button
              type="button"
              ref={sortToggleRef}
              className="btn-secondary screens-sort-toggle"
              aria-haspopup="menu"
              aria-expanded={sortOpen}
              onClick={() => setSortOpen((open) => !open)}
              disabled={busy !== null || screens.length < 2}
            >
              Sort <span aria-hidden="true">▾</span>
            </button>
            {sortOpen && (
              <div className="screens-sort-menu" role="menu" aria-label="Sort screens">
                <button type="button" role="menuitem" onClick={() => sortBy('asc')}>
                  Screen ID ascending
                </button>
                <button type="button" role="menuitem" onClick={() => sortBy('desc')}>
                  Screen ID descending
                </button>
              </div>
            )}
          </div>
        </div>
      </div>

      <div className="screen-live" aria-live="polite">
        {announce}
      </div>

      {notice && (
        <p className="screen-notice screen-notice-error" role="alert">
          {notice}
        </p>
      )}

      {deleted && (
        <div className="screen-undo" role="status">
          <span>Deleted {deletedLabel}.</span>
          <button type="button" onClick={undo}>
            Undo
          </button>
        </div>
      )}

      {screens.length === 0 ? (
        <p className="screen-empty">No screens yet. Add one, or bulk-add a range like SCR01–SCR12.</p>
      ) : (
        <div className="screen-list" role="list" ref={listRef}>
          {screens.map((screen, index) => (
            <ScreenCard
              key={screenRowKey(screen, index)}
              screen={screen}
              index={index}
              count={screens.length}
              perScreen={perScreen}
              fieldErrors={fieldErrors}
              fieldWarnings={fieldWarnings}
              accent={screenAccentFor(screen, index)}
              justMoved={
                moved && screen.uid && moved.uids.includes(screen.uid)
                  ? moved.nonce % 2 === 0
                    ? 'b'
                    : 'a'
                  : null
              }
              dragging={drag?.from === index}
              dropTarget={drag !== null && drag.over === index && drag.from !== index}
              onPatch={(partial) => patchScreen(index, partial)}
              onMove={(to) => moveTo(index, to)}
              onDuplicate={() => void duplicateAt(index)}
              onDelete={() => setPendingDelete(index)}
              onDragPointerDown={(event) => onDragPointerDown(event, index)}
              onDragPointerMove={onDragPointerMove}
              onDragFinish={onDragFinish}
              onDragKeyDown={(event) => onDragKeyDown(event, index)}
            />
          ))}
        </div>
      )}

      {pendingDelete !== null && screens[pendingDelete] && (
        <DeleteScreenModal
          screen={screens[pendingDelete]}
          onCancel={() => setPendingDelete(null)}
          onConfirm={confirmDelete}
        />
      )}

      {bulkOpen && (
        <BulkAddModal
          existingIds={screens.map((screen) => screen.id)}
          perScreen={perScreen}
          showSpecs={showSpecs}
          codecs={codecs}
          onClose={() => setBulkOpen(false)}
          onApply={(created) => {
            const added = created.filter((screen) => !screenIdClash(screensRef.current, screen.id))
            commit((current) => {
              const fresh = created.filter((screen) => !screenIdClash(current, screen.id))
              return fresh.length === 0 ? current : [...current, ...fresh]
            })
            if (added.length > 0) {
              setAnnounce(`Added ${added.length} screens.`)
            }
            setBulkOpen(false)
          }}
        />
      )}
    </div>
  )
}
