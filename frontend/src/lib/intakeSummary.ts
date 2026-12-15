// Display helpers for the totals the backend sends with every intake scan and result.
// The backend (modules/intake_summary.py) owns the counting rules. These helpers only
// check the numbers are sane before they reach the screen, so a bad or missing value
// can never turn into "Infinity GB" or "NaN files".

export type SummaryBucket = {
  files: number
  bytes: number
  plans?: number
}

export type PlanSummary = {
  copy: SummaryBucket
  review: SummaryBucket
  skip: SummaryBucket
  hold: SummaryBucket
  plans_total: number
  can_proceed: boolean
  proceed_blocked_reason: string | null
}

export type ResultSummary = {
  copied: SummaryBucket
  review: SummaryBucket
  skipped: SummaryBucket
  waiting: SummaryBucket
  failed: SummaryBucket
}

/** A whole, non-negative number, or 0 for anything else (missing, NaN, Infinity, negative). */
export function safeCount(value: unknown): number {
  return typeof value === 'number' && Number.isFinite(value) && value > 0 ? Math.floor(value) : 0
}

export function safeBucket(value: unknown): SummaryBucket {
  const raw = (value ?? {}) as Partial<SummaryBucket>
  return { files: safeCount(raw.files), bytes: safeCount(raw.bytes), plans: safeCount(raw.plans) }
}

const BLOCKED_FALLBACK = 'Nothing to copy.'

/** Clean up a plan summary from the backend. Returns null when the backend sent none. */
export function readPlanSummary(raw: unknown): PlanSummary | null {
  if (!raw || typeof raw !== 'object') {
    return null
  }
  const data = raw as Partial<Record<keyof PlanSummary, unknown>>
  const can = data.can_proceed !== false
  const reason =
    typeof data.proceed_blocked_reason === 'string' && data.proceed_blocked_reason.trim()
      ? data.proceed_blocked_reason
      : null
  return {
    copy: safeBucket(data.copy),
    review: safeBucket(data.review),
    skip: safeBucket(data.skip),
    hold: safeBucket(data.hold),
    plans_total: safeCount(data.plans_total),
    can_proceed: can,
    proceed_blocked_reason: can ? null : (reason ?? BLOCKED_FALLBACK),
  }
}

export function readResultSummary(raw: unknown): ResultSummary | null {
  if (!raw || typeof raw !== 'object') {
    return null
  }
  const data = raw as Partial<Record<keyof ResultSummary, unknown>>
  return {
    copied: safeBucket(data.copied),
    review: safeBucket(data.review),
    skipped: safeBucket(data.skipped),
    waiting: safeBucket(data.waiting),
    failed: safeBucket(data.failed),
  }
}

/** "1 file", "2 files", "1,200 files". */
export function fileCountLabel(count: number): string {
  const n = safeCount(count)
  return `${n.toLocaleString('en-US')} file${n === 1 ? '' : 's'}`
}
