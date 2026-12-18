import { describe, expect, it } from 'vitest'
import fixtureData from '../../../docs/specs/fixtures/test_pattern_cases.json'

import { drawPattern } from './draw'
import {
  blendCanvas,
  blendZones,
  centeredGrid,
  derive,
  formatPanelLabel,
  formatRowLetter,
  gridCounts,
  horizontalLineY,
  snapLineCoord,
} from './geometry'
import { computeInfoBlockLayout } from './infoBlock'
import { LimitError, checkCanvasLimits } from './limits'
import { ledPanelColor, safeHexColor } from './palette'
import { DEFAULT_INFO_SETTINGS } from '../components/testPatterns/testPatternState'
import { renderPngBlob, settingsKey } from './render'
import type { Ctx2D, PatternSettings, PatternStyle, TextMeasurer } from './types'

function makeSettings(overrides: Partial<PatternSettings> = {}): PatternSettings {
  return {
    style: 'led_color',
    width: 2688,
    height: 1152,
    label: 'SCR01',
    panel: { w: 192, h: 192 },
    squarePx: 120,
    blend: null,
    info: {
      enabled: true,
      project_name: true,
      screen_id: true,
      display_name: true,
      resolution: true,
      count: true,
      ratio: true,
      generated: true,
      size_percent: 100,
      lines: {
        project_name: 'DEMOSHOWTEMPLATE',
        screen_id: 'SCR01',
        display_name: 'HouseLeft',
        resolution: '2688 × 1152 px',
        count: 'Panels: 14 × 6 (192 × 192 px)',
        ratio: 'Ratio: 2.33 : 1',
        generated: 'Generated 2026-12-18 · LED',
      },
    },
    layers: {
      panel_labels: true,
      edge_labels: true,
      circles: true,
      diagonals: true,
      crosshair: true,
      grid: true,
    },
    ledGray: {
      panel_color_1: '#9c9c9c',
      panel_color_2: '#525252',
      grid_color: '#d62828',
      text_color: '#ffffff',
      crosshair_color: '#ffffff',
      grid_line_px: 3,
      crosshair_px: 4,
      crosshair_length_px: null,
    },
    horizontalLine: {
      enabled: false,
      color: '#00ff00',
      thickness_px: 4,
      y_percent: 50,
      above_info_block: false,
    },
    ...overrides,
  }
}

interface RecordedOp {
  op: string
  fillStyle?: string
  strokeStyle?: string
  text?: string
  args?: number[]
}

function createMockCtx(width: number, height: number): { ctx: Ctx2D; ops: RecordedOp[] } {
  const ops: RecordedOp[] = []
  let fillStyle = '#000000'
  let strokeStyle = '#000000'

  const mock = {
    canvas: { width, height },
    imageSmoothingEnabled: true,
    font: '16px sans-serif',
    lineWidth: 1,
    textAlign: 'left',
    textBaseline: 'alphabetic',
    get fillStyle() {
      return fillStyle
    },
    set fillStyle(v: string) {
      fillStyle = v
    },
    get strokeStyle() {
      return strokeStyle
    },
    set strokeStyle(v: string) {
      strokeStyle = v
    },
    save: () => ops.push({ op: 'save' }),
    restore: () => ops.push({ op: 'restore' }),
    scale: (sx: number, sy: number) => ops.push({ op: 'scale', args: [sx, sy] }),
    clip: () => ops.push({ op: 'clip' }),
    beginPath: () => ops.push({ op: 'beginPath' }),
    closePath: () => ops.push({ op: 'closePath' }),
    rect: (x: number, y: number, w: number, h: number) => ops.push({ op: 'rect', args: [x, y, w, h] }),
    moveTo: (x: number, y: number) => ops.push({ op: 'moveTo', args: [x, y] }),
    lineTo: (x: number, y: number) => ops.push({ op: 'lineTo', args: [x, y] }),
    quadraticCurveTo: () => ops.push({ op: 'quadraticCurveTo' }),
    arc: (x: number, y: number, r: number) => ops.push({ op: 'arc', args: [x, y, r] }),
    setLineDash: () => {},
    fill: () => ops.push({ op: 'fill', fillStyle }),
    stroke: () => ops.push({ op: 'stroke', strokeStyle }),
    fillRect: (x: number, y: number, w: number, h: number) =>
      ops.push({ op: 'fillRect', fillStyle, args: [x, y, w, h] }),
    fillText: (text: string, x: number, y: number) =>
      ops.push({ op: 'fillText', fillStyle, text, args: [x, y] }),
    strokeText: (text: string, x: number, y: number) =>
      ops.push({ op: 'strokeText', strokeStyle, text, args: [x, y] }),
    measureText: (text: string) => ({ width: text.length * 10 }),
  }
  return { ctx: mock as unknown as Ctx2D, ops }
}

