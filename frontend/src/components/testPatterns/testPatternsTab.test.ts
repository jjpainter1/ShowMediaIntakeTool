import { describe, expect, it } from 'vitest'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { buildConfigPayload } from '../../lib/configValidation'
import type { ShowConfigData, TestPatternScreenResult } from '../../lib/api'
import { PatternControlGroups } from './PatternControlGroups'
import { TestPatternsTab } from './TestPatternsTab'
import {
  applyBlendResolutionToScreen,
  computeBlendCanvasResolution,
  DEFAULT_HORIZONTAL_LINE_SETTINGS,
  DEFAULT_INFO_SETTINGS,
  DEFAULT_LAYER_SETTINGS,
  DEFAULT_LED_GRAY_SETTINGS,
  DEFAULT_PROJECTION_SETTINGS,
  effectiveScreenStyle,
  fieldErrorsForScreen,
  HORIZONTAL_LINE_SWATCHES,
  isGroupUsingDefaults,
  resolvedScreenSettings,
  resolvedShowDefaults,
  screenStyleBadge,
  setGroupUseDefaults,
  setScreenStyle,
  setScreenType,
  blendFitWarnings,
  blendOverscanNote,
  updateScreenBlend,
  updateScreenGroupOverride,
  updateShowDefaultGroup,
  type ScreenDraft,
} from './testPatternState'

function makeBaseConfig(overrides: Partial<ShowConfigData> = {}): ShowConfigData {
  return {
    schema_version: 2,
    preset: 'custom',
    show_name: 'Mansion Gala',
    show_date: '2026-12-18',
    operator: { name: 'JJ Painter', email: 'jj@example.com', company_name: 'Prestige AV' },
    expected_specs: {
      framerate: 30,
      color_space: 'bt709',
      color_range: 'tv',
      audio_sample_rate: 48000,
      audio_channels: 2,
    },
    expected_codecs: ['prores'],
    preferred_codecs: ['prores'],
    screens: [],
    validation_strictness: { resolution: 'strict' },
    intake: { mode: 'routed' },
    output_specs: { mode: 'uniform' },
    delivery: {},
    filename_convention: { enabled: false },
    ...overrides,
  }
}

