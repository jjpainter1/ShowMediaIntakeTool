export function formatFileSize(bytes: number): string {
  // Never show "Infinity GB" or "NaN B": anything that is not a real size reads as 0 B.
  if (!Number.isFinite(bytes) || bytes <= 0) {
    return '0 B'
  }
  if (bytes < 1024) {
    return `${bytes} B`
  }
  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KB`
  }
  if (bytes < 1024 * 1024 * 1024) {
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
  }
  return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} GB`
}

export function formatVersionLine(
  versions: { version: number; date: string }[],
): string {
  return versions
    .map((v) => `v${String(v.version).padStart(2, '0')} (${v.date})`)
    .join(', ')
}