const mockMeasure: TextMeasurer = (text, font) => {
  const m = /(\d+(?:\.\d+)?)px/.exec(font)
  const size = m ? Number(m[1]) : 16
  return text.length * size * 0.6
}

interface FixtureCase {
  name: string
  show_name: string
  screen: {
    id?: string
    name?: string
    resolution?: string
    screen_type?: string
    panel_resolution?: string
    blend?: {
      displays: { cols: number; rows: number }
      display_resolution: string
      overlap?: { x: number; y: number }
    }
    test_pattern?: { style?: PatternStyle }
  }
  expect: {
    style?: PatternStyle
    canvas?: { width: number; height: number } | null
    panels?: { cols: number; rows: number; count: number; last_col_px: number; last_row_px: number }
    squares?: { cols: number; rows: number; count: number; last_col_px: number; last_row_px: number }
    blend_vertical_zones?: Array<{ x: number; y: number; width: number; height: number }>
    blend_horizontal_zones?: Array<{ x: number; y: number; width: number; height: number }>
    blend_projectors?: Array<{ label: string; x: number; y: number; width: number; height: number }>
    errors?: string[]
  }
}

function parseWxH(text: string): [number, number] {
  const [w, h] = text.split('x').map(Number)
  return [w, h]
}

describe('test-patterns conformance with shared fixtures', () => {
  const cases = (fixtureData as unknown as { cases: FixtureCase[] }).cases

  const validCases = cases.filter(
    (c) => Boolean(c.screen.resolution) && (!c.expect.errors || c.expect.errors.length === 0),
  )

  it('loads shared conformance cases', () => {
    expect(validCases.length).toBeGreaterThanOrEqual(6)
  })

  for (const tc of validCases) {
    it(`matches Python fixture: ${tc.name}`, () => {
      const [width, height] = parseWxH(tc.screen.resolution!)
      const hasBlend = Boolean(tc.screen.blend)
      const screenType = tc.screen.screen_type ?? 'display'
      const defaultStyle: PatternStyle = hasBlend
        ? 'projection_blend'
        : screenType === 'led'
          ? 'led_color'
          : 'projection'
      const style = tc.screen.test_pattern?.style ?? tc.expect.style ?? defaultStyle
      const [pw, ph] = tc.screen.panel_resolution ? parseWxH(tc.screen.panel_resolution) : [192, 192]

      let blend = null
      if (tc.screen.blend) {
        const [dw, dh] = parseWxH(tc.screen.blend.display_resolution)
        blend = {
          cols: tc.screen.blend.displays.cols,
          rows: tc.screen.blend.displays.rows,
          displayW: dw,
          displayH: dh,
          overlapX: tc.screen.blend.overlap?.x ?? 0,
          overlapY: tc.screen.blend.overlap?.y ?? 0,
        }
      }

      const derived = derive(
        makeSettings({
          style,
          width,
          height,
          panel: { w: pw, h: ph },
          squarePx: 120,
          blend,
        }),
      )

      if (tc.expect.panels) {
        expect(derived.panels).toMatchObject(tc.expect.panels)
      }
      if (tc.expect.squares) {
        expect(derived.squares).toMatchObject(tc.expect.squares)
      }
      if (tc.expect.blend_vertical_zones) {
        expect(derived.blend?.zones.vertical).toEqual(tc.expect.blend_vertical_zones)
      }
      if (tc.expect.blend_horizontal_zones) {
        expect(derived.blend?.zones.horizontal).toEqual(tc.expect.blend_horizontal_zones)
      }
      if (tc.expect.blend_projectors) {
        expect(derived.blend?.zones.projectors).toEqual(tc.expect.blend_projectors)
      }
    })
  }
})

