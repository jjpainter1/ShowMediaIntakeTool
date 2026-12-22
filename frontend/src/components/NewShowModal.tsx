import { useMemo, useState } from 'react'
import { pickFolder } from '../lib/folderPicker'
import { folderNameProblem, isShowNameSafe, isValidDate } from '../lib/configValidation'
import { buildShowFolderName, todayIsoDate } from '../lib/showFolder'
import { ShowDateField } from './ShowDateField'
import { Modal } from './Modal'

type NewShowModalProps = {
  defaultParentPath: string
  loading: boolean
  onCreate: (parentPath: string, showName: string, showDate: string, folderName?: string) => void
  onClose: () => void
}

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
  const [folderDraft, setFolderDraft] = useState('')
  const [folderNameDirty, setFolderNameDirty] = useState(false)
  const [folderError, setFolderError] = useState<string | null>(null)

  const folderPreview = useMemo(() => {
    const trimmed = showName.trim()
    if (!trimmed || !isValidDate(showDate)) {
      return null
    }
    return buildShowFolderName(trimmed, showDate)
  }, [showName, showDate])

  const folderName = folderNameDirty ? folderDraft : (folderPreview ?? '')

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
    } else if (!isShowNameSafe(trimmedName)) {
      setNameError('Only letters, digits, spaces, hyphens, and underscores')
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

    const trimmedFolder = folderName.trim()
    if (folderNameDirty) {
      const problem = folderNameProblem(trimmedFolder)
      setFolderError(problem)
      if (problem) valid = false
    } else {
      setFolderError(null)
    }

    if (!valid || !parentPath.trim()) {
      return
    }

    onCreate(
      parentPath.trim(),
      trimmedName,
      showDate,
      folderNameDirty && trimmedFolder !== folderPreview ? trimmedFolder : undefined,
    )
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
          <div className="folder-name-label-row">
            <label htmlFor="new-show-folder-name">Folder Name</label>
            {folderNameDirty && (
              <button
                type="button"
                className="folder-name-reset"
                onClick={() => {
                  setFolderNameDirty(false)
                  setFolderDraft('')
                  setFolderError(null)
                }}
              >
                Reset
              </button>
            )}
          </div>
          <input
            id="new-show-folder-name"
            type="text"
            value={folderName}
            placeholder="ShowName_YYYY-MM-DD"
            onChange={(event) => {
              setFolderDraft(event.target.value)
              setFolderNameDirty(true)
              setFolderError(null)
            }}
          />
          <span className="field-hint">Auto-filled from Show Name and Show Date, or edit directly</span>
          {folderError && <span className="config-field-error">{folderError}</span>}
        </div>
        <div className="modal-actions">
          <button type="button" className="btn-secondary" onClick={onClose} disabled={loading}>
            Cancel
          </button>
          <button
            type="submit"
            className="btn-primary"
            disabled={loading || !showName.trim() || !isValidDate(showDate)}
          >
            {loading ? 'Creating…' : 'Create'}
          </button>
        </div>
      </form>
    </Modal>
  )
}
