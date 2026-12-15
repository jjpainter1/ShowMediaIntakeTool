import { useRef, useState } from 'react'
import type { KeyboardEvent, PointerEvent } from 'react'
import { describeApiError, suggestNextScreenToken, type ShowConfigData } from '../../lib/api'
import type { FieldErrors } from '../../lib/configValidation'
import { BulkAddModal } from './BulkAddModal'
import { DeleteScreenModal } from './DeleteScreenModal'
import { ScreenCard } from './ScreenCard'
import { dropIndex, indexAfterAltArrow, moveScreen } from './screenOrder'
import {
  duplicateScreen,
  insertScreen,
  nextSourceId,
  removeScreen,
  screenLabel,
  undoDelete,
  type DeletedScreen,
  type ScreenDraft,
} from './screenList'

type ScreensEditorProps = {
  screens: ScreenDraft[]
  perScreen: boolean
  fieldErrors: FieldErrors
  showSpecs: ShowConfigData['expected_specs']
  codecs: string[]
  onScreensChange: (screens: ScreenDraft[]) => void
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
  showSpecs,
  codecs,
  onScreensChange,
}: ScreensEditorProps) {
  const listRef = useRef<HTMLDivElement>(null)
  const dragRef = useRef<DragState | null>(null)
  const [drag, setDrag] = useState<DragState | null>(null)
  const [pendingDelete, setPendingDelete] = useState<number | null>(null)
  const [deleted, setDeleted] = useState<DeletedScreen | null>(null)
  const [bulkOpen, setBulkOpen] = useState(false)
  const [busy, setBusy] = useState<'add' | number | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [announce, setAnnounce] = useState('')

  function commit(next: ScreenDraft[], announcement?: string) {
    onScreensChange(next)
    if (announcement) {
      setAnnounce(announcement)
    }
  }

  function patchScreen(index: number, partial: Partial<ScreenDraft>) {
    commit(screens.map((screen, row) => (row === index ? { ...screen, ...partial } : screen)))
  }

  function moveTo(index: number, to: number) {
    if (to === index || to < 0 || to >= screens.length) {
      return
    }
    const moved = screens[index]
    commit(moveScreen(screens, index, to), `Moved ${screenLabel(moved)} to position ${to + 1}.`)
  }

  async function addScreen() {
    if (busy !== null) {
      return
    }
    setBusy('add')
    setNotice(null)
    try {
      const source = nextSourceId(screens)
      const result = await suggestNextScreenToken(
        screens.map((screen) => screen.id),
        source,
      )
      const created: ScreenDraft = {
        id: result.token,
        name: '',
        resolution: '1920x1080',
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
      commit([...screens, created], `Added ${result.token}.`)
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
    const source = screens[index]
    setBusy(index)
    setNotice(null)
    try {
      const result = await suggestNextScreenToken(
        screens.map((screen) => screen.id),
        source.id,
      )
      const copy = duplicateScreen(source, result.token)
      commit(
        insertScreen(screens, index + 1, copy),
        `Duplicated ${screenLabel(source)} as ${result.token}.`,
      )
    } catch (err) {
      setNotice(describeApiError(err))
    } finally {
      setBusy(null)
    }
  }

  function confirmDelete() {
    if (pendingDelete === null || !screens[pendingDelete]) {
      setPendingDelete(null)
      return
    }
    const screen = screens[pendingDelete]
    const index = pendingDelete
    setDeleted({ screen, index })
    setPendingDelete(null)
    setNotice(null)
    commit(removeScreen(screens, index), `Deleted ${screenLabel(screen)}.`)
  }

  function undo() {
    if (!deleted) {
      return
    }
    const result = undoDelete(screens, deleted)
    if (!result.ok) {
      setNotice(result.message)
      return
    }
    setDeleted(null)
    setNotice(null)
    commit(result.screens, `Put ${screenLabel(deleted.screen)} back.`)
  }

  function onDragPointerDown(event: PointerEvent<HTMLButtonElement>, index: number) {
    if (event.button !== 0) {
      return
    }
    event.currentTarget.setPointerCapture(event.pointerId)
    const next = { from: index, over: index, pointerId: event.pointerId }
    dragRef.current = next
    setDrag(next)
  }

  function onDragPointerMove(event: PointerEvent<HTMLButtonElement>) {
    const current = dragRef.current
    if (!current || event.pointerId !== current.pointerId) {
      return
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

  function onDragPointerUp(event: PointerEvent<HTMLButtonElement>) {
    const current = dragRef.current
    if (!current || event.pointerId !== current.pointerId) {
      return
    }
    dragRef.current = null
    setDrag(null)
    if (current.over !== current.from) {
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
      <div className="screens-editor-header">
        <p className="config-screens-lead">
          Define output screens. Ids must be unique, like SCR01.
          {perScreen
            ? ' Set framerate, color space, and color range on each screen.'
            : ' Video specs are shared — configure them on the Expected Specs tab.'}
          {' '}
          Drag a handle to reorder, or use Up and Down. Save the configuration when the list is right.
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
              key={`${index}-${screen.id}`}
              screen={screen}
              index={index}
              count={screens.length}
              perScreen={perScreen}
              fieldErrors={fieldErrors}
              dragging={drag?.from === index}
              dropTarget={drag !== null && drag.over === index && drag.from !== index}
              onPatch={(partial) => patchScreen(index, partial)}
              onMove={(to) => moveTo(index, to)}
              onDuplicate={() => void duplicateAt(index)}
              onDelete={() => setPendingDelete(index)}
              onDragPointerDown={(event) => onDragPointerDown(event, index)}
              onDragPointerMove={onDragPointerMove}
              onDragPointerUp={onDragPointerUp}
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
            commit([...screens, ...created], `Added ${created.length} screens.`)
            setBulkOpen(false)
          }}
        />
      )}
    </div>
  )
}
