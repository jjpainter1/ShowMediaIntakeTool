import type { ScreenIssue, ScreenValidation } from '../../lib/api'
import type { FieldErrors } from '../../lib/configValidation'

/** What the Config editor knows about the screen list right now.

The rules live in Python (modules/config.py screen_issues). This file only
turns the backend's answer into field keys the cards already read.
*/
export type ScreenCheck =
  | { state: 'idle' }
  | { state: 'checking' }
  | {
      state: 'done'
      errors: FieldErrors
      warnings: FieldErrors
      summary: string[]
      /** Row keys (client uids) of the list that was checked, in order. */
      rowKeys?: string[]
    }
  | { state: 'unavailable'; message: string }

export function screenIssueKey(issue: Pick<ScreenIssue, 'index' | 'field'>): string {
  if (issue.index === null || issue.field === 'screens') {
    return issue.index === null ? 'screens' : `screen_${issue.index}_id`
  }
  return `screen_${issue.index}_${issue.field}`
}

function rowLabel(issue: ScreenIssue, ids: readonly string[]): string {
  if (issue.index === null) {
    return 'Screens'
  }
  const id = ids[issue.index]?.trim()
  return id ? `Row ${issue.index + 1} (${id})` : `Row ${issue.index + 1}`
}

/** Map a validate response onto card field keys and a short summary list. */
export function screenCheckFromResult(
  result: ScreenValidation,
  ids: readonly string[],
): Extract<ScreenCheck, { state: 'done' }> {
  const errors: FieldErrors = {}
  const warnings: FieldErrors = {}
  const summary: string[] = []
  for (const issue of result.errors) {
    const key = screenIssueKey(issue)
    if (!(key in errors)) {
      errors[key] = issue.message
    }
    summary.push(`${rowLabel(issue, ids)}: ${issue.message}`)
  }
  for (const issue of result.warnings) {
    const key = screenIssueKey(issue)
    if (!(key in warnings) && !(key in errors)) {
      warnings[key] = issue.message
    }
  }
  return { state: 'done', errors, warnings, summary }
}

export function screenCheckBlocksSave(check: ScreenCheck): boolean {
  return check.state === 'done' && check.summary.length > 0
}

/** The summary near Save shows a few problems, then a count of the rest. */
export function summaryLines(summary: readonly string[], limit = 4): string[] {
  if (summary.length <= limit) {
    return [...summary]
  }
  const rest = summary.length - limit
  return [...summary.slice(0, limit), `…and ${rest} more ${rest === 1 ? 'problem' : 'problems'}.`]
}

const ROW_KEY_RE = /^screen_(\d+)_(.+)$/

/** Move per-row keys from the checked order to the current order.

The answer arrives a moment after a reorder, so the old row numbers would mark
the wrong card. Rows that no longer exist are dropped; other keys stay.
*/
export function remapScreenKeys(
  keys: FieldErrors,
  checkedRowKeys: readonly string[] | undefined,
  currentRowKeys: readonly string[],
): FieldErrors {
  if (!checkedRowKeys) {
    return keys
  }
  const out: FieldErrors = {}
  for (const [key, message] of Object.entries(keys)) {
    const match = ROW_KEY_RE.exec(key)
    if (!match) {
      out[key] = message
      continue
    }
    const rowKey = checkedRowKeys[Number(match[1])]
    const now = rowKey === undefined ? -1 : currentRowKeys.indexOf(rowKey)
    if (now >= 0) {
      out[`screen_${now}_${match[2]}`] = message
    }
  }
  return out
}
