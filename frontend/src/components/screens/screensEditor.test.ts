import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import { ApiError, describeApiError, type ShowConfigData } from '../../lib/api'
import { buildConfigPayload, validateScreens } from '../../lib/configValidation'
import { AspectCard } from './AspectCard'
import { PreviewList } from './BulkAddModal'
import { DeleteScreenModal } from './DeleteScreenModal'
import { fitScreenBox, parseDisplayResolution, reduceAspect } from './aspectRatio'
import { parseFramerateDraft } from './framerateDraft'
import {
  configForCompare,
  deleteScreenMessage,
  duplicateScreen,
  ensureScreenUids,
  nextSourceId,
  screenRowKey,
  screensFromPreview,
  undoDelete,
  type ScreenDraft,
} from './screenList'
import { dragCommitsMove, dragScrollDelta, dropIndex, indexAfterAltArrow, moveScreen } from './screenOrder'

const wall: ScreenDraft = { id: 'SCR04', name: 'HouseLeft', resolution: '3840x1080' }
const main: ScreenDraft = { id: 'SCR01', name: 'Main', resolution: '1920x1080' }

describe('screen order', () => {
  const rows = ['SCR01', 'SCR02', 'SCR03']

  it('moves a screen up or down without changing the others', () => {
    expect(moveScreen(rows, 2, 0)).toEqual(['SCR03', 'SCR01', 'SCR02'])
    expect(moveScreen(rows, 0, 1)).toEqual(['SCR02', 'SCR01', 'SCR03'])
    expect(moveScreen(rows, 1, 1)).toEqual(rows)
    expect(rows).toEqual(['SCR01', 'SCR02', 'SCR03'])
  })

  it('drops a dragged row using the pointer and the row midpoints', () => {
    const rects = [
      { top: 0, bottom: 40 },
      { top: 48, bottom: 88 },
      { top: 96, bottom: 136 },
    ]
    expect(dropIndex(10, rects, 2)).toBe(0)
    expect(dropIndex(100, rects, 0)).toBe(1)
    expect(dropIndex(200, rects, 0)).toBe(2)
    expect(dropIndex(200, rects, 2)).toBe(2)
  })

  it('commits a drag only when the pointer goes up', () => {
    expect(dragCommitsMove('up')).toBe(true)
    expect(dragCommitsMove('cancel')).toBe(false)
    expect(dragCommitsMove('lostcapture')).toBe(false)
    expect(dragCommitsMove('escape')).toBe(false)
  })

  it('scrolls a little when the pointer is near the viewport edge', () => {
    expect(dragScrollDelta(10, 800)).toBe(-16)
    expect(dragScrollDelta(790, 800)).toBe(16)
    expect(dragScrollDelta(400, 800)).toBe(0)
    expect(dragScrollDelta(10, 80)).toBe(0)
  })

  it('moves with Alt+Arrow and ignores arrows without Alt', () => {
    expect(indexAfterAltArrow('ArrowUp', true, 1, 3)).toBe(0)
    expect(indexAfterAltArrow('ArrowDown', true, 1, 3)).toBe(2)
    expect(indexAfterAltArrow('ArrowUp', true, 0, 3)).toBeNull()
    expect(indexAfterAltArrow('ArrowDown', true, 2, 3)).toBeNull()
    expect(indexAfterAltArrow('ArrowUp', false, 1, 3)).toBeNull()
  })
})

describe('aspect card math', () => {
  it('reduces the same ratios the backend preview uses', () => {
    expect(reduceAspect(3840, 1080)).toEqual({ width: 32, height: 9, label: '32:9' })
    expect(reduceAspect(1920, 1080)).toEqual({ width: 16, height: 9, label: '16:9' })
    expect(reduceAspect(1080, 1920)).toEqual({ width: 9, height: 16, label: '9:16' })
    expect(parseDisplayResolution('1920X1080')).toEqual({ width: 1920, height: 1080 })
    expect(parseDisplayResolution('1920×1080')).toEqual({ width: 1920, height: 1080 })
    expect(parseDisplayResolution('3840x')).toBeNull()
    expect(parseDisplayResolution('0x1080')).toBeNull()
  })

  it('fits a wide wall inside the stage without letting it disappear', () => {
    expect(fitScreenBox(3840, 1080)).toEqual({ width: 128, height: 36 })
    expect(fitScreenBox(1920, 1080)).toEqual({ width: 128, height: 72 })
    const thin = fitScreenBox(10000, 10)
    expect(thin.width).toBeLessThanOrEqual(128)
    expect(thin.height).toBeGreaterThanOrEqual(8)
  })
})

