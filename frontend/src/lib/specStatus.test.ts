import { describe, expect, it } from 'vitest'
import { describeSpecStatus, formatGeneratedAt } from './specStatus.ts'
import { displayedFolderName, nextFolderOverride } from './showFolder.ts'

describe('describeSpecStatus', () => {
  it('offers Generate when no spec doc exists yet', () => {
    const view = describeSpecStatus(null, 'Gala_DeliverySpec.docx')
    expect(view.exists).toBe(false)
    expect(view.actionLabel).toBe('Generate Document')
    expect(view.overwriteNote).toContain('Gala_DeliverySpec.docx')

    const missing = describeSpecStatus(
      { exists: false, filename: 'Gala_DeliverySpec.docx', path: 'D:/Shows/Gala/Gala_DeliverySpec.docx', size_bytes: null, modified_at: null },
      'ignored.docx',
    )
    expect(missing.exists).toBe(false)
    expect(missing.details).toBeNull()
  })

  it('shows the existing file, its size and time, and offers Regenerate', () => {
    const view = describeSpecStatus(
      {
        exists: true,
        filename: 'Gala_DeliverySpec.docx',
        path: 'D:/Shows/Gala/Gala_DeliverySpec.docx',
        size_bytes: 19 * 1024,
        modified_at: '2026-12-17T10:45:00-05:00',
      },
      'Gala_DeliverySpec.docx',
      'en-US',
    )
    expect(view.exists).toBe(true)
    expect(view.headline).toContain('already exists')
    expect(view.headline).toContain('Gala_DeliverySpec.docx')
    expect(view.details).toContain('19.0 KB')
    expect(view.details).toContain('2026')
    expect(view.actionLabel).toBe('Regenerate Document')
    expect(view.overwriteNote).toContain('replaces')
  })

  it('never shows a broken date', () => {
    expect(formatGeneratedAt(null)).toBeNull()
    expect(formatGeneratedAt('not a date')).toBeNull()
    const view = describeSpecStatus(
      { exists: true, filename: 'A_DeliverySpec.docx', path: 'A_DeliverySpec.docx', size_bytes: null, modified_at: 'garbage' },
      'A_DeliverySpec.docx',
    )
    expect(view.details).toBeNull()
  })
})

describe('Create New Show folder name field', () => {
  it('follows the automatic name until the operator types their own', () => {
    expect(displayedFolderName(null, '20261218_Gala')).toBe('20261218_Gala')
    expect(displayedFolderName(null, null)).toBe('')
    expect(displayedFolderName('My Gala', '20261218_Gala')).toBe('My Gala')
    expect(displayedFolderName('', '20261218_Gala')).toBe('')
  })

  it('keeps a custom edit and returns to automatic when it matches again', () => {
    expect(nextFolderOverride('My Gala', '20261218_Gala')).toBe('My Gala')
    expect(nextFolderOverride('', '20261218_Gala')).toBe('')
    expect(nextFolderOverride('20261218_Gala', '20261218_Gala')).toBeNull()
    expect(nextFolderOverride('anything', null)).toBe('anything')
  })
})
