import { useEffect, useRef, useState } from 'react'
import {
  describeApiError,
  previewScreenRange,
  type ScreenRangePreview,
  type ShowConfigData,
} from '../../lib/api'
import { Modal } from '../Modal'
import { screensFromPreview, type ScreenDraft } from './screenList'

const DEFAULT_START = 'SCR01'
const DEFAULT_END = 'SCR12'
const DEFAULT_RESOLUTION = '1920x1080'
const RESOLUTION_OPTIONS = ['1280x720', '1920x1080', '2560x1440', '2688x1152', '3840x2160']
const FRAMERATE_OPTIONS = ['23.976', '24', '25', '29.97', '30', '50', '59.94', '60']

type BulkAddModalProps = {
  existingIds: string[]
  perScreen: boolean
  showSpecs: ShowConfigData['expected_specs']
  codecs: string[]
  onClose: () => void
  onApply: (screens: ScreenDraft[]) => void
}

type PreviewRequest = {
  start: string
  end: string
  resolution: string
  framerate: number | null
}

export function PreviewList({ preview }: { preview: ScreenRangePreview }) {
  return (
    <ul className="screen-preview-list">
      {preview.rows.map((row) => (
        <li key={row.id} className={row.skipped ? 'is-skipped' : undefined}>
          <span className="screen-preview-id">{row.id}</span>
          <span>
            {row.skipped
              ? row.reason || 'Already in this show — skipped'
              : preview.resolution
                ? `${preview.resolution}${preview.aspect ? ` · ${preview.aspect.label}` : ''}`
                : 'Resolution not set'}
          </span>
        </li>
      ))}
    </ul>
  )
}

function rateFromShow(value: number | null): string {
  if (value === null) {
    return ''
  }
  return String(value)
}

