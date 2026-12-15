import { useRef, type ReactNode } from 'react'

type ModalProps = {
  title: string
  children: ReactNode
  onClose: () => void
  className?: string
  /** When false, a click on the dimmed page leaves the dialog open. */
  backdropClose?: boolean
}

export function Modal({
  title,
  children,
  onClose,
  className,
  backdropClose = true,
}: ModalProps) {
  const backdropDown = useRef(false)
  return (
    <div
      className="modal-backdrop"
      role="presentation"
      onMouseDown={(event) => {
        backdropDown.current = event.target === event.currentTarget
      }}
      onMouseUp={(event) => {
        const close =
          backdropClose && backdropDown.current && event.target === event.currentTarget
        backdropDown.current = false
        if (close) {
          onClose()
        }
      }}
    >
      <div
        className={className ? `modal ${className}` : 'modal'}
        role="dialog"
        aria-modal="true"
        aria-labelledby="modal-title"
        onMouseDown={(event) => event.stopPropagation()}
        onKeyDown={(event) => {
          if (event.key === 'Escape') {
            event.preventDefault()
            event.stopPropagation()
            onClose()
          }
        }}
      >
        <header className="modal-header">
          <h2 id="modal-title">{title}</h2>
          <button type="button" className="btn-ghost" onClick={onClose} aria-label="Close">
            ✕
          </button>
        </header>
        <div className="modal-body">{children}</div>
      </div>
    </div>
  )
}
