import { describe, expect, it } from 'vitest'
import { buildShowFolderName } from './showFolder'
import { bumpSpecVersion, normalizeSpecVersion, specDocFilename } from './specDoc'

describe('new show folder name date format', () => {
  it('uses a dashed YYYY-MM-DD show date', () => {
    expect(buildShowFolderName('Demo Show 2026', '2027-01-01')).toBe('Demo Show 2026_2027-01-01')
  })
})

describe('spec document versions', () => {
  it('normalizes typed versions', () => {
    expect(normalizeSpecVersion('v2')).toBe('v2')
    expect(normalizeSpecVersion('3')).toBe('v3')
    expect(normalizeSpecVersion('V04')).toBe('v4')
    expect(normalizeSpecVersion('final')).toBeNull()
    expect(normalizeSpecVersion('v0')).toBeNull()
  })

  it('builds the output file name with optional initials', () => {
    expect(specDocFilename('Demo Show 2026', 'v1', '')).toBe('Demo Show 2026_DeliverySpec_v1.docx')
    expect(specDocFilename('Demo Show 2026', '2', 'JJ')).toBe('Demo Show 2026_DeliverySpec_v2_JJ.docx')
  })

  it('bumps the version', () => {
    expect(bumpSpecVersion('v1')).toBe('v2')
    expect(bumpSpecVersion('9')).toBe('v10')
  })
})
