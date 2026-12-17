import type { SpecDocStatus } from './api'
import { formatFileSize } from './format'

export type SpecStatusView = {
  exists: boolean
  headline: string
  details: string | null
  actionLabel: string
  overwriteNote: string
}

/** "Dec 17, 2026, 10:45 AM" in the operator's locale, or null if unreadable. */
export function formatGeneratedAt(iso: string | null, locale?: string): string | null {
  if (!iso) {
    return null
  }
  const when = new Date(iso)
  if (Number.isNaN(when.getTime())) {
    return null
  }
  return when.toLocaleString(locale, { dateStyle: 'medium', timeStyle: 'short' })
}

/** Plain-English summary of the spec doc on disk for the Spec Doc tab. */
export function describeSpecStatus(
  status: SpecDocStatus | null,
  expectedFilename: string,
  locale?: string,
): SpecStatusView {
  if (!status || !status.exists) {
    const filename = status?.filename ?? expectedFilename
    return {
      exists: false,
      headline: 'No spec document has been generated for this show yet.',
      details: null,
      actionLabel: 'Generate Document',
      overwriteNote: `Saves ${filename} in the show folder.`,
    }
  }
  const pieces: string[] = []
  if (status.size_bytes !== null) {
    pieces.push(formatFileSize(status.size_bytes))
  }
  const when = formatGeneratedAt(status.modified_at, locale)
  if (when) {
    pieces.push(`last generated ${when}`)
  }
  return {
    exists: true,
    headline: `A spec document already exists: ${status.filename}`,
    details: pieces.length ? pieces.join(' · ') : null,
    actionLabel: 'Regenerate Document',
    overwriteNote: `Regenerating replaces ${status.filename} with one built from the current saved config.`,
  }
}
