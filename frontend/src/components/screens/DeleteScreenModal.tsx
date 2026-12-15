import { useEffect, useRef } from 'react'
import { Modal } from '../Modal'
import { deleteScreenMessage, screenLabel, type ScreenDraft } from './screenList'

type DeleteScreenModalProps = {
  screen: ScreenDraft
  onCancel: () => void
  onConfirm: () => void
}

export function DeleteScreenModal({ screen, onCancel, onConfirm }: DeleteScreenModalProps) {
  const cancelRef = useRef<HTMLButtonElement>(null)
  const label = screenLabel(screen)

  useEffect(() => {
    cancelRef.current?.focus()
  }, [])

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        onCancel()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onCancel])

  return (
    <Modal title="Delete screen" onClose={onCancel}>
      <p className="modal-lead">{deleteScreenMessage(screen)}</p>
      <div className="modal-actions">
        <button
          ref={cancelRef}
          type="button"
          className="btn-secondary"
          onClick={onCancel}
        >
          Cancel
        </button>
        <button
          type="button"
          className="btn-danger"
          onClick={onConfirm}
        >
          Delete {label}
        </button>
      </div>
    </Modal>
  )
}