describe('testPatternState helpers', () => {
  it('resolves effectiveScreenStyle defaults and explicit style override', () => {
    expect(effectiveScreenStyle({ id: 'SCR01' })).toBe('projection')
    expect(effectiveScreenStyle({ id: 'SCR01', screen_type: 'display' })).toBe('projection')
    expect(effectiveScreenStyle({ id: 'SCR01', screen_type: 'projection' })).toBe('projection')
    expect(effectiveScreenStyle({ id: 'SCR01', screen_type: 'led' })).toBe('led_color')
    expect(
      effectiveScreenStyle({
        id: 'SCR01',
        screen_type: 'led',
        test_pattern: { style: 'led_gray' },
      }),
    ).toBe('led_gray')
  })

  it('formats screenStyleBadge including blended grid counts', () => {
    expect(screenStyleBadge({ id: 'SCR01', screen_type: 'led' })).toBe('LED Color')
    expect(
      screenStyleBadge({
        id: 'SCR02',
        screen_type: 'led',
        test_pattern: { style: 'led_gray' },
      }),
    ).toBe('LED Gray')
    expect(
      screenStyleBadge({
        id: 'SCR03',
        screen_type: 'projection',
        blend: {
          displays: { cols: 2, rows: 1 },
          display_resolution: '1920x1080',
          overlap: { x: 200, y: 0 },
        },
        test_pattern: { style: 'projection_blend' },
      }),
    ).toBe('Blended 2×1')
    expect(
      screenStyleBadge({
        id: 'SCR04',
        test_pattern: { style: 'projection_blend' },
      }),
    ).toBe('Blended')
  })

  it('setScreenStyle seeds blend layout for projection_blend and panel_resolution for LED styles', () => {
    const ledScreen: ScreenDraft = { id: 'SCR01', screen_type: 'led', resolution: '1920x1080' }
    const blended = setScreenStyle(ledScreen, 'projection_blend')
    expect(blended.test_pattern?.style).toBe('projection_blend')
    expect(blended.screen_type).toBe('projection')
    expect(blended.blend).toEqual({
      displays: { cols: 2, rows: 1 },
      display_resolution: '1920x1080',
      // 2 x 1920 on a 1920-wide screen -> overlap fitted to 1920
      overlap: { x: 1920, y: 0 },
    })

    const plain: ScreenDraft = { id: 'SCR02', resolution: '1920x1080' }
    const asLedGray = setScreenStyle(plain, 'led_gray')
    expect(asLedGray.screen_type).toBe('led')
    expect(asLedGray.panel_resolution).toBe('192x192')
    expect(asLedGray.test_pattern?.style).toBe('led_gray')
  })

  it('setScreenType seeds 192x192 for LED without overwriting custom non-square panel size', () => {
    const seeded = setScreenType({ id: 'SCR01' }, 'led')
    expect(seeded.panel_resolution).toBe('192x192')

    const preserved = setScreenType({ id: 'SCR01', panel_resolution: '128x256' }, 'led')
    expect(preserved.panel_resolution).toBe('128x256')
  })

  it('toggles per-group Use show defaults and cleans up empty overrides', () => {
    const base: ScreenDraft = { id: 'SCR01', resolution: '1920x1080' }
    expect(isGroupUsingDefaults(base, 'info')).toBe(true)

    const overridden = setGroupUseDefaults(base, 'info', false, DEFAULT_INFO_SETTINGS)
    expect(isGroupUsingDefaults(overridden, 'info')).toBe(false)
    expect(overridden.test_pattern?.overrides?.info?.enabled).toBe(true)

    const restored = setGroupUseDefaults(overridden, 'info', true)
    expect(isGroupUsingDefaults(restored, 'info')).toBe(true)
    expect(restored.test_pattern).toBeUndefined()
  })

  it('updates screen group overrides cleanly including info.enabled and horizontal_line.above_info_block', () => {
    const base: ScreenDraft = {
      id: 'SCR01',
      resolution: '1920x1080',
      test_pattern: {
        style: 'projection',
        overrides: {
          info: { ...DEFAULT_INFO_SETTINGS, display_name: false },
        },
      },
    }
    const infoOff = updateScreenGroupOverride(base, 'info', { enabled: false })
    expect(infoOff.test_pattern?.overrides?.info?.enabled).toBe(false)
    expect(infoOff.test_pattern?.overrides?.info?.display_name).toBe(false)
    expect(infoOff.test_pattern?.overrides?.info?.project_name).toBe(true)

    const withHLine = updateScreenGroupOverride(infoOff, 'horizontal_line', {
      enabled: true,
      color: '#00e5ff',
      thickness_px: 8,
      y_percent: 35,
      above_info_block: true,
    })
    expect(withHLine.test_pattern?.overrides?.horizontal_line).toEqual({
      enabled: true,
      color: '#00e5ff',
      thickness_px: 8,
      y_percent: 35,
      above_info_block: true,
    })
    // Original screen object must not be mutated
    expect(base.test_pattern?.overrides?.horizontal_line).toBeUndefined()
  })

  it('updates show-wide defaults immutably and resolves merged settings', () => {
    const next = updateShowDefaultGroup(undefined, 'horizontal_line', {
      enabled: true,
      above_info_block: true,
    })
    const defaults = resolvedShowDefaults(next)
    expect(defaults.horizontal_line.enabled).toBe(true)
    expect(defaults.horizontal_line.above_info_block).toBe(true)
    expect(defaults.horizontal_line.color).toBe('#00ff00')

    const screen: ScreenDraft = {
      id: 'SCR01',
      test_pattern: {
        overrides: {
          horizontal_line: { color: '#ff00ff' },
        },
      },
    }
    const merged = resolvedScreenSettings(screen, next)
    expect(merged.horizontal_line.enabled).toBe(true)
    expect(merged.horizontal_line.above_info_block).toBe(true)
    expect(merged.horizontal_line.color).toBe('#ff00ff')
  })

  it('computes blend canvas resolution and applies it to the screen', () => {
    const blend = {
      displays: { cols: 2, rows: 1 },
      display_resolution: '1920x1080',
      overlap: { x: 200, y: 0 },
    }
    const derived = computeBlendCanvasResolution(blend)
    expect(derived).toEqual({ width: 3640, height: 1080, text: '3640x1080' })

    const updated = applyBlendResolutionToScreen({
      id: 'SCR03',
      resolution: '1920x1080',
      blend,
    })
    expect(updated.resolution).toBe('3640x1080')
  })

  it('normalizes screen and override prefixes in fieldErrorsForScreen', () => {
    const checked = {
      errors: [
        { field: 'screens[2].horizontal_line.thickness_px', message: 'Thickness must be at least 1 px.' },
        { field: 'test_pattern.overrides.info.size_percent', message: 'Size must be between 50% and 200%.' },
        { field: 'panel_resolution', message: 'Panel size must be WxH.' },
      ],
    } as unknown as TestPatternScreenResult

    const map = fieldErrorsForScreen(checked)
    expect(map['horizontal_line.thickness_px']).toBe('Thickness must be at least 1 px.')
    expect(map['info.size_percent']).toBe('Size must be between 50% and 200%.')
    expect(map['panel_resolution']).toBe('Panel size must be WxH.')
  })
})

