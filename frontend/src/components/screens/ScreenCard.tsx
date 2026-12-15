import { useState } from 'react'
import type { PointerEvent, KeyboardEvent } from 'react'
import type { FieldErrors } from '../../lib/configValidation'
import { AspectCard } from './AspectCard'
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

export function ScreenCard({
  screen,
  index,
  count,
  perScreen,
  fieldErrors,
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
      className={`screen-card${dragging ? ' is-dragging' : ''}${dropTarget ? ' is-drop-target' : ''}`}
      data-screen-index={index}
      role="listitem"
    >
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
              aria-label={`Screen ID for ${label}`}
              onChange={(event) => onPatch({ id: event.target.value })}
            />
            {fieldErrors[`screen_${index}_id`] && (
              <span className="config-field-error" role="alert">
                {fieldErrors[`screen_${index}_id`]}
              </span>
            )}
          </label>
          <label className="field">
            <span>Display name</span>
            <input
              value={screen.name ?? ''}
              placeholder="HouseLeft"
              aria-label={`Display name for ${label}`}
              onChange={(event) => onPatch({ name: event.target.value })}
            />
            {fieldErrors[`screen_${index}_name`] && (
              <span className="config-field-error" role="alert">
                {fieldErrors[`screen_${index}_name`]}
              </span>
            )}
          </label>
          <label className="field">
            <span>Resolution</span>
            <select
              aria-label={`Resolution for ${label}`}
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
              <input
                value={resolution}
                placeholder="3840x1080"
                aria-label={`Custom resolution for ${label}`}
                onChange={(event) => onPatch({ resolution: event.target.value })}
              />
            )}
            {fieldErrors[`screen_${index}_resolution`] && (
              <span className="config-field-error" role="alert">
                {fieldErrors[`screen_${index}_resolution`]}
              </span>
            )}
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
            <span className="config-field-error" role="alert">
              {fieldErrors[`screen_${index}_specs`]}
            </span>
          )}
        </div>
        <AspectCard resolution={resolution} />
      </div>
    </article>
  )
}
