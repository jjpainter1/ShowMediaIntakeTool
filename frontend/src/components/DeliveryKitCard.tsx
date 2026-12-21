import { useCallback, useEffect, useRef, useState, type DragEvent } from 'react'
import {
  buildDeliveryKit,
  fetchDeliveryKitPreview,
  formatSpecError,
  openPathInExplorer,
  pickFileFromServer,
  type ShowSummary,
} from '../lib/api'
import {
  deliveryKitFilename,
  deliveryKitNameProblem,
  fileBasename,
  parentFolder,
  readFileAsBase64,
  type DeliveryKitBuildResult,
  type DeliveryKitPreview,
  type ExtraKitFile,
} from '../lib/deliveryKit'
import { formatFileSize } from '../lib/format'

type DeliveryKitCardProps = {
  show: ShowSummary
  /** Changes whenever a spec document is generated, so the file list refreshes. */
  refreshKey?: string | null
}

let extraKeyCounter = 0
function nextExtraKey(): string {
  extraKeyCounter += 1
  return `extra-${extraKeyCounter}`
}

export function DeliveryKitCard({ show, refreshKey }: DeliveryKitCardProps) {
  const [preview, setPreview] = useState<DeliveryKitPreview | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [specChoice, setSpecChoice] = useState<string | null>(null)
  const [includeSpec, setIncludeSpec] = useState(true)
  const [uncheckedPatterns, setUncheckedPatterns] = useState<Set<string>>(new Set())
  const [extras, setExtras] = useState<ExtraKitFile[]>([])
  const [version, setVersion] = useState('v1')
  const [initials, setInitials] = useState('')
  const [building, setBuilding] = useState(false)
  const [buildError, setBuildError] = useState<string | null>(null)
  const [result, setResult] = useState<DeliveryKitBuildResult | null>(null)
  const [dragOver, setDragOver] = useState(false)
  const fileInputRef = useRef<HTMLInputElement | null>(null)

  const loadPreview = useCallback(async () => {
    try {
      const data = await fetchDeliveryKitPreview(show.path)
      setPreview(data)
      setLoadError(null)
      setSpecChoice((current) => {
        if (current && data.spec_docs.some((doc) => doc.path === current)) {
          return current
        }
        const latest = data.spec_docs.find((doc) => doc.latest) ?? data.spec_docs[0]
        return latest ? latest.path : null
      })
    } catch (err) {
      setLoadError(formatSpecError(err))
    }
  }, [show.path])

  useEffect(() => {
    void loadPreview()
  }, [loadPreview, refreshKey])

  const addUploads = useCallback(async (files: FileList | File[]) => {
    const list = Array.from(files)
    const added: ExtraKitFile[] = []
    for (const file of list) {
      try {
        const content = await readFileAsBase64(file)
        added.push({ key: nextExtraKey(), kind: 'upload', name: file.name, size: file.size, content_base64: content })
      } catch {
        setBuildError(`Could not read ${file.name}.`)
      }
    }
    if (added.length > 0) {
      setExtras((current) => [...current, ...added])
      setResult(null)
    }
  }, [])

  const pickExtraFromServer = useCallback(async () => {
    try {
      const picked = await pickFileFromServer(
        'Add a file to the delivery kit',
        'Images and documents|*.png;*.jpg;*.jpeg;*.pdf|All files|*.*',
      )
      if (!picked) {
        return
      }
      setExtras((current) =>
        current.some((item) => item.kind === 'path' && item.path === picked)
          ? current
          : [...current, { key: nextExtraKey(), kind: 'path', path: picked, name: fileBasename(picked), size: null }],
      )
      setResult(null)
    } catch (err) {
      setBuildError(formatSpecError(err))
    }
  }, [])

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault()
    setDragOver(false)
    if (event.dataTransfer?.files?.length) {
      void addUploads(event.dataTransfer.files)
    }
  }

  const patterns = preview?.patterns ?? []
  const specDocs = preview?.spec_docs ?? []
  const selectedPatterns = patterns.filter((p) => !uncheckedPatterns.has(p.path))
  const nameProblem = deliveryKitNameProblem(version, initials)
  const zipName = deliveryKitFilename(show.show_name, version, initials)
  const selectedCount =
    (includeSpec && specChoice ? 1 : 0) + selectedPatterns.length + extras.length

  async function handleBuild() {
    setBuilding(true)
    setBuildError(null)
    setResult(null)
    try {
      const built = await buildDeliveryKit({
        path: show.path,
        zip_filename: zipName,
        include_spec_doc: includeSpec && Boolean(specChoice),
        spec_doc_path: includeSpec && specChoice ? specChoice : null,
        include_pattern_paths: selectedPatterns.map((p) => p.path),
        extra_file_paths: extras.filter((e) => e.kind === 'path').map((e) => (e as { path: string }).path),
        extra_uploads: extras
          .filter((e) => e.kind === 'upload')
          .map((e) => ({ filename: e.name, content_base64: (e as { content_base64: string }).content_base64 })),
      })
      setResult(built)
      void loadPreview()
    } catch (err) {
      setBuildError(formatSpecError(err))
    } finally {
      setBuilding(false)
    }
  }

  async function handleOpenFolder() {
    if (!result) {
      return
    }
    try {
      await openPathInExplorer(parentFolder(result.zip_path))
    } catch (err) {
      setBuildError(formatSpecError(err))
    }
  }

  return (
    <section className="spec-panel delivery-kit" aria-labelledby="delivery-kit-title">
      <h2 id="delivery-kit-title" className="delivery-kit-title">
        Client Delivery Kit (.zip)
      </h2>
      <p className="spec-panel-hint">
        Bundle the delivery spec, exported test patterns, and extra files such as your venue
        layout render into one flat .zip in the show folder.
      </p>

      {loadError && (
        <div className="banner banner-error" role="alert">
          {loadError}
        </div>
      )}

      <div className="delivery-kit-group">
        <h3 className="delivery-kit-subtitle">Files to include</h3>
        {preview && specDocs.length === 0 && (
          <p className="delivery-kit-note">
            No delivery spec found yet. Generate the spec document above, or build the kit with
            test patterns and extra files only.
          </p>
        )}
        {specDocs.length > 0 && (
          <label className="delivery-kit-file">
            <input
              type="checkbox"
              checked={includeSpec}
              onChange={(event) => setIncludeSpec(event.target.checked)}
            />
            {specDocs.length === 1 ? (
              <span className="delivery-kit-file-name">{specDocs[0].filename}</span>
            ) : (
              <select
                className="delivery-kit-spec-select"
                aria-label="Delivery spec to include"
                value={specChoice ?? ''}
                disabled={!includeSpec}
                onChange={(event) => setSpecChoice(event.target.value)}
              >
                {specDocs.map((doc) => (
                  <option key={doc.path} value={doc.path}>
                    {doc.filename}
                    {doc.latest ? ' (latest)' : ''}
                  </option>
                ))}
              </select>
            )}
            <span className="delivery-kit-file-size">
              {formatFileSize(specDocs.find((doc) => doc.path === specChoice)?.size ?? specDocs[0].size)}
            </span>
          </label>
        )}
        {preview && patterns.length === 0 && (
          <p className="delivery-kit-note">
            No exported test patterns found yet. Export them from the Test Patterns tab to include
            them here.
          </p>
        )}
        {patterns.map((pattern) => (
          <label key={pattern.path} className="delivery-kit-file">
            <input
              type="checkbox"
              checked={!uncheckedPatterns.has(pattern.path)}
              onChange={(event) => {
                const checked = event.target.checked
                setUncheckedPatterns((current) => {
                  const next = new Set(current)
                  if (checked) {
                    next.delete(pattern.path)
                  } else {
                    next.add(pattern.path)
                  }
                  return next
                })
              }}
            />
            <span className="delivery-kit-file-name">{pattern.filename}</span>
            <span className="delivery-kit-file-size">{formatFileSize(pattern.size)}</span>
          </label>
        ))}
      </div>

      <div className="delivery-kit-group">
        <h3 className="delivery-kit-subtitle">Extra files (optional)</h3>
        <div
          className={'delivery-kit-dropzone' + (dragOver ? ' is-dragover' : '')}
          onDragOver={(event) => {
            event.preventDefault()
            setDragOver(true)
          }}
          onDragLeave={() => setDragOver(false)}
          onDrop={handleDrop}
        >
          <span>Drag and drop files here, such as a venue layout render .png or .pdf</span>
          <div className="delivery-kit-dropzone-actions">
            <button type="button" className="btn-secondary" onClick={() => fileInputRef.current?.click()}>
              Choose files
            </button>
            <button type="button" className="btn-secondary" onClick={() => void pickExtraFromServer()}>
              Pick from disk
            </button>
          </div>
          <input
            ref={fileInputRef}
            type="file"
            multiple
            hidden
            aria-label="Choose extra files for the delivery kit"
            onChange={(event) => {
              if (event.target.files?.length) {
                void addUploads(event.target.files)
              }
              event.target.value = ''
            }}
          />
        </div>
        {extras.length > 0 && (
          <ul className="delivery-kit-chips">
            {extras.map((extra) => (
              <li key={extra.key} className="delivery-kit-chip">
                <span className="delivery-kit-chip-name">{extra.name}</span>
                {extra.size !== null && (
                  <span className="delivery-kit-file-size">{formatFileSize(extra.size)}</span>
                )}
                <button
                  type="button"
                  className="delivery-kit-chip-remove"
                  aria-label={`Remove ${extra.name}`}
                  onClick={() => setExtras((current) => current.filter((item) => item.key !== extra.key))}
                >
                  x
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="delivery-kit-group delivery-kit-naming">
        <label className="field">
          <span>Version</span>
          <input value={version} onChange={(event) => setVersion(event.target.value)} placeholder="v1" />
        </label>
        <label className="field">
          <span>Initials (optional)</span>
          <input value={initials} onChange={(event) => setInitials(event.target.value)} placeholder="JJ" />
        </label>
        <p className="delivery-kit-filename">
          Output: <code>{zipName}</code>
        </p>
      </div>
      {nameProblem && <p className="config-field-error">{nameProblem}</p>}

      <button
        type="button"
        className="btn-primary"
        disabled={building || selectedCount === 0 || Boolean(nameProblem)}
        onClick={() => void handleBuild()}
      >
        {building ? 'Building...' : 'Build Delivery Kit (.zip)'}
      </button>

      {buildError && (
        <div className="banner banner-error" role="alert">
          {buildError}
        </div>
      )}

      {result && (
        <div className="spec-result spec-result-success delivery-kit-result" role="status">
          <p className="spec-result-title">
            Delivery kit built with {result.file_count} {result.file_count === 1 ? 'file' : 'files'} (
            {formatFileSize(result.total_bytes)})
          </p>
          <input className="spec-path-input" type="text" readOnly value={result.zip_path} aria-label="Delivery kit path" />
          <p className="delivery-kit-included">Includes: {result.included_files.join(', ')}</p>
          <div className="spec-actions">
            <button type="button" className="btn-secondary" onClick={() => void handleOpenFolder()}>
              Open folder
            </button>
          </div>
        </div>
      )}
    </section>
  )
}