describe('screen list edits', () => {
  it('suggests a source id from the last named screen', () => {
    expect(nextSourceId([])).toBe('SCR00')
    expect(nextSourceId([main, { id: '  ', name: '' }, wall])).toBe('SCR04')
  })

  it('copies a screen under a new id and a new uid', () => {
    const source: ScreenDraft = {
      ...wall,
      uid: 'source-uid',
      expected_specs: { framerate: 30, color_space: 'bt709', color_range: 'tv', audio_sample_rate: null, audio_channels: null },
    }
    const copy = duplicateScreen(source, 'SCR05')
    expect(copy.id).toBe('SCR05')
    expect(copy.uid).toBeTruthy()
    expect(copy.uid).not.toBe(source.uid)
    expect(source.uid).toBe('source-uid')
    expect(copy.name).toBe('HouseLeft')
    expect(copy.resolution).toBe('3840x1080')
    expect(copy.expected_specs?.framerate).toBe(30)
    copy.expected_specs!.framerate = 60
    expect(source.expected_specs?.framerate).toBe(30)
    expect(wall.expected_specs).toBeUndefined()
  })

  it('keeps one uid while a screen id is typed', () => {
    const [row] = ensureScreenUids([{ id: '', name: '' }])
    let draft = row
    for (const id of ['S', 'SC', 'SCR', 'SCR0', 'SCR01']) {
      draft = { ...draft, id }
      expect(draft.uid).toBe(row.uid)
      expect(screenRowKey(draft, 0)).toBe(row.uid)
    }
    const reordered = moveScreen(ensureScreenUids([main, wall]), 1, 0)
    expect(reordered[0].uid).toBeTruthy()
    expect(reordered[0].id).toBe('SCR04')
  })

  it('puts the last delete back unless that id is already there', () => {
    const removed = undoDelete([main], { screen: wall, index: 1 })
    expect(removed).toEqual({ ok: true, screens: [main, wall] })
    const blocked = undoDelete([main, { ...wall }], { screen: wall, index: 0 })
    expect(blocked.ok).toBe(false)
    if (!blocked.ok) {
      expect(blocked.message).toContain('SCR04')
      expect(blocked.message).toContain('already in the list')
    }
  })

  it('builds new screens from a preview and skips ids the backend flagged', () => {
    const created = screensFromPreview(
      {
        resolution: '3840x1080',
        aspect: { width: 32, height: 9, label: '32:9' },
        framerate: 30,
        codecs: ['prores_422_hq'],
        create_count: 1,
        skip_count: 1,
        rows: [
          { id: 'SCR01', exists: true, skipped: true, reason: 'already' },
          { id: 'SCR02', exists: false, skipped: false, reason: '' },
        ],
      },
      true,
      {
        framerate: null,
        color_space: 'bt709',
        color_range: 'tv',
        audio_sample_rate: null,
        audio_channels: null,
      },
    )
    expect(created).toHaveLength(1)
    expect(created[0].uid).toBeTruthy()
    const { uid: _uid, ...rest } = created[0]
    expect(rest).toEqual({
      id: 'SCR02',
      name: '',
      resolution: '3840x1080',
      expected_specs: {
        framerate: 30,
        color_space: 'bt709',
        color_range: 'tv',
        audio_sample_rate: null,
        audio_channels: null,
      },
    })
  })

  it('does not put a screen back when only the case differs', () => {
    const blocked = undoDelete([{ ...wall, id: 'scr04' }], { screen: wall, index: 0 })
    expect(blocked.ok).toBe(false)
    if (!blocked.ok) {
      expect(blocked.message).toBe(
        'scr04 and SCR04 would share a folder on Windows. Rename one.',
      )
    }
  })

  it('names the screen in the delete sentence', () => {
    expect(deleteScreenMessage(wall)).toContain('SCR04 (HouseLeft)')
    expect(deleteScreenMessage({ id: '', name: '' })).toContain('does not have an id')
  })
})

function showWith(screens: ShowConfigData['screens']): ShowConfigData {
  return {
    schema_version: 2,
    preset: 'pixera',
    show_name: 'Wall',
    show_date: '2026-12-14',
    operator: { name: 'Op', email: 'op@test.com', company_name: 'Co' },
    expected_specs: {
      framerate: 30,
      color_space: 'bt709',
      color_range: 'tv',
      audio_sample_rate: 48000,
      audio_channels: 2,
    },
    expected_codecs: ['prores_422_hq'],
    preferred_codecs: ['prores_422_hq'],
    screens,
    validation_strictness: { resolution: 'strict' },
    intake: { mode: 'routed' },
    output_specs: { mode: 'uniform' },
  }
}