describe('buildConfigPayload test-pattern preservation', () => {
  it('preserves show test_patterns and per-screen test pattern fields while stripping client uid', () => {
    const cfg = makeBaseConfig({
      test_patterns: {
        info: { enabled: true, size_percent: 110 },
        horizontal_line: { enabled: true, color: '#00ff00', thickness_px: 6, y_percent: 50, above_info_block: true },
      },
      screens: [
        {
          uid: 'client-uid-1',
          id: ' SCR01 ',
          name: ' Facade ',
          resolution: '3640x1080',
          screen_type: 'projection',
          blend: {
            displays: { cols: 2, rows: 1 },
            display_resolution: '1920x1080',
            overlap: { x: 200, y: 0 },
          },
          test_pattern: {
            style: 'projection_blend',
            overrides: {
              info: { enabled: false },
              horizontal_line: { enabled: true, above_info_block: true },
            },
          },
        },
        {
          uid: 'client-uid-2',
          id: 'SCR02',
          resolution: '2688x1152',
          screen_type: 'led',
          panel_resolution: '192x192',
          test_pattern: { style: 'led_gray' },
        },
      ],
    })

    const payload = buildConfigPayload(cfg)
    expect(payload.test_patterns?.horizontal_line?.above_info_block).toBe(true)
    expect(payload.screens[0].uid).toBeUndefined()
    expect(payload.screens[0].id).toBe('SCR01')
    expect(payload.screens[0].screen_type).toBe('projection')
    expect(payload.screens[0].blend?.overlap?.x).toBe(200)
    expect(payload.screens[0].test_pattern?.overrides?.info?.enabled).toBe(false)
    expect(payload.screens[0].test_pattern?.overrides?.horizontal_line?.above_info_block).toBe(true)
    expect(payload.screens[1].panel_resolution).toBe('192x192')
    expect(payload.screens[1].test_pattern?.style).toBe('led_gray')
  })

  it('fits blend overlap to an 8640x1080 screen with 5 x 1 projectors at 1920x1080 (overlap_x = 240)', () => {
    const screen: ScreenDraft = { id: 'SCR02', resolution: '8640x1080', screen_type: 'projection' }
    const blended = setScreenStyle(screen, 'projection_blend')
    const fiveWide = updateScreenBlend(blended, { displays: { cols: 5, rows: 1 } })
    expect(fiveWide.blend?.overlap).toEqual({ x: 240, y: 0 })
    expect(fiveWide.resolution).toBe('8640x1080')
    expect(computeBlendCanvasResolution(fiveWide.blend)?.text).toBe('8640x1080')
    expect(blendFitWarnings(fiveWide)).toEqual([])

    const direct = setScreenStyle(
      { ...screen, blend: { displays: { cols: 5, rows: 1 }, display_resolution: '1920x1080', overlap: { x: 200, y: 0 } } },
      'projection_blend',
    )
    expect(direct.blend?.overlap?.x).toBe(240)

    // Manual overlap edit is kept. A larger blend raster (overscan) is valid, with an info note.
    const manual = updateScreenBlend(fiveWide, { overlap: { x: 200, y: 0 } })
    expect(manual.blend?.overlap?.x).toBe(200)
    expect(manual.resolution).toBe('8640x1080')
    expect(computeBlendCanvasResolution(manual.blend)?.text).toBe('8800x1080')
    expect(blendFitWarnings(manual)).toEqual([])
    expect(blendOverscanNote(manual)).toBe(
      'Blend raster is 8800 x 1080, centered on 8640 x 1080 (80 px overscan per side)',
    )
    expect(blendOverscanNote(fiveWide)).toBeNull()

    // Projectors too small to cover the canvas
    const tooSmall = updateScreenBlend(fiveWide, { displays: { cols: 4, rows: 1 } })
    expect(tooSmall.blend?.overlap?.x).toBe(0)
    expect(blendFitWarnings(tooSmall).join(' ')).toContain("can't cover")
  })

  it('clears the blend layout when switching away from blended projection', () => {
    const blended = setScreenStyle(
      { id: 'SCR02', resolution: '8640x1080', screen_type: 'projection' },
      'projection_blend',
    )
    expect(blended.blend).toBeDefined()
    for (const style of ['led_color', 'led_gray', 'projection'] as const) {
      const next = setScreenStyle(blended, style)
      expect(next.blend).toBeUndefined()
      expect(next.test_pattern?.style).toBe(style)
    }
  })

  it('seeds a per-screen override from the effective values on first edit', () => {
    const base: ScreenDraft = { id: 'SCR01', resolution: '1920x1080' }
    const edited = updateScreenGroupOverride(
      base,
      'info',
      { display_name: false },
      { ...DEFAULT_INFO_SETTINGS, size_percent: 150 },
    )
    expect(edited.test_pattern?.overrides?.info?.display_name).toBe(false)
    expect(edited.test_pattern?.overrides?.info?.size_percent).toBe(150)
  })
})