describe('geometry helpers', () => {
  it('computes gridCounts with exact and partial edges', () => {
    expect(gridCounts(2688, 1152, 192, 192)).toEqual({
      cols: 14,
      rows: 6,
      count: 84,
      last_col_px: 192,
      last_row_px: 192,
    })
    expect(gridCounts(2690, 1100, 192, 192)).toEqual({
      cols: 15,
      rows: 6,
      count: 90,
      last_col_px: 2,
      last_row_px: 140,
    })
  })

  it('computes blendCanvas and blendZones', () => {
    const layout = { cols: 2, rows: 1, displayW: 1920, displayH: 1080, overlapX: 200, overlapY: 0 }
    expect(blendCanvas(layout)).toEqual({ width: 3640, height: 1080 })
    const zones = blendZones(layout)
    expect(zones.vertical).toEqual([{ x: 1720, y: 0, width: 200, height: 1080 }])
    expect(zones.horizontal).toEqual([])
    expect(zones.projectors).toHaveLength(2)
  })

  it('formats panel labels with zero padding', () => {
    expect(formatPanelLabel(0, 0, 14, 6)).toBe('C01·R1')
    expect(formatPanelLabel(13, 5, 14, 6)).toBe('C14·R6')
    expect(formatPanelLabel(0, 0, 120, 12)).toBe('C001·R01')
  })

  it('formats projection row letters A..Z, AA..', () => {
    expect(formatRowLetter(0)).toBe('A')
    expect(formatRowLetter(25)).toBe('Z')
    expect(formatRowLetter(26)).toBe('AA')
    expect(formatRowLetter(27)).toBe('AB')
  })

  it('centers an overscan blend raster on the screen (8640x1080, 5 x 1920, overlap 200 = 8800)', () => {
    const layout = { cols: 5, rows: 1, displayW: 1920, displayH: 1080, overlapX: 200, overlapY: 0 }
    expect(blendCanvas(layout)).toEqual({ width: 8800, height: 1080 })
    const zones = blendZones(layout, 8640, 1080)
    expect(zones.vertical.map((z) => z.x)).toEqual([1640, 3360, 5080, 6800])
    expect(zones.projectors.map((p) => p.x)).toEqual([-80, 1640, 3360, 5080, 6800])
    // exact fit is unchanged
    const fit = blendZones({ ...layout, overlapX: 240 }, 8640, 1080)
    expect(fit.projectors.map((p) => p.x)).toEqual([0, 1680, 3360, 5040, 6720])
  })

  it('snaps whole-pixel line coordinates (half-pixel offset for odd widths)', () => {
    expect(snapLineCoord(100, 1)).toBe(100.5)
    expect(snapLineCoord(100, 3)).toBe(100.5)
    expect(snapLineCoord(100, 2)).toBe(100)
    expect(snapLineCoord(100, 4)).toBe(100)
  })

  it('computes horizontalLineY clamped to canvas bounds', () => {
    expect(horizontalLineY(1080, 4, 0)).toBe(0)
    expect(horizontalLineY(1080, 4, 50)).toBe(538)
    expect(horizontalLineY(1080, 4, 100)).toBe(1076)
    expect(horizontalLineY(1080, 4, -20)).toBe(0)
    expect(horizontalLineY(1080, 4, 150)).toBe(1076)
  })
})

describe('palette', () => {
  it('assigns non-matching neighbour colours on a 20x12 LED wall', () => {
    for (let r = 0; r < 12; r++) {
      for (let c = 0; c < 20; c++) {
        const cur = ledPanelColor(c, r)
        if (c > 0) expect(cur).not.toBe(ledPanelColor(c - 1, r))
        if (r > 0) expect(cur).not.toBe(ledPanelColor(c, r - 1))
      }
    }
  })

  it('validates #RRGGBB hex colours strictly', () => {
    expect(safeHexColor('#00ff00', '#ffffff')).toBe('#00ff00')
    expect(safeHexColor('red', '#ffffff')).toBe('#ffffff')
    expect(safeHexColor('url(evil)', '#ffffff')).toBe('#ffffff')
  })
})

describe('limits and LimitError', () => {
  it('classifies ok, warn_large, and too_large canvases', () => {
    expect(checkCanvasLimits(1920, 1080).status).toBe('ok')
    expect(checkCanvasLimits(12000, 10000).status).toBe('warn_large')
    expect(checkCanvasLimits(16385, 1080).status).toBe('too_large')
    expect(checkCanvasLimits(16384, 16385).status).toBe('too_large')
  })

  it('refuses over-limit renderPngBlob with LimitError', async () => {
    await expect(renderPngBlob(makeSettings({ width: 16385, height: 1080 }))).rejects.toBeInstanceOf(
      LimitError,
    )
    await expect(renderPngBlob(makeSettings({ width: 16384, height: 16385 }))).rejects.toBeInstanceOf(
      LimitError,
    )
  })
})

