export function todayIsoDate(): string {
  const date = new Date()
  const year = date.getFullYear()
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

/**
 * Folder name shown in the Create New Show form. A custom name the operator
 * typed always wins; otherwise the backend's YYYYMMDD_ShowName default.
 */
export function displayedFolderName(custom: string | null, auto: string | null): string {
  if (custom !== null) {
    return custom
  }
  return auto ?? ''
}

/**
 * Next custom-name state after the operator edits the field. Typing the exact
 * automatic name again switches back to automatic mode so it keeps following
 * the show name and date.
 */
export function nextFolderOverride(typed: string, auto: string | null): string | null {
  if (auto !== null && typed === auto) {
    return null
  }
  return typed
}