describe('PatternControlGroups SSR markup', () => {
  const noop = () => {}

  it('dims and disables individual info line toggles when master info.enabled is false while preserving checked states', () => {
    const html = renderToStaticMarkup(
      createElement(PatternControlGroups, {
        mode: 'screen',
        style: 'projection',
        info: { ...DEFAULT_INFO_SETTINGS, enabled: false, display_name: false },
        layers: DEFAULT_LAYER_SETTINGS,
        horizontalLine: DEFAULT_HORIZONTAL_LINE_SETTINGS,
        projection: DEFAULT_PROJECTION_SETTINGS,
        ledGray: DEFAULT_LED_GRAY_SETTINGS,
        isUsingDefaults: () => false,
        onToggleUseDefaults: noop,
        onChangeInfo: noop,
        onChangeLayers: noop,
        onChangeHorizontalLine: noop,
        onChangeProjection: noop,
        onChangeLedGray: noop,
      }),
    )

    expect(html).toContain('Show info block')
    expect(html).toContain('tp-info-details tp-dimmed')
    expect(html).toContain('aria-checked="false"')
    // Individual line pills remain disabled while preserving their checked state
    expect(html).toContain('tp-toggle-pill-disabled')
    expect(html).toContain('Project Name')
    expect(html).toContain('Display Name')
  })

  it('shows horizontal line controls including swatches and above/below layering only when enabled', () => {
    const offHtml = renderToStaticMarkup(
      createElement(PatternControlGroups, {
        mode: 'screen',
        style: 'projection',
        info: DEFAULT_INFO_SETTINGS,
        layers: DEFAULT_LAYER_SETTINGS,
        horizontalLine: { ...DEFAULT_HORIZONTAL_LINE_SETTINGS, enabled: false },
        projection: DEFAULT_PROJECTION_SETTINGS,
        ledGray: DEFAULT_LED_GRAY_SETTINGS,
        isUsingDefaults: () => false,
        onToggleUseDefaults: noop,
        onChangeInfo: noop,
        onChangeLayers: noop,
        onChangeHorizontalLine: noop,
        onChangeProjection: noop,
        onChangeLedGray: noop,
      }),
    )
    expect(offHtml).not.toContain('Below info block')
    expect(offHtml).not.toContain('On top of info block')

    const onHtml = renderToStaticMarkup(
      createElement(PatternControlGroups, {
        mode: 'screen',
        style: 'projection',
        info: DEFAULT_INFO_SETTINGS,
        layers: DEFAULT_LAYER_SETTINGS,
        horizontalLine: {
          ...DEFAULT_HORIZONTAL_LINE_SETTINGS,
          enabled: true,
          above_info_block: true,
        },
        projection: DEFAULT_PROJECTION_SETTINGS,
        ledGray: DEFAULT_LED_GRAY_SETTINGS,
        isUsingDefaults: () => false,
        onToggleUseDefaults: noop,
        onChangeInfo: noop,
        onChangeLayers: noop,
        onChangeHorizontalLine: noop,
        onChangeProjection: noop,
        onChangeLedGray: noop,
        fieldErrors: {
          'horizontal_line.thickness_px': 'Thickness must be between 1 and 1080 px.',
        },
      }),
    )
    expect(onHtml).toContain('Below info block')
    expect(onHtml).toContain('On top of info block')
    expect(onHtml).toContain('aria-pressed="true"')
    for (const swatch of HORIZONTAL_LINE_SWATCHES) {
      expect(onHtml).toContain(swatch.label)
    }
    expect(onHtml).toContain('role="alert"')
    expect(onHtml).toContain('Thickness must be between 1 and 1080 px.')
  })

  it('never locks inherited controls and shows Reset to defaults only for overridden sections', () => {
    const screenHtml = renderToStaticMarkup(
      createElement(PatternControlGroups, {
        mode: 'screen',
        style: 'led_gray',
        info: DEFAULT_INFO_SETTINGS,
        layers: DEFAULT_LAYER_SETTINGS,
        horizontalLine: DEFAULT_HORIZONTAL_LINE_SETTINGS,
        projection: DEFAULT_PROJECTION_SETTINGS,
        ledGray: DEFAULT_LED_GRAY_SETTINGS,
        isUsingDefaults: () => true,
        onToggleUseDefaults: noop,
        onChangeInfo: noop,
        onChangeLayers: noop,
        onChangeHorizontalLine: noop,
        onChangeProjection: noop,
        onChangeLedGray: noop,
      }),
    )
    // Inheriting show defaults: no lock toggle, no disabled controls, no reset button
    expect(screenHtml).not.toContain('Use show defaults')
    expect(screenHtml).not.toContain('Reset to defaults')
    // Only Edge Labels is disabled here, because it is not used on LED styles.
    expect(screenHtml.match(/disabled=""/g)).toHaveLength(1)
    expect(screenHtml).toContain('Only used on Projection and Blended Projection styles')
    expect(screenHtml).not.toContain('tp-group-inherited')
    expect(screenHtml).toContain('Style Options: LED Gray')

    const overriddenHtml = renderToStaticMarkup(
      createElement(PatternControlGroups, {
        mode: 'screen',
        style: 'led_gray',
        info: DEFAULT_INFO_SETTINGS,
        layers: DEFAULT_LAYER_SETTINGS,
        horizontalLine: DEFAULT_HORIZONTAL_LINE_SETTINGS,
        projection: DEFAULT_PROJECTION_SETTINGS,
        ledGray: DEFAULT_LED_GRAY_SETTINGS,
        isUsingDefaults: (group) => group !== 'layers',
        onToggleUseDefaults: noop,
        onChangeInfo: noop,
        onChangeLayers: noop,
        onChangeHorizontalLine: noop,
        onChangeProjection: noop,
        onChangeLedGray: noop,
      }),
    )
    expect(overriddenHtml.split('Reset to defaults').length - 1).toBe(1)

    const defaultsHtml = renderToStaticMarkup(
      createElement(PatternControlGroups, {
        mode: 'defaults',
        info: DEFAULT_INFO_SETTINGS,
        layers: DEFAULT_LAYER_SETTINGS,
        horizontalLine: DEFAULT_HORIZONTAL_LINE_SETTINGS,
        projection: DEFAULT_PROJECTION_SETTINGS,
        ledGray: DEFAULT_LED_GRAY_SETTINGS,
        onChangeInfo: noop,
        onChangeLayers: noop,
        onChangeHorizontalLine: noop,
        onChangeProjection: noop,
        onChangeLedGray: noop,
      }),
    )
    expect(defaultsHtml).not.toContain('Use show defaults')
    expect(defaultsHtml).toContain('Projection Options')
    expect(defaultsHtml).toContain('LED Gray Options')
  })
})