describe('infoBlock layout', () => {
  it('returns null when master info.enabled is false', () => {
    const s = makeSettings()
    s.info.enabled = false
    expect(computeInfoBlockLayout(s, mockMeasure)).toBeNull()
  })

  it('returns null when all individual lines are switched off', () => {
    const s = makeSettings()
    s.info.project_name = false
    s.info.screen_id = false
    s.info.display_name = false
    s.info.resolution = false
    s.info.count = false
    s.info.ratio = false
    s.info.generated = false
    expect(computeInfoBlockLayout(s, mockMeasure)).toBeNull()
  })

  it('shrinks to fit <= 80% of canvas width and height on small canvases', () => {
    const s = makeSettings({ width: 400, height: 300 })
    s.info.size_percent = 200
    const layout = computeInfoBlockLayout(s, mockMeasure)
    expect(layout).not.toBeNull()
    expect(layout!.shrunkToFit).toBe(true)
    expect(layout!.width).toBeLessThanOrEqual(400 * 0.8 + 0.01)
    expect(layout!.height).toBeLessThanOrEqual(300 * 0.8 + 0.01)
  })

  it('includes blend_summary only for projection_blend', () => {
    const proj = makeSettings({ style: 'projection' })
    proj.info.lines.blend_summary = '2 projectors · 1920 × 1080 · overlap 200 px'
    expect(computeInfoBlockLayout(proj, mockMeasure)?.lines.some((l) => l.key === 'blend_summary')).toBe(
      false,
    )

    const blended = makeSettings({ style: 'projection_blend' })
    blended.info.lines.blend_summary = '2 projectors · 1920 × 1080 · overlap 200 px'
    expect(
      computeInfoBlockLayout(blended, mockMeasure)?.lines.some((l) => l.key === 'blend_summary'),
    ).toBe(true)
  })
})

describe('drawPattern across all 4 styles, info.enabled, and horizontal_line layering', () => {
  it('draws all four styles with opaque background first', () => {
    const styles: PatternStyle[] = ['led_color', 'led_gray', 'projection', 'projection_blend']
    for (const style of styles) {
      const s = makeSettings({
        style,
        width: style === 'projection_blend' ? 3640 : 1920,
        height: 1080,
        blend:
          style === 'projection_blend'
            ? { cols: 2, rows: 1, displayW: 1920, displayH: 1080, overlapX: 200, overlapY: 0 }
            : null,
      })
      const { ctx, ops } = createMockCtx(s.width, s.height)
      drawPattern(ctx, s)
      const firstFillRect = ops.find((o) => o.op === 'fillRect')
      expect(firstFillRect?.args).toEqual([0, 0, s.width, s.height])
      if (style === 'projection_blend') {
        const texts = ops.filter((o) => o.op === 'fillText').map((o) => o.text)
        expect(texts).toContain('BLEND 200 px')
        expect(texts).toContain('P1')
        expect(texts).toContain('P2')
      }
    }
  })

  it('draws horizontal line underneath info block when above_info_block is false', () => {
    const s = makeSettings({
      horizontalLine: {
        enabled: true,
        color: '#00ff00',
        thickness_px: 6,
        y_percent: 50,
        above_info_block: false,
      },
    })
    const { ctx, ops } = createMockCtx(s.width, s.height)
    drawPattern(ctx, s)

    const hLineIdx = ops.findIndex(
      (o) =>
        o.op === 'fillRect' &&
        o.fillStyle === '#00ff00' &&
        o.args?.[0] === 0 &&
        o.args?.[2] === s.width &&
        o.args?.[3] === 6,
    )
    const infoTextIdx = ops.findIndex((o) => o.op === 'fillText' && o.text === 'SCR01')
    expect(hLineIdx).toBeGreaterThan(-1)
    expect(infoTextIdx).toBeGreaterThan(hLineIdx)
  })

  it('draws horizontal line ON TOP of info block when above_info_block is true', () => {
    const s = makeSettings({
      horizontalLine: {
        enabled: true,
        color: '#00ff00',
        thickness_px: 6,
        y_percent: 50,
        above_info_block: true,
      },
    })
    const { ctx, ops } = createMockCtx(s.width, s.height)
    drawPattern(ctx, s)

    const hLineIdx = ops.findIndex(
      (o) =>
        o.op === 'fillRect' &&
        o.fillStyle === '#00ff00' &&
        o.args?.[0] === 0 &&
        o.args?.[2] === s.width &&
        o.args?.[3] === 6,
    )
    const infoTextIdx = ops.findIndex((o) => o.op === 'fillText' && o.text === 'SCR01')
    expect(infoTextIdx).toBeGreaterThan(-1)
    expect(hLineIdx).toBeGreaterThan(infoTextIdx)
  })

  it('omits the entire info block when info.enabled is false', () => {
    const s = makeSettings()
    s.info.enabled = false
    const { ctx, ops } = createMockCtx(s.width, s.height)
    drawPattern(ctx, s)

    expect(ops.some((o) => o.op === 'fillText' && o.text === 'SCR01')).toBe(false)
    expect(ops.some((o) => o.op === 'fillText' && o.text === 'DEMOSHOWTEMPLATE')).toBe(false)
  })
})

