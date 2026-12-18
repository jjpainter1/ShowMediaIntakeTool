import { openPathInExplorer } from '../../lib/api'
import { Banner } from '../Banner'
import { Modal } from '../Modal'
import type { ExportFeedback } from './useTestPatternExport'

export function ExportTestPatternsFeedback({
  pendingFiles,
  feedback,
  onConfirm,
  onCancel,
  onDismissFeedback,
}: {
  pendingFiles: string[] | null
  feedback: ExportFeedback | null
  onConfirm: (mode: 'replace' | 'skip') => void
  onCancel: () => void
  onDismissFeedback: () => void
}) {
  return (
    <>
      {feedback && feedback.kind === 'error' && (
        <Banner icon="⚠" onDismiss={onDismissFeedback}>
          {feedback.message}
          {feedback.details && feedback.details.length > 0 && (
            <div style={{ marginTop: 4 }}>{feedback.details.join(' ')}</div>
          )}
        </Banner>
      )}
      {feedback && feedback.kind === 'success' && (
        <Banner icon="✓" onDismiss={onDismissFeedback}>
          {feedback.exported > 0
            ? `Exported ${feedback.exported} test pattern${feedback.exported === 1 ? '' : 's'} to Media\\_REFERENCE\\TestPatterns.`
            : 'No new test patterns were written.'}
          {feedback.skipped > 0 ? ` Skipped ${feedback.skipped} existing.` : ''}
          {feedback.failed.length > 0 ? ` ${feedback.failed.length} failed: ${feedback.failed[0]}` : ''}
          {' '}
          <button
            type="button"
            className="banner-link"
            onClick={() => void openPathInExplorer(feedback.folder)}
          >
            Open folder
          </button>
        </Banner>
      )}
      {pendingFiles && (
        <Modal
          title="Replace existing test patterns?"
          onClose={onCancel}
          backdropClose={false}
        >
          <p>
            {pendingFiles.length === 1
              ? 'This test pattern already exists in Media\\_REFERENCE\\TestPatterns:'
              : `${pendingFiles.length} test patterns already exist in Media\\_REFERENCE\\TestPatterns:`}
          </p>
          <ul style={{ margin: '8px 0 12px', paddingLeft: 20 }}>
            {pendingFiles.map((name) => (
              <li key={name}>
                <code>{name}</code>
              </li>
            ))}
          </ul>
          <p>Replace overwrites the existing files directly.</p>
          <div className="modal-actions" style={{ display: 'flex', gap: 8, justifyContent: 'flex-end', marginTop: 16 }}>
            <button type="button" className="btn-secondary" onClick={onCancel}>
              Cancel
            </button>
            <button type="button" className="btn-secondary" onClick={() => onConfirm('skip')}>
              Skip existing
            </button>
            <button type="button" className="btn-primary" onClick={() => onConfirm('replace')}>
              Replace
            </button>
          </div>
        </Modal>
      )}
    </>
  )
}
