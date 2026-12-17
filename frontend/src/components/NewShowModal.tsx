import { useEffect, useState } from 'react'
import { pickFolder } from '../lib/folderPicker'
import { checkShowFolderName, describeApiError, type ShowFolderNameCheck } from '../lib/api'
import { isFilenameSafe, isValidDate } from '../lib/configValidation'
import { displayedFolderName, nextFolderOverride, todayIsoDate } from '../lib/showFolder'
import { ShowDateField } from './ShowDateField'
import { Modal } from './Modal'

type NewShowModalProps = {
  defaultParentPath: string
  loading: boolean
  /** folderName null = use the default YYYYMMDD_ShowName folder name. */
  onCreate: (parentPath: string, showName: string, showDate: string, folderName: string | null) => void
  onClose: () => void
}

const FOLDER_CHECK_DELAY_MS = 200

export function NewShowModal({
  defaultParentPath,
  loading,
  onCreate,
  onClose,
}: NewShowModalProps) {
  const [parentPath, setParentPath] = useState(defaultParentPath)
  const [showName, setShowName] = useState('')
  const [showDate, setShowDate] = useState(todayIsoDate)
  const [nameError, setNameError] = useState<string | null>(null)
  const [dateError, setDateError] = useState<string | null>(null)
  // null = automatic (follows Show Date + Show Name); a string = the operator's own name.
  const [folderOverride, setFolderOverride] = useState<string | null>(null)
  const [folderCheck, setFolderCheck] = useState<ShowFolderNameCheck | null>(null)

  // Folder-name rules live in the backend (modules/setup.py); ask it as the operator types.
  useEffect(() => {
    let cancelled = false
    const handle = window.setTimeout(() => {
      checkShowFolderName(showName, showDate, folderOverride)
        .then((result) => {
          if (!cancelled) {
            setFolderCheck(result)
          }
        })
        .catch((err: unknown) => {
          if (!cancelled) {
            setFolderCheck({
              default_folder_name: null,
              folder_name: folderOverride,
              valid: false,
              field: null,
              error: describeApiError(err),
            })
          }
        })
    }, FOLDER_CHECK_DELAY_MS)
    return () => {
      cancelled = true
      window.clearTimeout(handle)
    }
  }, [showName, showDate, folderOverride])

  const autoFolderName = folderCheck?.default_folder_name ?? null
  const folderValue = displayedFolderName(folderOverride, autoFolderName)
  const isCustomFolder = folderOverride !== null
  const folderError =
    folderCheck && !folderCheck.valid && (folderCheck.field === 'folder_name' || folderCheck.field === null)
      ? folderCheck.error
      : null
  const folderPreview = folderError ? null : folderValue.trim() ? folderValue : null

  async function browseParent() {
    const selected = await pickFolder('Select parent folder for new show')
    if (selected) {
      setParentPath(selected)
    }
  }

  function handleSubmit(event: React.FormEvent) {
    event.preventDefault()
    const trimmedName = showName.trim()
    let valid = true

    if (!trimmedName) {
      setNameError('Show name is required')
      valid = false
    } else if (!isFilenameSafe(trimmedName)) {
      setNameError('Only letters, digits, hyphens, and underscores')
      valid = false
    } else {
      setNameError(null)
    }

    if (!isValidDate(showDate)) {
      setDateError('Pick a valid show date')
      valid = false
    } else {
      setDateError(null)
    }

    if (!valid || !parentPath.trim() || folderError) {
      return
    }

    // The backend validates the custom folder name again before creating anything.
    onCreate(parentPath.trim(), trimmedName, showDate, folderOverride)
  }

  return (
    <Modal title="Create New Show" onClose={onClose}>
      <form className="modal-form" onSubmit={handleSubmit}>
        <label className="field">
          <span>Parent folder</span>
          <div className="field-row">
            <input
              type="text"
              value={parentPath}
              onChange={(event) => setParentPath(event.target.value)}
              placeholder="D:\Shows"
            />
            <button type="button" className="btn-secondary" onClick={() => void browseParent()}>
              Browse
            </button>
          </div>
        </label>
        <label className="field">
          <span>Show Name</span>
          <input
            type="text"
            value={showName}
            onChange={(event) => {
              setShowName(event.target.value)
              setNameError(null)
            }}
            placeholder="Gala"
            autoFocus
          />
          {nameError && <span className="config-field-error">{nameError}</span>}
        </label>
        <ShowDateField
          value={showDate}
          onChange={(value) => {
            setShowDate(value)
            setDateError(null)
          }}
          error={dateError ?? undefined}
        />
        <div className="field">
          <div className="field-label-row">
            <label htmlFor="new-show-folder-name">Folder Name</label>
            {isCustomFolder && (
              <button
                type="button"
                className="btn-link"
                onClick={() => setFolderOverride(null)}
                title="Go back to the automatic ShowDate_ShowName folder name"
              >
                ↺ Use automatic name
              </button>
            )}
          </div>
          <input
            id="new-show-folder-name"
            type="text"
            value={folderValue}
            onChange={(event) => setFolderOverride(nextFolderOverride(event.target.value, autoFolderName))}
            placeholder="YYYYMMDD_ShowName"
            aria-invalid={folderError ? true : undefined}
            className={folderError ? 'is-invalid' : undefined}
            spellCheck={false}
          />
          <span className="field-hint">
            {isCustomFolder
              ? 'Custom folder name. Show Name and Show Date are still saved in the show config.'
              : 'Automatic: ShowDate_ShowName, so show folders sort by date. Type here to use your own name.'}
          </span>
          {folderError && <span className="config-field-error">{folderError}</span>}
        </div>
        {folderPreview && (
          <p className="modal-info">
            Folder will be created as: <code>{folderPreview}</code>
          </p>
        )}
        <div className="modal-actions">
          <button type="button" className="btn-secondary" onClick={onClose} disabled={loading}>
            Cancel
          </button>
          <button
            type="submit"
            className="btn-primary"
            disabled={loading || !showName.trim() || !isValidDate(showDate) || Boolean(folderError)}
          >
            {loading ? 'Creating…' : 'Create'}
          </button>
        </div>
      </form>
    </Modal>
  )
}
