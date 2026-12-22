import { sanitizeFilenamePart } from './deliveryKit'

/** Normalize a typed spec version ('2', 'v2', 'V02') to 'v2'. Returns null when invalid. */
export function normalizeSpecVersion(version: string): string | null {
  let text = version.trim()
  if (/^v/i.test(text)) {
    text = text.slice(1).trim()
  }
  if (!/^\d+$/.test(text)) {
    return null
  }
  const number = Number(text)
  if (number < 1 || number > 9999) {
    return null
  }
  return `v${number}`
}

/** Live preview of the spec document file name, matching the backend. */
export function specDocFilename(showName: string, version: string, initials: string): string {
  const ver = normalizeSpecVersion(version) ?? (version.trim() || 'v1')
  const ini = sanitizeFilenamePart(initials).replace(/\s+/g, '')
  const base = `${showName}_DeliverySpec_${ver}`
  return ini ? `${base}_${ini}.docx` : `${base}.docx`
}

/** The version after the given one, e.g. v1 -> v2. */
export function bumpSpecVersion(version: string): string {
  const normalized = normalizeSpecVersion(version)
  if (!normalized) {
    return version
  }
  return `v${Number(normalized.slice(1)) + 1}`
}
