import { useEffect, useId, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { evaluateMathExpr, splitResolution } from '../../lib/mathExpr'
import type { CSSProperties, PointerEvent, KeyboardEvent } from 'react'
import type { FieldErrors } from '../../lib/configValidation'
import { AspectCard } from './AspectCard'
import { normalizeScreenColor, SCREEN_ACCENTS, SCREEN_EXTRA_COLORS } from './screenMotion'
import { parseFramerateDraft } from './framerateDraft'
import { screenLabel, type ScreenDraft } from './screenList'
import type { DragEndReason } from './screenOrder'

const RESOLUTION_OPTIONS = ['1280x720', '1920x1080', '2560x1440', '2688x1152', '3840x2160']
const FRAMERATE_OPTIONS = ['23.976', '24', '25', '29.97', '30', '50', '59.94', '60']
const COLOR_SPACE_OPTIONS = ['bt709', 'bt2020', 'smpte170m', 'gbr']
const COLOR_RANGE_OPTIONS = ['tv', 'pc']

type ScreenCardProps = {
  screen: ScreenDraft
  index: number
  count: number
  perScreen: boolean
  fieldErrors: FieldErrors
  fieldWarnings: FieldErrors
  accent: string
  justMoved: 'a' | 'b' | null
  dragging: boolean
  dropTarget: boolean
  onPatch: (partial: Partial<ScreenDraft>) => void
  onMove: (to: number) => void
  onDuplicate: () => void
  onDelete: () => void
  onDragPointerDown: (event: PointerEvent<HTMLButtonElement>) => void
  onDragPointerMove: (event: PointerEvent<HTMLButtonElement>) => void
  onDragFinish: (event: PointerEvent<HTMLButtonElement>, reason: Exclude<DragEndReason, 'escape'>) => void
  onDragKeyDown: (event: KeyboardEvent<HTMLButtonElement>) => void
}

function CompactChoice({
  label,
  value,
  options,
  numeric,
  onChange,
}: {
  label: string
  value: number | string | null
  options: string[]
  numeric?: boolean
  onChange: (value: number | string | null) => void
}) {
  const [pendingCustom, setPendingCustom] = useState(false)
  const [draft, setDraft] = useState<string | null>(null)
  const committed = value === null || value === undefined ? '' : String(value)
  const text = numeric && draft !== null ? draft : committed
  const known = committed !== '' && options.includes(committed)
  const selectValue = pendingCustom || (committed !== '' && !known) ? '__custom__' : committed === '' ? '__na__' : committed

  function commitDraft() {
    if (!numeric || draft === null) {
      return
    }
    const parsed = parseFramerateDraft(draft)
    setDraft(null)
    if (!parsed.ok) {
      return
    }
    const shown = parsed.value === null ? '' : String(parsed.value)
    setPendingCustom(shown !== '' && !options.includes(shown))
    onChange(parsed.value)
  }

  return (
    <label className="field">
      <span>{label}</span>
      <select
        aria-label={label}
        value={selectValue}
        onChange={(event) => {
          const next = event.target.value
          setDraft(null)
          if (next === '__na__') {
            setPendingCustom(false)
            onChange(null)
            return
          }
          if (next === '__custom__') {
            setPendingCustom(true)
            return
          }
          setPendingCustom(false)
          onChange(numeric ? Number(next) : next)
        }}
      >
        {options.map((option) => (
          <option key={option} value={option}>
            {option}
          </option>
        ))}
        <option value="__na__">N/A</option>
        <option value="__custom__">Custom…</option>
      </select>
      {selectValue === '__custom__' && (
        <input
          aria-label={`Custom ${label}`}
          value={text}
          onChange={(event) => {
            const raw = event.target.value
            if (numeric) {
              setDraft(raw)
              return
            }
            onChange(raw === '' ? null : raw)
          }}
          onBlur={commitDraft}
        />
      )}
    </label>
  )
}


function CustomResolutionFields({
  label,
  resolution,
  invalid,
  onCommit,
}: {
  label: string
  resolution: string
  invalid: boolean
  onCommit: (resolution: string) => void
}) {
  const parts = splitResolution(resolution)
  const [wDraft, setWDraft] = useState(parts ? parts.w : '')
  const [hDraft, setHDraft] = useState(parts ? parts.h : '')
  const [wBad, setWBad] = useState(false)
  const [hBad, setHBad] = useState(false)
  const committedW = parts ? parts.w : ''
  const committedH = parts ? parts.h : ''

  // Follow outside changes (undo, reload, duplicate) unless the user is mid-edit.
  // Adjusting state during render is the React-recommended pattern for this.
  const [seenW, setSeenW] = useState(committedW)
  const [seenH, setSeenH] = useState(committedH)
  if (seenW !== committedW) {
    setSeenW(committedW)
    if (!(wDraft === committedW || (committedW !== '' && evaluateMathExpr(wDraft) === Number(committedW)))) {
      setWDraft(committedW)
    }
    setWBad(false)
  }
  if (seenH !== committedH) {
    setSeenH(committedH)
    if (!(hDraft === committedH || (committedH !== '' && evaluateMathExpr(hDraft) === Number(committedH)))) {
      setHDraft(committedH)
    }
    setHBad(false)
  }

  function commit(axis: 'w' | 'h') {
    const raw = axis === 'w' ? wDraft : hDraft
    const setBad = axis === 'w' ? setWBad : setHBad
    const setDraft = axis === 'w' ? setWDraft : setHDraft
    if (raw.trim() === '') {
      setBad(false)
      return
    }
    const value = evaluateMathExpr(raw)
    if (value === null) {
      setBad(true)
      return
    }
    setBad(false)
    setDraft(String(value))
    const otherRaw = axis === 'w' ? hDraft : wDraft
    const other = evaluateMathExpr(otherRaw) ?? (axis === 'w' ? (committedH ? Number(committedH) : null) : committedW ? Number(committedW) : null)
    if (other === null) {
      return
    }
    const w = axis === 'w' ? value : other
    const h = axis === 'w' ? other : value
    const next = `${w}x${h}`
    if (next !== resolution) {
      onCommit(next)
    }
  }

  function onTyped(axis: 'w' | 'h', raw: string) {
    if (axis === 'w') {
      setWDraft(raw)
      setWBad(false)
    } else {
      setHDraft(raw)
      setHBad(false)
    }
    // Plain numbers update the resolution right away once both sides are plain numbers.
    const wText = axis === 'w' ? raw : wDraft
    const hText = axis === 'w' ? hDraft : raw
    if (/^\d+$/.test(wText.trim()) && /^\d+$/.test(hText.trim())) {
      const w = Number(wText)
      const h = Number(hText)
      if (w > 0 && h > 0) {
        const next = `${w}x${h}`
        if (next !== resolution) {
          onCommit(next)
        }
      }
    }
  }

  return (
    <div className="screen-custom-resolution">
      <label>
        <span>Width</span>
        <input
          value={wDraft}
          placeholder="192*4"
          inputMode="text"
          className={wBad || invalid ? 'is-invalid' : undefined}
          aria-invalid={wBad || invalid ? true : undefined}
          aria-label={`Custom width for ${label}`}
          data-screen-field="resolution"
          onChange={(event) => onTyped('w', event.target.value)}
          onBlur={() => commit('w')}
          onKeyDown={(event) => {
            if (event.key === 'Enter') {
              event.preventDefault()
              commit('w')
            }
          }}
        />
      </label>
      <span className="screen-custom-resolution-x" aria-hidden="true">
        x
      </span>
      <label>
        <span>Height</span>
        <input
          value={hDraft}
          placeholder="192*8"
          inputMode="text"
          className={hBad || invalid ? 'is-invalid' : undefined}
          aria-invalid={hBad || invalid ? true : undefined}
          aria-label={`Custom height for ${label}`}
          onChange={(event) => onTyped('h', event.target.value)}
          onBlur={() => commit('h')}
          onKeyDown={(event) => {
            if (event.key === 'Enter') {
              event.preventDefault()
              commit('h')
            }
          }}
        />
      </label>
      <span className="screen-custom-resolution-hint">
        {wBad || hBad ? 'Enter a number or math like 192*4' : 'Math ok: *, /, +, -'}
      </span>
    </div>
  )
}


function ScreenColorTab({
  label,
  accent,
  custom,
  onPick,
}: {
  label: string
  accent: string
  custom: string | null
  onPick: (color: string | null) => void
}) {
  const tabRef = useRef<HTMLButtonElement>(null)
  const popRef = useRef<HTMLDivElement>(null)
  const [pos, setPos] = useState<{ top: number; left: number } | null>(null)
  const open = pos !== null

  useEffect(() => {
    if (!open) return
    const onDown = (event: globalThis.PointerEvent) => {
      const target = event.target as Node
      if (popRef.current?.contains(target) || tabRef.current?.contains(target)) return
      setPos(null)
    }
    const onKey = (event: globalThis.KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.stopPropagation()
        setPos(null)
        tabRef.current?.focus()
      }
    }
    const close = () => setPos(null)
    document.addEventListener('pointerdown', onDown, true)
    document.addEventListener('keydown', onKey, true)
    window.addEventListener('resize', close)
    window.addEventListener('scroll', close, true)
    return () => {
      document.removeEventListener('pointerdown', onDown, true)
      document.removeEventListener('keydown', onKey, true)
      window.removeEventListener('resize', close)
      window.removeEventListener('scroll', close, true)
    }
  }, [open])

  function toggle() {
    if (open) {
      setPos(null)
      return
    }
    const rect = tabRef.current?.getBoundingClientRect()
    if (!rect) return
    const width = 236
    const left = Math.max(8, Math.min(rect.right + 8, window.innerWidth - width - 8))
    const top = Math.max(8, Math.min(rect.top, window.innerHeight - 190))
    setPos({ top, left })
  }

  const current = accent.toLowerCase()
  const swatches = [...SCREEN_ACCENTS, ...SCREEN_EXTRA_COLORS]

  return (
    <>
      <button
        ref={tabRef}
        type="button"
        className="screen-color-tab"
        title="Click to pick screen color"
        aria-label={`Pick color for ${label}`}
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={toggle}
      />
      {pos &&
        createPortal(
          <div
            ref={popRef}
            className="screen-color-popover"
            role="dialog"
            aria-label={`Screen color for ${label}`}
            style={{ top: pos.top, left: pos.left }}
          >
            <div className="screen-color-title">Screen Color</div>
            <div className="screen-color-swatches">
              {swatches.map((color) => (
                <button
                  key={color}
                  type="button"
                  className={'screen-color-swatch' + (color.toLowerCase() === current ? ' is-active' : '')}
                  style={{ background: color }}
                  title={color}
                  aria-label={`Use color ${color}`}
                  aria-pressed={color.toLowerCase() === current}
                  onClick={() => {
                    onPick(color.toLowerCase())
                    setPos(null)
                  }}
                />
              ))}
            </div>
            <div className="screen-color-footer">
              <label className="screen-color-custom">
                <span>Custom</span>
                <input
                  type="color"
                  value={current}
                  aria-label={`Custom color for ${label}`}
                  onChange={(event) => onPick(event.target.value.toLowerCase())}
                />
              </label>
              {custom && (
                <button
                  type="button"
                  className="screen-color-reset"
                  onClick={() => {
                    onPick(null)
                    setPos(null)
                  }}
                >
                  Reset to auto
                </button>
              )}
            </div>
          </div>,
          document.body,
        )}
    </>
  )
}

