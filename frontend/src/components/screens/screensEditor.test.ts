import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import { ApiError, describeApiError, type ShowConfigData } from '../../lib/api'
import appCss from '../../App.css?raw'
import configViewSource from '../../screens/ConfigView.tsx?raw'
import { buildConfigPayload } from '../../lib/configValidation'
import { ConfigTabPanel } from '../ConfigTabPanel'
import { SpecSelect } from '../../screens/ConfigView'
import { ScreenCard } from './ScreenCard'
import {
  screenCheckBlocksSave,
  screenCheckFromResult,
  screenIssueKey,
  remapScreenKeys as remapKeys,
  summaryLines,
} from './screenIssues'
import { flipOffsets, screenAccent, SCREEN_ACCENTS } from './screenMotion'
import { labelScale } from './previewLabel'
import { compareScreenIds, isSortedById, sortScreensById } from './screenSort'
import { AspectCard } from './AspectCard'
import { PreviewList } from './BulkAddModal'
import { DeleteScreenModal } from './DeleteScreenModal'
import { fitScreenBox, parseDisplayResolution, reduceAspect } from './aspectRatio'
import { parseFramerateDraft, parseWholeNumberDraft } from './framerateDraft'
import {
  deleteScreenMessage,
  duplicateScreen,
  ensureScreenUids,
  nextSourceId,
  screenRowKey,
  screensFromPreview,
  undoDelete,
  withoutUid,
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
    expect(withoutUid(created[0])).toEqual({
      id: 'SCR02',
      name: '',
      screen_type: 'projection',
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

describe('screen problems from the backend', () => {
  const ids = ['SCR01', 'SCR02', 'SCR01']

  it('marks every row the backend names and lists them for the save summary', () => {
    const check = screenCheckFromResult(
      {
        ok: false,
        errors: [
          { index: 0, field: 'id', message: "Duplicate screen id: 'SCR01'", level: 'error' },
          { index: 2, field: 'id', message: "Duplicate screen id: 'SCR01'", level: 'error' },
        ],
        warnings: [
          { index: 1, field: 'name', message: 'No display name.', level: 'warning' },
        ],
      },
      ids,
    )
    expect(check.errors).toEqual({
      screen_0_id: "Duplicate screen id: 'SCR01'",
      screen_2_id: "Duplicate screen id: 'SCR01'",
    })
    expect(check.warnings).toEqual({ screen_1_name: 'No display name.' })
    expect(check.summary).toEqual([
      "Row 1 (SCR01): Duplicate screen id: 'SCR01'",
      "Row 3 (SCR01): Duplicate screen id: 'SCR01'",
    ])
    expect(screenCheckBlocksSave(check)).toBe(true)
  })

  it('lets a list with only warnings be saved', () => {
    const check = screenCheckFromResult(
      {
        ok: true,
        errors: [],
        warnings: [{ index: 0, field: 'name', message: 'No name.', level: 'warning' }],
      },
      ['SCR01'],
    )
    expect(screenCheckBlocksSave(check)).toBe(false)
    expect(screenCheckBlocksSave({ state: 'checking' })).toBe(false)
    expect(screenCheckBlocksSave({ state: 'unavailable', message: 'down' })).toBe(false)
  })

  it('keys list-wide problems and non-object rows sensibly', () => {
    expect(screenIssueKey({ index: null, field: 'screens' })).toBe('screens')
    expect(screenIssueKey({ index: 3, field: 'screens' })).toBe('screen_3_id')
    expect(screenIssueKey({ index: 2, field: 'resolution' })).toBe('screen_2_resolution')
    const check = screenCheckFromResult(
      {
        ok: false,
        errors: [
          { index: null, field: 'screens', message: 'Add at least one screen.', level: 'error' },
        ],
        warnings: [],
      },
      [],
    )
    expect(check.summary).toEqual(['Screens: Add at least one screen.'])
  })

  it('shortens a long summary', () => {
    const lines = summaryLines(['a', 'b', 'c', 'd', 'e', 'f'])
    expect(lines).toEqual(['a', 'b', 'c', 'd', '…and 2 more problems.'])
    expect(summaryLines(['a', 'b', 'c', 'd', 'e'])).toEqual(['a', 'b', 'c', 'd', '…and 1 more problem.'])
    expect(summaryLines(['a'])).toEqual(['a'])
  })

  it('sends trimmed ids without client uids, so rows line up with the backend', () => {
    const payload = buildConfigPayload(
      showWith([
        { uid: 'u1', id: ' SCR01 ', name: '' },
        { uid: 'u2', id: 'SCR02', name: 'Right' },
      ]),
    )
    expect(payload.screens).toEqual([{ id: 'SCR01' }, { id: 'SCR02', name: 'Right' }])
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
    expect(parseWholeNumberDraft('48000')).toEqual({ ok: true, value: 48000 })
    expect(parseWholeNumberDraft('')).toEqual({ ok: true, value: null })
    expect(parseWholeNumberDraft('44.1').ok).toBe(false)
    expect(parseWholeNumberDraft('0').ok).toBe(false)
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
    expect(html).toContain('Enter width and height')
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

function cardProps(overrides: Partial<Parameters<typeof ScreenCard>[0]> = {}) {
  return {
    screen: { uid: 'u-1', id: 'SCR02', name: '', resolution: '1920x1080' },
    index: 1,
    count: 3,
    perScreen: false,
    fieldErrors: {},
    fieldWarnings: {},
    accent: '#d9894a',
    justMoved: null,
    dragging: false,
    dropTarget: false,
    onPatch: () => undefined,
    onMove: () => undefined,
    onDuplicate: () => undefined,
    onDelete: () => undefined,
    onDragPointerDown: () => undefined,
    onDragPointerMove: () => undefined,
    onDragFinish: () => undefined,
    onDragKeyDown: () => undefined,
    ...overrides,
  } as Parameters<typeof ScreenCard>[0]
}

describe('screen card', () => {
  it('shows the screen id without order numbers and shares its accent with the preview', () => {
    const html = renderToStaticMarkup(createElement(ScreenCard, cardProps()))
    expect(html).not.toContain('screen-card-position')
    expect(html).not.toContain('aspect-card-number')
    expect(html).toContain('<strong class="screen-card-title">SCR02</strong>')
    expect(html).toContain('<span class="aspect-card-label-id">SCR02</span>')
    expect(html).not.toContain('aspect-card-label-name')
    expect(html).toContain('--card-accent:#d9894a')
    expect(html).toContain('border-color:#d9894a')
    expect(html).toContain('aria-label="Screen 2 of 3: SCR02"')
    expect(html).toContain('data-screen-uid="u-1"')
  })

  it('uses a neutral placeholder and flags a missing name without an error', () => {
    const html = renderToStaticMarkup(
      createElement(
        ScreenCard,
        cardProps({ fieldWarnings: { screen_1_name: 'No display name.' } }),
      ),
    )
    expect(html).toContain('placeholder="Display name (optional)"')
    expect(html).not.toContain('placeholder="HouseLeft"')
    expect(html).toContain('is-missing')
    expect(html).toContain('config-field-warning')
    expect(html).not.toContain('aria-invalid')
  })

  it('outlines an invalid id in red and links the message', () => {
    const html = renderToStaticMarkup(
      createElement(
        ScreenCard,
        cardProps({ fieldErrors: { screen_1_id: "Duplicate screen id: 'SCR02'" } }),
      ),
    )
    expect(html).toContain('class="is-invalid"')
    expect(html).toContain('aria-invalid="true"')
    expect(html).toContain('Duplicate screen id: &#x27;SCR02&#x27;')
    expect(html).toContain('has-error')
  })

  it('replays the flash when the same card moves twice', () => {
    const first = renderToStaticMarkup(createElement(ScreenCard, cardProps({ justMoved: 'a' })))
    const second = renderToStaticMarkup(createElement(ScreenCard, cardProps({ justMoved: 'b' })))
    expect(first).toContain('is-just-moved-a')
    expect(second).toContain('is-just-moved-b')
  })
})

describe('reorder motion', () => {
  it('gives a screen the same accent wherever it sits', () => {
    expect(screenAccent('abc', 0)).toBe(screenAccent('abc', 5))
    expect(SCREEN_ACCENTS).toContain(screenAccent('abc', 0))
    expect(screenAccent(undefined, 9)).toBe(SCREEN_ACCENTS[1])
  })

  it('slides only cards that moved', () => {
    const before = new Map([
      ['a', 0],
      ['b', 100],
      ['c', 200],
    ])
    const after = new Map([
      ['b', 0],
      ['a', 100],
      ['c', 200],
      ['new', 300],
    ])
    expect(Object.fromEntries(flipOffsets(before, after))).toEqual({ b: 100, a: -100 })
  })

  it('turns the flash and slide off for reduced motion', () => {
    const css = appCss
    const reduced = css.slice(css.indexOf('@media (prefers-reduced-motion: reduce)'))
    expect(reduced).toContain('animation: none')
    expect(reduced).toContain('transition: none')
  })
})

describe('config tabs', () => {
  it('hides the screens panel on other tabs even though its class sets display', () => {
    const hiddenHtml = renderToStaticMarkup(
      createElement(ConfigTabPanel, {
        active: false,
        className: 'config-screens',
        label: 'Screens',
        children: createElement('p', null, 'screen list'),
      }),
    )
    expect(hiddenHtml).toContain('hidden=""')
    expect(hiddenHtml).toContain('display:none')
    expect(hiddenHtml).toContain('role="tabpanel"')
    const shownHtml = renderToStaticMarkup(
      createElement(ConfigTabPanel, {
        active: true,
        className: 'config-screens',
        label: 'Screens',
        children: createElement('p', null, 'screen list'),
      }),
    )
    expect(shownHtml).not.toContain('hidden')
    expect(shownHtml).not.toContain('display:none')
  })

  it('ConfigView wraps the screens editor in the tab panel', () => {
    const source = configViewSource
    expect(source).toMatch(/<ConfigTabPanel\s+className="config-screens"\s+active=\{activeTab === 'screens'\}/)
    expect(source).not.toContain('<div className="config-screens" hidden=')
  })
})

describe('expected specs fields', () => {
  it('ties the label to the select without wrapping it', () => {
    const html = renderToStaticMarkup(
      createElement(SpecSelect, {
        label: 'Framerate (fps)',
        value: 30,
        options: ['30'],
        numeric: true,
        decimals: true,
        onChange: () => undefined,
      }),
    )
    const labelFor = html.match(/<label class="config-spec-label" for="([^"]+)"/)
    expect(labelFor).not.toBeNull()
    expect(html).toContain(`<select id="${labelFor?.[1]}"`)
    expect(html).not.toMatch(/<label[^>]*>[^<]*<select/)
    expect(html).toContain('config-spec-slot')
  })

  it('keeps a slot under every field so rows line up', () => {
    const plain = renderToStaticMarkup(
      createElement(SpecSelect, {
        label: 'Audio Sample Rate',
        value: 48000,
        options: ['48000'],
        numeric: true,
        onChange: () => undefined,
      }),
    )
    expect(plain).toContain('config-spec-slot')
  })

  it('shows a decimal custom frame rate as typed', () => {
    const html = renderToStaticMarkup(
      createElement(SpecSelect, {
        label: 'Framerate (fps)',
        value: 29.97,
        options: ['30'],
        numeric: true,
        decimals: true,
        onChange: () => undefined,
      }),
    )
    expect(html).toContain('value="29.97"')
    expect(html).toContain('inputMode="decimal"')
  })
})

describe('screen problems follow moved rows', () => {
  it('moves row keys to the current order', () => {
    const keys = { screen_0_id: 'dup', screen_2_name: 'blank', screens: 'list' }
    expect(remapKeys(keys, ['a', 'b', 'c'], ['c', 'a', 'b'])).toEqual({
      screen_1_id: 'dup',
      screen_0_name: 'blank',
      screens: 'list',
    })
  })
  it('drops rows that were deleted and keeps keys when nothing was recorded', () => {
    expect(remapKeys({ screen_1_id: 'x' }, ['a', 'b'], ['a'])).toEqual({})
    expect(remapKeys({ screen_1_id: 'x' }, undefined, ['a'])).toEqual({ screen_1_id: 'x' })
  })
})

describe('preview label', () => {
  it('keeps the screen id and adds the display name under it when there is one', () => {
    const html = renderToStaticMarkup(
      createElement(
        ScreenCard,
        cardProps({ screen: { uid: 'u-1', id: 'SCR02', name: 'HouseRight', resolution: '1920x1080' } }),
      ),
    )
    expect(html).toContain('<span class="aspect-card-label-id">SCR02</span><span class="aspect-card-label-name">HouseRight</span>')
    const blank = renderToStaticMarkup(
      createElement(
        ScreenCard,
        cardProps({ screen: { uid: 'u-1', id: 'SCR02', name: '   ', resolution: '1920x1080' } }),
      ),
    )
    expect(blank).not.toContain('aspect-card-label-name')
  })

  it('scales down to fit a long id or a narrow or short box, and never below a floor', () => {
    expect(labelScale({ width: 128, height: 72 }, { width: 40, height: 14 })).toBe(1)
    const longId = labelScale({ width: 128, height: 72 }, { width: 260, height: 24 })
    expect(longId).toBeLessThan(1)
    expect(longId * 260).toBeLessThanOrEqual(128 - 6)
    const tall = labelScale({ width: 30, height: 72 }, { width: 40, height: 14 })
    expect(tall).toBeLessThan(1)
    expect(tall * 40).toBeLessThanOrEqual(30 - 6 + 0.01)
    const wide = labelScale({ width: 128, height: 22 }, { width: 40, height: 24 })
    expect(wide).toBeLessThan(1)
    expect(wide * 24).toBeLessThanOrEqual(22 - 6 + 0.01)
    expect(labelScale({ width: 8, height: 8 }, { width: 400, height: 40 })).toBe(0.2)
  })
})

describe('sort by screen id', () => {
  const ids = (rows: { id: string }[]) => rows.map((row) => row.id)

  it('uses natural, case-insensitive order', () => {
    const rows = [{ id: 'SCR10' }, { id: 'scr2' }, { id: 'SCR01' }, { id: 'SCR2' }, { id: 'SCR1' }]
    expect(ids(sortScreensById(rows, 'asc'))).toEqual(['SCR01', 'SCR1', 'scr2', 'SCR2', 'SCR10'])
    expect(compareScreenIds('SCR2', 'SCR10')).toBeLessThan(0)
    expect(compareScreenIds('scr01', 'SCR02')).toBeLessThan(0)
  })

  it('reverses the order when descending', () => {
    const rows = [{ id: 'SCR2' }, { id: 'SCR10' }, { id: 'SCR01' }]
    expect(ids(sortScreensById(rows, 'desc'))).toEqual(['SCR10', 'SCR2', 'SCR01'])
  })

  it('keeps ties in their current order, both ways', () => {
    const rows = [
      { id: 'scr01', tag: 'a' },
      { id: 'SCR02', tag: 'b' },
      { id: 'SCR01', tag: 'c' },
    ]
    expect(sortScreensById(rows, 'asc').map((r) => r.tag)).toEqual(['a', 'c', 'b'])
    expect(sortScreensById(rows, 'desc').map((r) => r.tag)).toEqual(['b', 'a', 'c'])
  })

  it('puts empty ids last in both directions and does not change the input', () => {
    const rows = [{ id: '' }, { id: 'SCR02' }, { id: '  ' }, { id: 'SCR01' }]
    const copy = rows.map((r) => ({ ...r }))
    expect(ids(sortScreensById(rows, 'asc'))).toEqual(['SCR01', 'SCR02', '', '  '])
    expect(ids(sortScreensById(rows, 'desc'))).toEqual(['SCR02', 'SCR01', '', '  '])
    expect(rows).toEqual(copy)
  })

  it('knows when the list is already sorted', () => {
    expect(isSortedById([{ id: 'SCR01' }, { id: 'SCR02' }], 'asc')).toBe(true)
    expect(isSortedById([{ id: 'SCR01' }, { id: 'SCR02' }], 'desc')).toBe(false)
    expect(isSortedById([], 'asc')).toBe(true)
  })
})

describe('card accent palette', () => {
  // Hue in degrees and saturation, to keep accents away from error red and warning yellow.
  function hueSat(hex: string): { hue: number; sat: number } {
    const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
    const max = Math.max(r, g, b)
    const min = Math.min(r, g, b)
    const d = max - min
    let hue = 0
    if (d !== 0) {
      if (max === r) hue = ((g - b) / d) % 6
      else if (max === g) hue = (b - r) / d + 2
      else hue = (r - g) / d + 4
      hue *= 60
      if (hue < 0) hue += 360
    }
    const light = (max + min) / 2
    const sat = d === 0 ? 0 : d / (1 - Math.abs(2 * light - 1))
    return { hue, sat }
  }

  it('has no red, pink, or yellow accents', () => {
    for (const color of SCREEN_ACCENTS) {
      const { hue } = hueSat(color)
      // red/pink: under 15 or over 320. yellow through yellow-green: 42 to 95.
      expect(hue < 15 || hue > 320, color + ' looks red or pink').toBe(false)
      expect(hue >= 42 && hue <= 95, color + ' looks yellow or yellow-green').toBe(false)
    }
  })

  it('keeps every pair of accents apart', () => {
    const rgb = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16))
    for (let i = 0; i < SCREEN_ACCENTS.length; i += 1) {
      for (let j = i + 1; j < SCREEN_ACCENTS.length; j += 1) {
        const a = rgb(SCREEN_ACCENTS[i])
        const b = rgb(SCREEN_ACCENTS[j])
        const dist = Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2])
        expect(dist, SCREEN_ACCENTS[i] + ' vs ' + SCREEN_ACCENTS[j]).toBeGreaterThan(35)
      }
    }
  })

  it('tints the card with its own accent through a CSS token', () => {
    expect(appCss).toContain('--screen-card-tint-opacity: 0.1;')
    expect(appCss).toMatch(/--screen-card-tint: rgb\(from var\(--card-accent\) r g b \/ var\(--screen-card-tint-opacity\)\)/)
  })
})

describe('show name with spaces', () => {
  it('round 6: allows spaces in the show name but not an empty or whitespace-only name', async () => {
    const { isShowNameSafe, validateShowInfo } = await import('../../lib/configValidation')
    for (const good of ['Demo Show', 'Demo Show 2026', '  Demo Show  ', 'Demo_Show-1']) {
      expect(isShowNameSafe(good)).toBe(true)
    }
    for (const bad of ['', '   ', 'Demo/Show', 'Demo.Show']) {
      expect(isShowNameSafe(bad)).toBe(false)
    }
    const base = { ...showWith([]), show_name: 'Demo Show' }
    expect(validateShowInfo(base).show_name).toBeUndefined()
    expect(validateShowInfo({ ...base, show_name: 'Demo/Show' }).show_name).toBe(
      'Only letters, digits, spaces, hyphens, and underscores',
    )
  })
})

describe('screen color tab', () => {
  it('round 7: shows the clickable color tab and honors a manual screen color', () => {
    const html = renderToStaticMarkup(
      createElement(ScreenCard, {
        screen: { uid: 'u1', id: 'SCR01', name: 'House Left', resolution: '1920x1080', color: '#B77FD6' },
        index: 0,
        count: 1,
        perScreen: false,
        fieldErrors: {},
        fieldWarnings: {},
        accent: '#b77fd6',
        justMoved: null,
        dragging: false,
        dropTarget: false,
        onPatch: () => {},
        onMove: () => {},
        onDuplicate: () => {},
        onDelete: () => {},
        onDragPointerDown: () => {},
        onDragPointerMove: () => {},
        onDragFinish: () => {},
        onDragKeyDown: () => {},
      }),
    )
    expect(html).toContain('class="screen-color-tab"')
    expect(html).toContain('title="Click to pick screen color"')
    expect(html).not.toContain('\u2014')
  })

  it('round 7: manual color wins over the automatic palette, invalid colors fall back, and reset omits color', async () => {
    const { normalizeScreenColor, screenAccent, screenAccentFor } = await import('./screenMotion')
    expect(normalizeScreenColor(' #B77FD6 ')).toBe('#b77fd6')
    expect(normalizeScreenColor('purple')).toBeNull()
    expect(screenAccentFor({ uid: 'u1', color: '#B77FD6' }, 0)).toBe('#b77fd6')
    expect(screenAccentFor({ uid: 'u1', color: 'nope' }, 0)).toBe(screenAccent('u1', 0))
    expect(screenAccentFor({ uid: 'u1' }, 0)).toBe(screenAccent('u1', 0))

    const config = { ...showWith([{ uid: 'u1', id: 'SCR01', resolution: '1920x1080', color: '#B77FD6' }]) }
    expect(buildConfigPayload(config).screens[0].color).toBe('#b77fd6')
    const reset = { ...config, screens: config.screens.map((s) => ({ ...s, color: undefined })) }
    expect('color' in buildConfigPayload(reset).screens[0]).toBe(false)
  })
})

describe('new show folder name', () => {
  it('accepts safe custom folder names and rejects unsafe ones', async () => {
    const { folderNameProblem } = await import('../../lib/configValidation')
    for (const good of ['Demo Show_20261221', 'My Custom Folder', 'Gala-2026']) {
      expect(folderNameProblem(good)).toBeNull()
    }
    for (const bad of ['', '   ', '../evil', 'a/b', 'a\\b', 'foo:bar', 'a*b', 'name.', '..']) {
      expect(folderNameProblem(bad)).not.toBeNull()
    }
  })
})
