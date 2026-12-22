import { useCallback, useEffect, useState } from 'react'
import { DeliveryKitCard } from '../components/DeliveryKitCard'
import {
  fetchNextSpecVersion,
  formatSpecError,
  generateSpec,
  openSpecFile,
  type ShowSummary,
  type SpecSheetOptions,
} from '../lib/api'
import { specDocFilename } from '../lib/specDoc'

type SpecViewProps = {
  show: ShowSummary
}

type SpecPhase = 'idle' | 'generating' | 'success' | 'error'

const SPEC_OPTION_ITEMS: { key: keyof SpecSheetOptions; label: string }[] = [
  { key: 'folder_structure', label: 'Folder Structure' },
  { key: 'naming_convention', label: 'Naming Convention' },
  { key: 'test_render', label: 'Test Render Requirement' },
  { key: 'screen_notes_column', label: 'Screen Notes Column' },
]

export function SpecView({ show }: SpecViewProps) {
  const [phase, setPhase] = useState<SpecPhase>('idle')
  const [outputPath, setOutputPath] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [opening, setOpening] = useState(false)
  const [version, setVersion] = useState('v1')
  const [initials, setInitials] = useState('')
  const [options, setOptions] = useState<SpecSheetOptions>({
    folder_structure: true,
    naming_convention: true,
    test_render: true,
    screen_notes_column: true,
  })

  useEffect(() => {
    let cancelled = false
    fetchNextSpecVersion(show.path)
      .then((info) => {
        if (!cancelled && info.next_version) {
          setVersion(info.next_version)
        }
      })
      .catch(() => {
        // Keep v1 when the suggestion is unavailable.
      })
    return () => {
      cancelled = true
    }
  }, [show.path])

  const versionInvalid = !/^v?\s*\d+$/i.test(version.trim()) || /^v?\s*0+$/i.test(version.trim())
  const outputName = specDocFilename(show.show_name, version, initials)

  const handleGenerate = useCallback(async () => {
    setPhase('generating')
    setError(null)
    setOutputPath(null)
    try {
      const result = await generateSpec(show.path, { version, initials, options })
      setOutputPath(result.output_path)
      setPhase('success')
      if (result.next_version) {
        setVersion(result.next_version)
      }
    } catch (err) {
      setError(formatSpecError(err))
      setPhase('error')
    }
  }, [show.path, version, initials, options])

  const handleOpenFile = useCallback(async () => {
    if (!outputPath) {
      return
    }
    setOpening(true)
    setError(null)
    try {
      await openSpecFile(outputPath)
    } catch (err) {
      setError(formatSpecError(err))
    } finally {
      setOpening(false)
    }
  }, [outputPath])

  function handleReset() {
    setPhase('idle')
    setOutputPath(null)
    setError(null)
  }

  const generating = phase === 'generating'

  return (
    <div className="spec-view">
      <header className="spec-header">
        <h1>Generate Spec Document</h1>
        <p className="spec-lead">
          Generate a delivery specification document for vendors and content creators based on
          the current show configuration saved on disk.
        </p>
      </header>

      {phase === 'success' && outputPath && (
        <section className="spec-result spec-result-success" role="status">
          <p className="spec-result-title">✓ Spec document generated successfully</p>
          <label className="spec-path-label" htmlFor="spec-output-path">
            Output file
          </label>
          <input
            id="spec-output-path"
            className="spec-path-input"
            type="text"
            readOnly
            value={outputPath}
          />
          <div className="spec-actions">
            <button
              type="button"
              className="btn-primary"
              disabled={opening}
              onClick={() => void handleOpenFile()}
            >
              {opening ? 'Opening…' : '📂 Open File'}
            </button>
            <button type="button" className="btn-secondary" onClick={handleReset}>
              Generate Another
            </button>
          </div>
        </section>
      )}

      {phase === 'error' && error && (
        <section className="spec-result spec-result-error" role="alert">
          <p className="spec-result-title">Spec generation failed</p>
          <p className="spec-error-message">{error}</p>
        </section>
      )}

      {(phase === 'idle' || phase === 'error' || phase === 'generating') && (
        <section className="spec-panel">
          <div className="spec-options" aria-labelledby="spec-options-title">
            <h3 id="spec-options-title" className="spec-options-title">
              Spec Sheet Options
            </h3>
            <div className="spec-options-pills">
              {SPEC_OPTION_ITEMS.map((item) => (
                <label
                  key={item.key}
                  className={'spec-option-pill' + (options[item.key] ? ' is-on' : '')}
                >
                  <input
                    type="checkbox"
                    checked={options[item.key]}
                    onChange={(event) => {
                      const checked = event.target.checked
                      setOptions((current) => ({ ...current, [item.key]: checked }))
                    }}
                  />
                  <span>{item.label}</span>
                </label>
              ))}
            </div>
            <p className="spec-panel-hint">
              Uncheck a section to leave it out of the spec sheet. Any Technical Specification set
              to N/A is left out automatically.
            </p>
          </div>

          <div className="spec-version-row">
            <label className="field spec-version-field">
              <span>Version</span>
              <input
                value={version}
                onChange={(event) => setVersion(event.target.value)}
                placeholder="v1"
              />
            </label>
            <label className="field spec-version-field">
              <span>Initials (optional)</span>
              <input
                value={initials}
                onChange={(event) => setInitials(event.target.value)}
                placeholder="JJ"
              />
            </label>
          </div>
          {versionInvalid && (
            <p className="config-field-error">Version must be v1, v2, v3, and so on.</p>
          )}
          <p className="spec-panel-hint spec-output-preview">
            Output: <code>{outputName}</code> in the show folder. The version moves up
            automatically after each document is generated.
          </p>
          <button
            type="button"
            className="btn-primary spec-generate-btn"
            disabled={generating || versionInvalid}
            onClick={() => void handleGenerate()}
          >
            {generating ? 'Generating…' : '⎘ Generate Document'}
          </button>
        </section>
      )}

      <DeliveryKitCard show={show} refreshKey={outputPath} />

      {phase === 'success' && error && (
        <div className="banner banner-error" role="alert">
          {error}
        </div>
      )}
    </div>
  )
}