export function ScreenCard({
  screen,
  index,
  count,
  perScreen,
  fieldErrors,
  fieldWarnings,
  accent,
  justMoved,
  dragging,
  dropTarget,
  onPatch,
  onMove,
  onDuplicate,
  onDelete,
  onDragPointerDown,
  onDragPointerMove,
  onDragFinish,
  onDragKeyDown,
}: ScreenCardProps) {
  const label = screenLabel(screen)
  const resolution = screen.resolution ?? ''
  const knownResolution = RESOLUTION_OPTIONS.includes(resolution)
  const resolutionChoice = resolution && knownResolution ? resolution : '__custom__'
  const specs = screen.expected_specs
  const fieldId = useId()
  const idError = fieldErrors[`screen_${index}_id`]
  const nameError = fieldErrors[`screen_${index}_name`]
  const nameWarning = nameError ? undefined : fieldWarnings[`screen_${index}_name`]
  const resolutionError = fieldErrors[`screen_${index}_resolution`]
  const position = index + 1
  const cardStyle = { '--card-accent': accent } as CSSProperties
  const classes = [
    'screen-card',
    dragging ? 'is-dragging' : '',
    dropTarget ? 'is-drop-target' : '',
    justMoved ? `is-just-moved-${justMoved}` : '',
    idError || nameError || resolutionError ? 'has-error' : '',
  ]
    .filter(Boolean)
    .join(' ')

  function patchSpecs(
    field: 'framerate' | 'color_space' | 'color_range',
    value: number | string | null,
  ) {
    const base = specs ?? {
      framerate: null,
      color_space: null,
      color_range: null,
      audio_sample_rate: null,
      audio_channels: null,
    }
    onPatch({
      expected_specs: {
        ...base,
        [field]: value,
      },
    })
  }

  return (
    <article
      className={classes}
      style={cardStyle}
      data-screen-index={index}
      data-screen-uid={screen.uid}
      role="listitem"
      aria-label={`Screen ${position} of ${count}: ${label}`}
    >
      <ScreenColorTab
        label={label}
        accent={accent}
        custom={normalizeScreenColor(screen.color)}
        onPick={(color) => {
          if (color === null) {
            onPatch({ color: undefined })
          } else {
            onPatch({ color })
          }
        }}
      />
      <div className="screen-card-toolbar">
        <button
          type="button"
          className="screen-drag-handle"
          aria-label={`Drag to reorder ${label}. Alt plus arrow keys also move it.`}
          onPointerDown={onDragPointerDown}
          onPointerMove={onDragPointerMove}
          onPointerUp={(event) => onDragFinish(event, 'up')}
          onPointerCancel={(event) => onDragFinish(event, 'cancel')}
          onLostPointerCapture={(event) => onDragFinish(event, 'lostcapture')}
          onKeyDown={onDragKeyDown}
        >
          <span aria-hidden="true">⋮⋮</span>
        </button>
        <strong className="screen-card-title">{screen.id.trim() || 'New screen'}</strong>
        <div className="screen-card-actions">
          <button
            type="button"
            aria-label={`Move ${label} up`}
            disabled={index === 0}
            onClick={() => onMove(index - 1)}
          >
            Up
          </button>
          <button
            type="button"
            aria-label={`Move ${label} down`}
            disabled={index === count - 1}
            onClick={() => onMove(index + 1)}
          >
            Down
          </button>
          <button type="button" aria-label={`Duplicate ${label}`} onClick={onDuplicate}>
            Duplicate
          </button>
          <button type="button" className="screen-delete" aria-label={`Delete ${label}`} onClick={onDelete}>
            Delete
          </button>
        </div>
      </div>
      <div className="screen-card-body">
        <div className="screen-card-fields">
          <label className="field">
            <span>Screen ID</span>
            <input
              value={screen.id}
              placeholder="SCR01"
              className={idError ? 'is-invalid' : undefined}
              aria-label={`Screen ID for ${label}`}
              aria-invalid={idError ? true : undefined}
              aria-describedby={idError ? `${fieldId}-id-error` : undefined}
              data-screen-field="id"
              onChange={(event) => onPatch({ id: event.target.value })}
            />
            {idError && (
              <span id={`${fieldId}-id-error`} className="config-field-error">
                {idError}
              </span>
            )}
          </label>
          <label className="field">
            <span>Display name</span>
            <input
              value={screen.name ?? ''}
              placeholder="Display name (optional)"
              className={nameError ? 'is-invalid' : nameWarning ? 'is-missing' : undefined}
              aria-label={`Display name for ${label}`}
              aria-invalid={nameError ? true : undefined}
              aria-describedby={
                nameError || nameWarning ? `${fieldId}-name-note` : undefined
              }
              data-screen-field="name"
              onChange={(event) => onPatch({ name: event.target.value })}
            />
            {nameError ? (
              <span id={`${fieldId}-name-note`} className="config-field-error">
                {nameError}
              </span>
            ) : nameWarning ? (
              <span id={`${fieldId}-name-note`} className="config-field-warning">
                {nameWarning}
              </span>
            ) : null}
          </label>
          <label className="field">
            <span>Resolution</span>
            <select
              aria-label={`Resolution for ${label}`}
              className={resolutionError && resolutionChoice !== '__custom__' ? 'is-invalid' : undefined}
              value={resolutionChoice}
              onChange={(event) => {
                const value = event.target.value
                onPatch({ resolution: value === '__custom__' ? '' : value })
              }}
            >
              {RESOLUTION_OPTIONS.map((option) => (
                <option key={option} value={option}>
                  {option}
                </option>
              ))}
              <option value="__custom__">Custom…</option>
            </select>
            {resolutionChoice === '__custom__' && (
              <CustomResolutionFields
                label={label}
                resolution={resolution}
                invalid={Boolean(resolutionError)}
                onCommit={(next) => onPatch({ resolution: next })}
              />
            )}
            {resolutionError && <span className="config-field-error">{resolutionError}</span>}
          </label>
          <label className="field">
            <span>Type</span>
            <select
              aria-label={`Screen type for ${label}`}
              data-screen-field="screen_type"
              value={screen.screen_type ?? 'projection'}
              onChange={(event) => {
                const next = event.target.value as 'led' | 'projection' | 'display'
                onPatch(
                  next === 'led' && !screen.panel_resolution
                    ? { screen_type: next, panel_resolution: '192x192' }
                    : { screen_type: next },
                )
              }}
            >
              <option value="led">LED</option>
              <option value="projection">Projection</option>
              <option value="display">Display</option>
            </select>
          </label>
          {perScreen && (
            <>
              <CompactChoice
                label="Framerate"
                value={specs?.framerate ?? null}
                options={FRAMERATE_OPTIONS}
                numeric
                onChange={(value) => patchSpecs('framerate', value)}
              />
              <CompactChoice
                label="Color space"
                value={specs?.color_space ?? null}
                options={COLOR_SPACE_OPTIONS}
                onChange={(value) => patchSpecs('color_space', value)}
              />
              <CompactChoice
                label="Color range"
                value={specs?.color_range ?? null}
                options={COLOR_RANGE_OPTIONS}
                onChange={(value) => patchSpecs('color_range', value)}
              />
            </>
          )}
          {fieldErrors[`screen_${index}_specs`] && (
            <span className="config-field-error">{fieldErrors[`screen_${index}_specs`]}</span>
          )}
        </div>
        <AspectCard resolution={resolution} accent={accent} screenId={screen.id} name={screen.name} />
      </div>
      <label className="field screen-notes-field">
        <span>Notes (optional)</span>
        <input
          value={screen.notes ?? ''}
          placeholder="e.g. Side Screens are mirrored, Center Screen"
          maxLength={500}
          aria-label={`Notes for ${label}`}
          data-screen-field="notes"
          onChange={(event) => onPatch({ notes: event.target.value })}
        />
      </label>
    </article>
  )
}