describe('settingsKey', () => {
  it('is deterministic and sensitive to info.enabled and above_info_block', () => {
    const a = makeSettings()
    const b = makeSettings()
    expect(settingsKey(a)).toBe(settingsKey(b))

    const c = makeSettings()
    c.info.enabled = false
    expect(settingsKey(c)).not.toBe(settingsKey(a))

    const d = makeSettings()
    d.horizontalLine.above_info_block = true
    expect(settingsKey(d)).not.toBe(settingsKey(a))
  })
})

describe('centered projection grid', () => {
  it('is mirror-symmetrical around the center for 3640 x 1080 with 120 px squares', () => {
    const width = 3640
    const grid = centeredGrid(width, 120)
    expect(grid.lines).toContain(1820)
    for (const x of grid.lines) {
      const mirrored = grid.lines.some((other) => Math.abs(other - (width - x)) < 1e-6)
      expect(mirrored).toBe(true)
    }
    // Partial edge cells are 20 px on both sides.
    expect(grid.cells[0].end - grid.cells[0].start).toBeCloseTo(20)
    const last = grid.cells[grid.cells.length - 1]
    expect(last.end - last.start).toBeCloseTo(20)
  })

  it('leaves 1920 x 1080 unchanged (lines every 120 px from 0)', () => {
    const grid = centeredGrid(1920, 120)
    expect(grid.lines[0]).toBeCloseTo(120)
    expect(grid.lines).toHaveLength(15)
    expect(grid.cells[0].end - grid.cells[0].start).toBeCloseTo(120)
  })
})

describe('custom Project Name', () => {
  const measure: TextMeasurer = (text) => text.length * 10
  it('draws the resolved project name line (custom override comes resolved from the backend)', () => {
    const settings = makeSettings()
    settings.info.lines = { ...settings.info.lines, project_name: 'GALA NIGHT' }
    const layout = computeInfoBlockLayout(settings, measure)
    const line = layout?.lines.find((l) => l.key === 'project_name')
    expect(line?.text).toBe('GALA NIGHT')
  })

  it('defaults the override to blank so the show name is used', () => {
    expect(DEFAULT_INFO_SETTINGS.project_name_override).toBe('')
  })

  it('round 6: draws panel and edge labels after all geometry and the horizontal line, before the info block', () => {
    const styles: PatternStyle[] = ['led_color', 'led_gray', 'projection', 'projection_blend']
    for (const style of styles) {
      const s = makeSettings({
        style,
        width: style === 'projection_blend' ? 3640 : 1920,
        height: 1080,
        blend:
          style === 'projection_blend'
            ? { cols: 2, rows: 1, displayW: 1920, displayH: 1080, overlapX: 200, overlapY: 0 }
            : null,
        horizontalLine: {
          enabled: true,
          color: '#00ff00',
          thickness_px: 6,
          y_percent: 50,
          above_info_block: false,
        },
      })
      const { ctx, ops } = createMockCtx(s.width, s.height)
      drawPattern(ctx, s)
      const isLed = style === 'led_color' || style === 'led_gray'
      const labelIdx = ops
        .map((o, i) => ({ o, i }))
        .filter(({ o }) => o.op === 'fillText' && (isLed ? /^C\d+/.test(o.text ?? '') : /^(1|A)$/.test(o.text ?? '')))
        .map(({ i }) => i)
      expect(labelIdx.length).toBeGreaterThan(0)
      const firstLabel = Math.min(...labelIdx)
      const lastArc = ops.map((o) => o.op).lastIndexOf('arc')
      const hLineIdx = ops.findIndex((o) => o.op === 'fillRect' && o.fillStyle === '#00ff00')
      const infoTextIdx = ops.findIndex((o) => o.op === 'fillText' && o.text === 'SCR01')
      expect(firstLabel).toBeGreaterThan(lastArc)
      expect(firstLabel).toBeGreaterThan(hLineIdx)
      expect(infoTextIdx).toBeGreaterThan(Math.max(...labelIdx))
      if (style === 'projection_blend') {
        const badgeIdx = ops.findIndex((o) => o.op === 'fillText' && o.text === 'P1')
        expect(firstLabel).toBeGreaterThan(badgeIdx)
      }
    }
  })
})
