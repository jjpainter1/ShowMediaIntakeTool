/** Helpers for the Client Delivery Kit (.zip) card on the Spec Doc tab. */

export type DeliveryKitFile = {
  path: string
  filename: string
  size: number
  mtime: string
  latest?: boolean
}

export type DeliveryKitPreview = {
  show_name: string
  show_path: string
  spec_docs: DeliveryKitFile[]
  patterns: DeliveryKitFile[]
  pattern_folder: string
  kits: DeliveryKitFile[]
  default_zip_filename: string
}

export type DeliveryKitBuildResult = {
  zip_path: string
  zip_filename: string
  file_count: number
  total_bytes: number
  included_files: string[]
}

export type ExtraKitFile =
  | { key: string; kind: 'path'; path: string; name: string; size: number | null }
  | { key: string; kind: 'upload'; name: string; size: number; content_base64: string }

const INVALID_FILENAME_CHARS = /[<>:"/\\|?*\u0000-\u001f]/g

/** Replace characters Windows does not allow in file names with underscores. */
export function sanitizeFilenamePart(text: string): string {
  return text.replace(INVALID_FILENAME_CHARS, '_').trim().replace(/[ .]+$/, '')
}

/** Live preview of the output zip name, matching the backend default. */
export function deliveryKitFilename(showName: string, version: string, initials: string): string {
  const name = sanitizeFilenamePart(showName) || 'Show'
  const ver = sanitizeFilenamePart(version) || 'v1'
  const ini = sanitizeFilenamePart(initials)
  return ini ? `${name}_DeliveryKit_${ver}_${ini}.zip` : `${name}_DeliveryKit_${ver}.zip`
}

/** Plain-English problem with the version or initials, or null when fine. */
export function deliveryKitNameProblem(version: string, initials: string): string | null {
  if (/[\\/]/.test(version) || /[\\/]/.test(initials)) {
    return 'Version and initials cannot contain slashes.'
  }
  return null
}

export function fileBasename(path: string): string {
  const parts = path.replace(/\\/g, '/').split('/')
  return parts[parts.length - 1] || path
}

export function parentFolder(path: string): string {
  const idx = Math.max(path.lastIndexOf('/'), path.lastIndexOf('\\'))
  return idx > 0 ? path.slice(0, idx) : path
}

/** Read a dropped or picked browser File as base64 (without the data: prefix). */
export function readFileAsBase64(file: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onerror = () => reject(reader.error ?? new Error('Could not read file'))
    reader.onload = () => {
      const result = typeof reader.result === 'string' ? reader.result : ''
      const comma = result.indexOf(',')
      resolve(comma >= 0 ? result.slice(comma + 1) : result)
    }
    reader.readAsDataURL(file)
  })
}