describe('TestPatternsTab SSR markup', () => {
  const noop = () => {}

  it('renders screen list with accent stripes, style badges, per-screen Export buttons, Defaults button, and Export all', () => {
    const html = renderToStaticMarkup(
      createElement(TestPatternsTab, {
        showPath: '/tmp/show',
        showName: 'Mansion Gala',
        screens: [
          {
            uid: 'u1',
            id: 'SCR01',
            name: 'House Left',
            resolution: '2688x1152',
            screen_type: 'led',
            panel_resolution: '192x192',
            test_pattern: { style: 'led_gray' },
          },
          {
            uid: 'u2',
            id: 'SCR02',
            name: 'Facade Blend',
            resolution: '3640x1080',
            screen_type: 'projection',
            blend: {
              displays: { cols: 2, rows: 1 },
              display_resolution: '1920x1080',
              overlap: { x: 200, y: 0 },
            },
            test_pattern: { style: 'projection_blend' },
          },
        ],
        testPatterns: undefined,
        active: true,
        onScreensChange: noop,
        onTestPatternsChange: noop,
      }),
    )

    expect(html).toContain('Defaults for all screens')
    expect(html).toContain('Export all')
    expect(html).toContain('--tp-accent:')
    expect(html).toContain('SCR01')
    expect(html).toContain('LED Gray')
    expect(html).toContain('Blended 2×1')
    expect(html).toContain('Export SCR01 test pattern PNG')
    expect(html).toContain('Export SCR02 test pattern PNG')
  })

  it('renders Blend layout and Set resolution from blend layout button when selected screen is blended', () => {
    const html = renderToStaticMarkup(
      createElement(TestPatternsTab, {
        showPath: '/tmp/show',
        showName: 'Mansion Gala',
        screens: [
          {
            uid: 'u1',
            id: 'SCR03',
            name: 'CenterBlend',
            resolution: '1920x1080',
            screen_type: 'projection',
            blend: {
              displays: { cols: 2, rows: 1 },
              display_resolution: '1920x1080',
              overlap: { x: 200, y: 0 },
            },
            test_pattern: { style: 'projection_blend' },
          },
        ],
        testPatterns: undefined,
        active: true,
        onScreensChange: noop,
        onTestPatternsChange: noop,
      }),
    )

    expect(html).toContain('Blend Layout')
    expect(html).toContain('3640 × 1080 px')
    // 3640 wide raster on a 1920 screen is overscan: valid, centered, info note, no resize button
    expect(html).toContain('Blend raster is 3640 x 1080, centered on 1920 x 1080 (860 px overscan per side)')
    expect(html).not.toContain('Set resolution from blend layout')
    expect(html).toContain('tp-pane-right')
    expect(html).toContain('Screen Type')
  })

  it('renders empty state when there are no screens', () => {
    const html = renderToStaticMarkup(
      createElement(TestPatternsTab, {
        showPath: '/tmp/show',
        showName: 'Empty Show',
        screens: [],
        testPatterns: undefined,
        active: true,
        onScreensChange: noop,
        onTestPatternsChange: noop,
      }),
    )

    expect(html).toContain('No screens yet.')
  })

  it('round 5: panel and grid tile size inputs accept math as text', () => {
    const html = renderToStaticMarkup(
      createElement(TestPatternsTab, {
        showPath: '/tmp/show',
        showName: 'Mansion Gala',
        screens: [
          {
            uid: 'u1',
            id: 'SCR01',
            name: 'LED Wall',
            resolution: '768x1536',
            screen_type: 'led',
            panel_resolution: '192x192',
            test_pattern: { style: 'led_color' },
          },
        ],
        testPatterns: undefined,
        active: true,
        onScreensChange: noop,
        onTestPatternsChange: noop,
      }),
    )
    const at = html.indexOf('aria-label="Panel width in pixels"')
    expect(at).toBeGreaterThan(-1)
    expect(html).toContain('aria-label="Panel height in pixels"')
    const tagStart = html.lastIndexOf('<input', at)
    const tag = html.slice(tagStart, html.indexOf('>', at))
    expect(tag).toContain('type="text"')
    expect(tag).toContain('Math ok: *, /, +, -')
    expect(html).not.toContain('\u2014')
  })
})