describe('screen id rules', () => {
  it('refuses ids that differ only by case', () => {
    const errors = validateScreens(
      showWith([
        { id: 'SCR04', name: 'A', resolution: '1920x1080' },
        { id: 'scr04', name: 'B', resolution: '1920x1080' },
      ]),
    )
    expect(errors.screen_1_id).toBe(
      'SCR04 and scr04 would share a folder on Windows. Rename one.',
    )
  })

  it('still names an exact duplicate', () => {
    const errors = validateScreens(
      showWith([
        { id: 'SCR04', name: 'A' },
        { id: 'SCR04', name: 'B' },
      ]),
    )
    expect(errors.screen_1_id).toBe('Duplicate screen ID: SCR04')
  })

  it('leaves the client uid out of the saved config and the dirty compare', () => {
    const config = showWith([{ uid: 'keep-me', id: 'SCR01', name: 'Main', resolution: '1920x1080' }])
    const payload = buildConfigPayload(config)
    expect(payload.screens[0]).not.toHaveProperty('uid')
    expect(JSON.stringify(payload)).not.toContain('keep-me')
    const withOtherUid = showWith([{ uid: 'other', id: 'SCR01', name: 'Main', resolution: '1920x1080' }])
    expect(JSON.stringify(configForCompare(config))).toBe(JSON.stringify(configForCompare(withOtherUid)))
  })
})

describe('custom frame rate', () => {
  it('keeps 29.97 and 59.94 intact and accepts a trailing dot only as a finished number', () => {
    expect(parseFramerateDraft('29.97')).toEqual({ ok: true, value: 29.97 })
    expect(parseFramerateDraft('59.94')).toEqual({ ok: true, value: 59.94 })
    expect(String(29.97)).toBe('29.97')
    expect(String(59.94)).toBe('59.94')
    expect(parseFramerateDraft('29.')).toEqual({ ok: true, value: 29 })
    expect(parseFramerateDraft('')).toEqual({ ok: true, value: null })
    expect(parseFramerateDraft('abc').ok).toBe(false)
    expect(parseFramerateDraft('29.97.1').ok).toBe(false)
  })
})

describe('rendered screens editor', () => {
  it('draws the ratio on the aspect card', () => {
    const html = renderToStaticMarkup(createElement(AspectCard, { resolution: '3840x1080' }))
    expect(html).toContain('3840×1080')
    expect(html).toContain('32:9')
    expect(html).toContain('width:128px')
    expect(html).toContain('height:36px')
  })

  it('leaves the stage empty while the resolution is incomplete', () => {
    const html = renderToStaticMarkup(createElement(AspectCard, { resolution: '3840x' }))
    expect(html).toContain('Aspect appears with a resolution like 1920x1080')
    expect(html).not.toContain('32:9')
  })

  it('names the screen in the delete modal', () => {
    const html = renderToStaticMarkup(
      createElement(DeleteScreenModal, {
        screen: wall,
        onCancel: () => undefined,
        onConfirm: () => undefined,
      }),
    )
    expect(html).toContain('Delete screen')
    expect(html).toContain('SCR04 (HouseLeft)')
    expect(html).toContain('Delete SCR04 (HouseLeft)')
    expect(html).not.toContain('window.confirm')
  })

  it('flags a skipped bulk-add row', () => {
    const html = renderToStaticMarkup(
      createElement(PreviewList, {
        preview: {
          resolution: '1920x1080',
          aspect: { width: 16, height: 9, label: '16:9' },
          framerate: 30,
          codecs: [],
          create_count: 1,
          skip_count: 1,
          rows: [
            { id: 'SCR03', exists: true, skipped: true, reason: 'already' },
            { id: 'SCR04', exists: false, skipped: false, reason: '' },
          ],
        },
      }),
    )
    expect(html).toContain('SCR03')
    expect(html).toContain('skipped')
    expect(html).toContain('is-skipped')
    expect(html).toContain('16:9')
  })
})

describe('screen editor errors', () => {
  it('shows the backend sentence and a plain message when the backend is down', () => {
    const refused = describeApiError(
      new ApiError('The end number has to be the same as the start, or higher.', 400),
    )
    expect(refused).toContain('higher')
    const down = describeApiError(new TypeError('Failed to fetch'))
    expect(down).toContain("Can't reach the Show Media Intake backend")
    expect(down).not.toMatch(/failed to fetch/i)
  })
})
