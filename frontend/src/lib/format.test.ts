import { describe, expect, it } from 'vitest'
import { formatFileSize } from './format.ts'

describe('formatFileSize', () => {
  it('formats bytes, kilobytes, megabytes, and gigabytes', () => {
    expect(formatFileSize(512)).toBe('512 B')
    expect(formatFileSize(1536)).toBe('1.5 KB')
    expect(formatFileSize(2 * 1024 * 1024)).toBe('2.0 MB')
    expect(formatFileSize(1536 * 1024 * 1024)).toBe('1.50 GB')
  })

  it('never prints Infinity, NaN, or negative sizes', () => {
    expect(formatFileSize(Infinity)).toBe('0 B')
    expect(formatFileSize(-Infinity)).toBe('0 B')
    expect(formatFileSize(NaN)).toBe('0 B')
    expect(formatFileSize(-5)).toBe('0 B')
    expect(formatFileSize(0)).toBe('0 B')
  })
})