export function BulkAddModal({
  existingIds,
  perScreen,
  showSpecs,
  codecs,
  onClose,
  onApply,
}: BulkAddModalProps) {
  const startRef = useRef<HTMLInputElement>(null)
  const [start, setStart] = useState(DEFAULT_START)
  const [end, setEnd] = useState(DEFAULT_END)
  const [resolutionChoice, setResolutionChoice] = useState(DEFAULT_RESOLUTION)
  const [customResolution, setCustomResolution] = useState('')
  const [framerateChoice, setFramerateChoice] = useState(rateFromShow(showSpecs.framerate))
  const [preview, setPreview] = useState<ScreenRangePreview | null>(null)
  const [previewed, setPreviewed] = useState<PreviewRequest | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [checking, setChecking] = useState(false)

  const resolution = resolutionChoice === '__custom__' ? customResolution : resolutionChoice
  const framerate = perScreen
    ? framerateChoice === ''
      ? null
      : Number(framerateChoice)
    : showSpecs.framerate

  const request: PreviewRequest = { start, end, resolution, framerate }
  const previewMatches =
    previewed !== null &&
    previewed.start === request.start &&
    previewed.end === request.end &&
    previewed.resolution === request.resolution &&
    previewed.framerate === request.framerate

  useEffect(() => {
    startRef.current?.focus()
  }, [])

  const formDirty =
    start !== DEFAULT_START ||
    end !== DEFAULT_END ||
    resolutionChoice !== DEFAULT_RESOLUTION ||
    customResolution !== '' ||
    (perScreen && framerateChoice !== rateFromShow(showSpecs.framerate)) ||
    preview !== null ||
    error !== null

  function clearPreview() {
    setPreview(null)
    setPreviewed(null)
  }

  async function runPreview() {
    setChecking(true)
    setError(null)
    try {
      const result = await previewScreenRange({
        existing_ids: existingIds,
        start,
        end,
        resolution,
        framerate,
        codecs,
      })
      setPreview(result)
      setPreviewed({ start, end, resolution, framerate })
    } catch (err) {
      setPreview(null)
      setPreviewed(null)
      setError(describeApiError(err))
    } finally {
      setChecking(false)
    }
  }

  function applyPreview() {
    if (!preview || !previewMatches || preview.create_count === 0) {
      return
    }
    onApply(
      screensFromPreview(preview, perScreen, {
        framerate: preview.framerate,
        color_space: showSpecs.color_space,
        color_range: showSpecs.color_range,
        audio_sample_rate: null,
        audio_channels: null,
      }),
    )
  }

  const summary = !preview
    ? null
    : preview.create_count === 0
      ? 'Every screen in that range is already in this show.'
      : `${preview.create_count} new. ${preview.skip_count} skipped.`

  return (
    <Modal
      title="Add a range of screens"
      onClose={onClose}
      className="screen-bulk-modal"
      backdropClose={!formDirty}
    >
      <form
        className="modal-form"
        onSubmit={(event) => {
          event.preventDefault()
          void runPreview()
        }}
      >
        <p className="modal-lead">
          Preview the ids first. Ones already in this show are skipped. Nothing is saved until
          you save the configuration.
        </p>
        <div className="screen-bulk-grid">
          <label className="field">
            <span>Start</span>
            <input
              ref={startRef}
              value={start}
              onChange={(event) => {
                setStart(event.target.value)
                clearPreview()
              }}
              aria-label="Start screen id"
              autoComplete="off"
            />
          </label>
          <label className="field">
            <span>End</span>
            <input
              value={end}
              onChange={(event) => {
                setEnd(event.target.value)
                clearPreview()
              }}
              aria-label="End screen id"
              autoComplete="off"
            />
          </label>
          <label className="field">
            <span>Resolution</span>
            <select
              value={resolutionChoice}
              onChange={(event) => {
                setResolutionChoice(event.target.value)
                clearPreview()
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
                value={customResolution}
                placeholder="3840x1080"
                aria-label="Custom resolution"
                onChange={(event) => {
                  setCustomResolution(event.target.value)
                  clearPreview()
                }}
              />
            )}
          </label>
          <label className="field">
            <span>{perScreen ? 'Frame rate' : 'Show frame rate'}</span>
            {perScreen ? (
              <select
                value={framerateChoice}
                onChange={(event) => {
                  setFramerateChoice(event.target.value)
                  clearPreview()
                }}
              >
                <option value="">N/A</option>
                {FRAMERATE_OPTIONS.map((option) => (
                  <option key={option} value={option}>
                    {option}
                  </option>
                ))}
              </select>
            ) : (
              <input
                value={showSpecs.framerate === null ? 'N/A' : String(showSpecs.framerate)}
                disabled
                aria-label="Show frame rate"
              />
            )}
          </label>
        </div>
        <div className="screen-codec-block">
          <span className="screen-codec-label">Codec defaults from Expected Specs</span>
          {codecs.length === 0 ? (
            <p className="screen-codec-empty">No codec defaults are set on this show.</p>
          ) : (
            <ul className="screen-codec-list">
              {codecs.map((codec) => (
                <li key={codec}>{codec}</li>
              ))}
            </ul>
          )}
          {!perScreen && (
            <p className="screen-codec-note">
              Frame rate and codecs stay on Expected Specs. New screens store an id, a name, and
              a resolution.
            </p>
          )}
        </div>
        {error && (
          <p className="screen-notice screen-notice-error" role="alert">
            {error}
          </p>
        )}
        {preview && previewMatches && (
          <div className="screen-preview">
            <p className="screen-preview-summary" role="status">
              {summary}
            </p>
            <PreviewList preview={preview} />
          </div>
        )}
        <div className="modal-actions">
          <button type="button" className="btn-secondary" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" className="btn-secondary" disabled={checking}>
            {checking ? 'Checking…' : 'Preview'}
          </button>
          <button
            type="button"
            className="btn-primary"
            disabled={!preview || !previewMatches || preview.create_count === 0 || checking}
            onClick={applyPreview}
          >
            {preview && previewMatches && preview.create_count > 0
              ? `Add ${preview.create_count} screens`
              : 'Add screens'}
          </button>
        </div>
      </form>
    </Modal>
  )
}
