import { describe, expect, it } from 'vitest'
import {
  fileCountLabel,
  readPlanSummary,
  readResultSummary,
  safeBucket,
  safeCount,
} from './intakeSummary.ts'

describe('safeCount', () => {
  it('keeps normal numbers and turns bad ones into 0', () => {
    expect(safeCount(5)).toBe(5)
    expect(safeCount(2.9)).toBe(2)
    expect(safeCount(Infinity)).toBe(0)
    expect(safeCount(-Infinity)).toBe(0)
    expect(safeCount(NaN)).toBe(0)
    expect(safeCount(-3)).toBe(0)
    expect(safeCount('7')).toBe(0)
    expect(safeCount(undefined)).toBe(0)
    expect(safeCount(null)).toBe(0)
  })
})

describe('safeBucket', () => {
  it('never lets Infinity or NaN through', () => {
    expect(safeBucket({ files: Infinity, bytes: NaN, plans: 2 })).toEqual({
      files: 0,
      bytes: 0,
      plans: 2,
    })
    expect(safeBucket(undefined)).toEqual({ files: 0, bytes: 0, plans: 0 })
  })
})

describe('readPlanSummary', () => {
  it('returns null when the backend sent nothing usable', () => {
    expect(readPlanSummary(undefined)).toBeNull()
    expect(readPlanSummary(null)).toBeNull()
    expect(readPlanSummary('nope')).toBeNull()
  })

  it('passes a good summary through', () => {
    const summary = readPlanSummary({
      copy: { files: 3, bytes: 300, plans: 1 },
      review: { files: 0, bytes: 0, plans: 0 },
      skip: { files: 2, bytes: 20, plans: 2 },
      hold: { files: 0, bytes: 0, plans: 0 },
      plans_total: 3,
      can_proceed: true,
      proceed_blocked_reason: null,
    })
    expect(summary?.copy).toEqual({ files: 3, bytes: 300, plans: 1 })
    expect(summary?.skip.files).toBe(2)
    expect(summary?.can_proceed).toBe(true)
    expect(summary?.proceed_blocked_reason).toBeNull()
  })

  it('keeps the plain-English reason when nothing can be copied', () => {
    const summary = readPlanSummary({
      can_proceed: false,
      proceed_blocked_reason: 'Nothing to copy: 2 files already in the show folder.',
    })
    expect(summary?.can_proceed).toBe(false)
    expect(summary?.proceed_blocked_reason).toBe('Nothing to copy: 2 files already in the show folder.')
  })

  it('still explains a block when the reason is missing', () => {
    const summary = readPlanSummary({ can_proceed: false, proceed_blocked_reason: '  ' })
    expect(summary?.can_proceed).toBe(false)
    expect(summary?.proceed_blocked_reason).toBe('Nothing to copy.')
  })

  it('does not block Proceed when the flag is missing', () => {
    expect(readPlanSummary({})?.can_proceed).toBe(true)
  })

  it('cleans bad numbers inside buckets', () => {
    const summary = readPlanSummary({ copy: { files: Infinity, bytes: -5 }, can_proceed: true })
    expect(summary?.copy).toEqual({ files: 0, bytes: 0, plans: 0 })
  })
})

describe('readResultSummary', () => {
  it('returns null for missing data and cleans bad numbers', () => {
    expect(readResultSummary(undefined)).toBeNull()
    const summary = readResultSummary({ copied: { files: 4, bytes: Infinity }, skipped: { files: 2, bytes: 9 } })
    expect(summary?.copied).toEqual({ files: 4, bytes: 0, plans: 0 })
    expect(summary?.skipped.files).toBe(2)
    expect(summary?.failed.files).toBe(0)
  })
})

describe('fileCountLabel', () => {
  it('uses singular and plural correctly', () => {
    expect(fileCountLabel(0)).toBe('0 files')
    expect(fileCountLabel(1)).toBe('1 file')
    expect(fileCountLabel(1200)).toBe('1,200 files')
    expect(fileCountLabel(NaN)).toBe('0 files')
  })
})
