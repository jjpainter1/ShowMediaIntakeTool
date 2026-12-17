import { useCallback, useEffect, useState } from 'react'
import {
  fetchSpecStatus,
  formatSpecError,
  generateSpec,
  openPathInExplorer,
  openSpecFile,
  type ShowSummary,
  type SpecDocStatus,
} from '../lib/api'
import { describeSpecStatus } from '../lib/specStatus'

type SpecViewProps = {
  show: ShowSummary
}

type SpecPhase = 'idle' | 'generating' | 'success' | 'error'

export function SpecView({ show }: SpecViewProps) {
  const [phase, setPhase] = useState<SpecPhase>('idle')
  const [error, setError] = useState<string | null>(null)
  const [opening, setOpening] = useState<'file' | 'folder' | null>(null)
  const [status, setStatus] = useState<SpecDocStatus | null>(null)
  const [statusError, setStatusError] = useState<string | null>(null)
  const [statusLoading, setStatusLoading] = useState(true)

  const loadStatus = useCallback(async (showPath: string) => {
    setStatusLoading(true)
    try {
      const next = await fetchSpecStatus(showPath)
      setStatus(next)
      setStatusError(null)
      return next
    } catch (err) {
      setStatus(null)
      setStatusError(formatSpecError(err))
      return null
    } finally {
      setStatusLoading(false)
    }
  }, [])

  // Load on open and whenever the operator switches shows.
  useEffect(() => {
    // SpecView remounts when the operator switches shows, so state starts fresh.
    let cancelled = false
    fetchSpecStatus(show.path)
      .then((next) => {
        if (!cancelled) {
          setStatus(next)
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setStatusError(formatSpecError(err))
        }
      })
      .finally(() => {
        if (!cancelled) {
          setStatusLoading(false)
        }
      })
    return () => {
      cancelled = true
    }
  }, [show.path])

  const handleGenerate = useCallback(async () => {
    setPhase('generating')
    setError(null)
    try {
      await generateSpec(show.path)
      await loadStatus(show.path)
      setPhase('success')
    } catch (err) {
      setError(formatSpecError(err))
      setPhase('error')
    }
  }, [show.path, loadStatus])

  const handleOpen = useCallback(
    async (target: 'file' | 'folder') => {
      if (!status?.exists) {
        return
      }
      setOpening(target)
      setError(null)
      try {
        if (target === 'file') {
          await openSpecFile(status.path)
        } else {
          // Opens Explorer with the .docx selected.
          await openPathInExplorer(status.path)
        }
      } catch (err) {
        setError(formatSpecError(err))
        // The file may have been moved or deleted outside the app.
        void loadStatus(show.path)
      } finally {
        setOpening(null)
      }
    },
    [status, show.path, loadStatus],
  )

  const generating = phase === 'generating'
  const view = describeSpecStatus(status, `${show.show_name}_DeliverySpec.docx`)

  return (
    <div className="spec-view">
      <header className="spec-header">
        <h1>Generate Spec Document</h1>
        <p className="spec-lead">
          Generate a delivery specification document for vendors and content creators based on
          the current show configuration saved on disk.
        </p>
      </header>

      {phase === 'success' && (
        <div className="banner banner-success spec-success-banner" role="status">
          ✓ Spec document generated successfully
        </div>
      )}

      {phase === 'error' && error && (
        <section className="spec-result spec-result-error" role="alert">
          <p className="spec-result-title">Spec generation failed</p>
          <p className="spec-error-message">{error}</p>
        </section>
      )}

      {statusLoading && !status ? (
        <section className="spec-panel spec-status-loading" aria-busy="true">
          <p className="spec-panel-hint">Checking the show folder for an existing spec document…</p>
        </section>
      ) : (
        view.exists &&
        status && (
          <section className="spec-result spec-result-success spec-existing" aria-live="polite">
            <p className="spec-result-title">📄 {view.headline}</p>
            {view.details && <p className="spec-existing-details">{view.details}</p>}
            <label className="spec-path-label" htmlFor="spec-output-path">
              Location
            </label>
            <input
              id="spec-output-path"
              className="spec-path-input"
              type="text"
              readOnly
              value={status.path}
            />
            <div className="spec-actions">
              <button
                type="button"
                className="btn-primary"
                disabled={opening !== null}
                onClick={() => void handleOpen('file')}
              >
                {opening === 'file' ? 'Opening…' : '📂 Open Document'}
              </button>
              <button
                type="button"
                className="btn-secondary"
                disabled={opening !== null}
                onClick={() => void handleOpen('folder')}
              >
                {opening === 'folder' ? 'Opening…' : '📁 Show in Folder'}
              </button>
            </div>
          </section>
        )
      )}

      {statusError && (
        <div className="banner banner-error" role="alert">
          Couldn't check for an existing spec document: {statusError}
        </div>
      )}

      <section className="spec-panel">
        <p className="spec-panel-hint">
          {view.exists ? (
            <>⚠ {view.overwriteNote}</>
          ) : (
            <>
              {view.headline} Output: <code>{status?.filename ?? `${show.show_name}_DeliverySpec.docx`}</code>{' '}
              in the show folder.
            </>
          )}
        </p>
        <button
          type="button"
          className="btn-primary spec-generate-btn"
          disabled={generating || statusLoading}
          onClick={() => void handleGenerate()}
        >
          {generating ? 'Generating…' : `⎘ ${view.actionLabel}`}
        </button>
      </section>

      {phase !== 'error' && error && (
        <div className="banner banner-error" role="alert">
          {error}
        </div>
      )}
    </div>
  )
}
