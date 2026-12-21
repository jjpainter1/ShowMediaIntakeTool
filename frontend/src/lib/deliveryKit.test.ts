import { describe, expect, it } from 'vitest'
import {
  deliveryKitFilename,
  deliveryKitNameProblem,
  fileBasename,
  parentFolder,
  sanitizeFilenamePart,
} from './deliveryKit.ts'

describe('deliveryKitFilename', () => {
  it('builds the default name with version and optional initials', () => {
    expect(deliveryKitFilename('PRI 2026', 'v1', '')).toBe('PRI 2026_DeliveryKit_v1.zip')
    expect(deliveryKitFilename('PRI 2026', 'v1', 'JJ')).toBe('PRI 2026_DeliveryKit_v1_JJ.zip')
  })

  it('falls back to v1 when version is blank', () => {
    expect(deliveryKitFilename('NTM', '  ', 'JJ')).toBe('NTM_DeliveryKit_v1_JJ.zip')
  })

  it('replaces characters Windows does not allow in file names', () => {
    expect(deliveryKitFilename('A/B:C', 'v1', 'J?J')).toBe('A_B_C_DeliveryKit_v1_J_J.zip')
    expect(sanitizeFilenamePart('Show. ')).toBe('Show')
  })
})

describe('deliveryKitNameProblem', () => {
  it('rejects slashes in version or initials', () => {
    expect(deliveryKitNameProblem('v1', 'JJ')).toBeNull()
    expect(deliveryKitNameProblem('../v1', 'JJ')).not.toBeNull()
    expect(deliveryKitNameProblem('v1', 'J\\J')).not.toBeNull()
  })
})

describe('path helpers', () => {
  it('reads the file name and parent folder on Windows and POSIX paths', () => {
    expect(fileBasename('D:\\Renders\\ScreenLayout.png')).toBe('ScreenLayout.png')
    expect(fileBasename('/tmp/renders/Layout.pdf')).toBe('Layout.pdf')
    expect(parentFolder('D:\\Shows\\PRI\\PRI_DeliveryKit_v1.zip')).toBe('D:\\Shows\\PRI')
    expect(parentFolder('/shows/pri/kit.zip')).toBe('/shows/pri')
  })
})
