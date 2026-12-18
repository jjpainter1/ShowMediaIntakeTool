import type { BlendLayout, PatternHorizontalLineSettings, PatternInfoSettings, PatternLayerSettings, PatternLedGraySettings, PatternStyle, ScreenType, ShowConfigData, TestPatternScreenResult, TestPatternSettings } from '../../lib/api'
import { blendCanvas } from '../../test-patterns'

export type ScreenDraft = ShowConfigData['screens'][number]

export type OverrideGroupKey = 'info' | 'layers' | 'horizontal_line' | 'projection' | 'led_gray'

export const STYLE_OPTIONS: { value: PatternStyle; label: string; shortLabel: string }[] = [
  { value: 'led_color', label: 'LED Color', shortLabel: 'LED Color' },
  { value: 'led_gray', label: 'LED Gray', shortLabel: 'LED Gray' },
  { value: 'projection', label: 'Projection', shortLabel: 'Projection' },
  { value: 'projection_blend', label: 'Blended Projection', shortLabel: 'Blended' }
]

export const SCREEN_TYPE_OPTIONS: { value: ScreenType; label: string }[] = [
  { value: 'led', label: 'LED' },
  { value: 'projection', label: 'Projection' },
  { value: 'display', label: 'Display' }
]

export const HORIZONTAL_LINE_SWATCHES: { color: string; label: string }[] = [
  { color: '#00ff00', label: 'Green' },
  { color: '#00e5ff', label: 'Cyan' },
  { color: '#ff00ff', label: 'Magenta' },
  { color: '#ffee00', label: 'Yellow' },
  { color: '#ffffff', label: 'White' },
  { color: '#ff3b30', label: 'Red' }
]

export const DEFAULT_INFO_SETTINGS: Required<PatternInfoSettings> = {
  enabled: true,
  project_name: true,
  project_name_override: '',
  screen_id: true,
  display_name: true,
  resolution: true,
  count: true,
  ratio: true,
  generated: true,
  size_percent: 100
}

export const DEFAULT_LAYER_SETTINGS: Required<PatternLayerSettings> = {
  panel_labels: true,
  edge_labels: true,
  circles: true,
  diagonals: true,
  crosshair: true,
  grid: true
}

export const DEFAULT_HORIZONTAL_LINE_SETTINGS: Required<PatternHorizontalLineSettings> = {
  enabled: false,
  color: '#00ff00',
  thickness_px: 4,
  y_percent: 50,
  above_info_block: false
}

export const DEFAULT_PROJECTION_SETTINGS: { square_px: number } = { square_px: 120 }

export const DEFAULT_LED_GRAY_SETTINGS: Required<PatternLedGraySettings> = {
  panel_color_1: '#9c9c9c',
  panel_color_2: '#525252',
  grid_color: '#d62828',
  text_color: '#ffffff',
  crosshair_color: '#ffffff',
  grid_line_px: 3,
  crosshair_px: 4,
  crosshair_length_px: null
}

export const DEFAULT_BLEND_LAYOUT: BlendLayout = {
  displays: { cols: 2, rows: 1 },
  display_resolution: '1920x1080',
  overlap: { x: 200, y: 0 }
}

export function effectiveScreenType(screen: ScreenDraft): ScreenType {
  return screen.screen_type ?? 'projection'
}

export function effectiveScreenStyle(screen: ScreenDraft): PatternStyle {
  return screen.test_pattern?.style ?? (effectiveScreenType(screen) === 'led' ? 'led_color' : 'projection')
}

export function screenStyleBadge(screen: ScreenDraft): string {
  const style = effectiveScreenStyle(screen)
  if (style !== 'projection_blend') {
    const option = STYLE_OPTIONS.find(o => o.value === style)
    return option?.shortLabel ?? style
  }
  
  const cols = screen.blend?.displays?.cols
  const rows = screen.blend?.displays?.rows
  
  if (typeof cols === 'number' && typeof rows === 'number') {
    return `Blended ${cols}×${rows}`
  }
  
  return 'Blended'
}

export function parseWxH(text: string | undefined): { w: number; h: number } | null {
  if (!text) return null
  const trimmed = text.trim()
  const parts = trimmed.toLowerCase().split('x')
  if (parts.length !== 2) return null
  
  const [wStr, hStr] = parts.map(s => s.trim())
  const w = parseInt(wStr, 10)
  const h = parseInt(hStr, 10)
  
  if (!Number.isInteger(w) || !Number.isInteger(h) || w <= 0 || h <= 0) return null
  
  return { w, h }
}

export function formatWxH(w: number, h: number): string {
  return `${Math.round(w)}x${Math.round(h)}`
}

export function isGroupUsingDefaults(screen: ScreenDraft, group: OverrideGroupKey): boolean {
  return screen.test_pattern?.overrides?.[group] === undefined
}

export function cleanupScreenTestPattern(screen: ScreenDraft): ScreenDraft {
  const testPattern = { ...screen.test_pattern }
  
  if (testPattern.overrides) {
    const keys = Object.keys(testPattern.overrides) as OverrideGroupKey[]
    for (const key of keys) {
      if (testPattern.overrides[key] === undefined || testPattern.overrides[key] === null) {
        delete testPattern.overrides[key]
      }
    }
    
    if (Object.keys(testPattern.overrides).length === 0) {
      delete testPattern.overrides
    }
  }
  
  if (!testPattern.style && !testPattern.overrides) {
    return { ...screen, test_pattern: undefined }
  }
  
  return { ...screen, test_pattern: testPattern }
}

export function setGroupUseDefaults<K extends OverrideGroupKey>(
  screen: ScreenDraft,
  group: K,
  useDefaults: boolean,
  seedValue?: NonNullable<TestPatternSettings[K]>
): ScreenDraft {
  const nextOverrides = { ...(screen.test_pattern?.overrides ?? {}) }
  if (useDefaults) {
    delete nextOverrides[group]
    return cleanupScreenTestPattern({
      ...screen,
      test_pattern: {
        ...screen.test_pattern,
        overrides: nextOverrides,
      },
    })
  }
  nextOverrides[group] = seedValue ? { ...seedValue } : {}
  return {
    ...screen,
    test_pattern: {
      ...screen.test_pattern,
      overrides: nextOverrides,
    },
  }
}

export function updateScreenGroupOverride<K extends OverrideGroupKey>(
  screen: ScreenDraft,
  group: K,
  patch: Partial<NonNullable<TestPatternSettings[K]>>,
  seedValue?: NonNullable<TestPatternSettings[K]>
): ScreenDraft {
  const prevOverrides = screen.test_pattern?.overrides ?? {}
  // First edit while inheriting show defaults: seed the override from the
  // effective values so the other fields in the group don't jump.
  const base = prevOverrides[group] ?? (seedValue ? { ...seedValue } : {})
  return {
    ...screen,
    test_pattern: {
      ...screen.test_pattern,
      overrides: {
        ...prevOverrides,
        [group]: {
          ...base,
          ...patch,
        },
      },
    },
  }
}

export function updateShowDefaultGroup<K extends OverrideGroupKey>(
  testPatterns: TestPatternSettings | undefined,
  group: K,
  patch: Partial<NonNullable<TestPatternSettings[K]>>
): TestPatternSettings {
  const defaults = { ...testPatterns }
  defaults[group] = {
    ...(defaults[group] ?? {}),
    ...patch
  }
  
  return defaults
}

export function setScreenStyle(screen: ScreenDraft, style: PatternStyle): ScreenDraft {
  const newScreen: ScreenDraft = {
    ...screen,
    test_pattern: {
      ...screen.test_pattern,
      style,
    },
  }
  
  if (style === 'projection_blend') {
    if (!newScreen.blend) {
      newScreen.blend = {
        displays: { ...DEFAULT_BLEND_LAYOUT.displays },
        display_resolution: DEFAULT_BLEND_LAYOUT.display_resolution,
        overlap: { x: 200, y: 0 }
      }
    } else {
      // Ensure blend has required fields if partially defined
      const existingBlend = newScreen.blend
      newScreen.blend = {
        displays: {
          cols: existingBlend.displays?.cols ?? DEFAULT_BLEND_LAYOUT.displays.cols,
          rows: existingBlend.displays?.rows ?? DEFAULT_BLEND_LAYOUT.displays.rows
        },
        display_resolution: existingBlend.display_resolution ?? DEFAULT_BLEND_LAYOUT.display_resolution,
        overlap: {
          x: existingBlend.overlap?.x ?? 200,
          y: existingBlend.overlap?.y ?? 0
        }
      }
    }
    
    newScreen.blend = fitBlendOverlapToScreen(newScreen, newScreen.blend)

    if (!newScreen.screen_type || newScreen.screen_type === 'led') {
      newScreen.screen_type = 'projection'
    }
  } else {
    // A blend layout is only valid with the Blended projection style, so drop it
    // when switching away; otherwise validation fails and the preview freezes.
    if (newScreen.blend !== undefined) {
      delete newScreen.blend
    }
  }

  if (style === 'led_color' || style === 'led_gray') {
    if (!newScreen.screen_type) {
      newScreen.screen_type = 'led'
    }
    
    if (!newScreen.panel_resolution) {
      newScreen.panel_resolution = '192x192'
    }
  }
  
  return newScreen
}

export function setScreenType(screen: ScreenDraft, screenType: ScreenType): ScreenDraft {
  const newScreen = { ...screen }
  
  newScreen.screen_type = screenType
  
  if (screenType === 'led' && !newScreen.panel_resolution) {
    newScreen.panel_resolution = '192x192'
  }
  
  return newScreen
}


/**
 * The screen resolution is the source of truth for a blend: compute the overlap
 * that makes cols x rows projectors of display_resolution cover exactly that
 * canvas. Overlap is 0 on an axis with a single projector, and never negative.
 */
export function fitBlendOverlapToScreen(screen: ScreenDraft, blend: BlendLayout): BlendLayout {
  const screenDims = parseWxH(screen.resolution)
  const displayDims = parseWxH(blend.display_resolution)
  if (!screenDims || !displayDims) return blend

  const cols = blend.displays?.cols ?? DEFAULT_BLEND_LAYOUT.displays.cols
  const rows = blend.displays?.rows ?? DEFAULT_BLEND_LAYOUT.displays.rows
  const fit = (count: number, displaySize: number, screenSize: number) =>
    count > 1 ? Math.max(0, Math.round((count * displaySize - screenSize) / (count - 1))) : 0

  return {
    ...blend,
    overlap: {
      x: fit(cols, displayDims.w, screenDims.w),
      y: fit(rows, displayDims.h, screenDims.h),
    },
  }
}

export type BlendLayoutPatch = {
  displays?: { cols: number; rows: number }
  display_resolution?: string
  overlap?: { x: number; y: number }
}

/**
 * Apply a blend layout edit. Changing cols/rows/projector size re-fits the
 * overlap to the screen resolution; editing the overlap itself is left as typed.
 */
export function updateScreenBlend(screen: ScreenDraft, patch: BlendLayoutPatch): ScreenDraft {
  const current = screen.blend ?? {
    displays: { ...DEFAULT_BLEND_LAYOUT.displays },
    display_resolution: DEFAULT_BLEND_LAYOUT.display_resolution,
    overlap: { ...(DEFAULT_BLEND_LAYOUT.overlap ?? { x: 200, y: 0 }) },
  }
  let next: BlendLayout = {
    ...current,
    ...patch,
    displays: { ...current.displays, ...(patch.displays ?? {}) },
    overlap: { ...(current.overlap ?? { x: 0, y: 0 }), ...(patch.overlap ?? {}) },
  }
  const refit = patch.displays !== undefined || patch.display_resolution !== undefined
  if (refit && patch.overlap === undefined) {
    next = fitBlendOverlapToScreen(screen, next)
  }
  return { ...screen, blend: next }
}

/** Plain-English errors when the blend layout can't cover the screen. */
export function blendFitWarnings(screen: ScreenDraft): string[] {
  const blend = screen.blend
  const screenDims = parseWxH(screen.resolution)
  if (!blend || !screenDims) return []
  const displayDims = parseWxH(blend.display_resolution)
  if (!displayDims) return []
  const cols = blend.displays?.cols ?? 1
  const rows = blend.displays?.rows ?? 1
  const warnings: string[] = []
  const shortW = cols * displayDims.w < screenDims.w
  const shortH = rows * displayDims.h < screenDims.h
  if (shortW) {
    warnings.push(
      cols + ' × ' + displayDims.w + " px projectors can't cover the " + screenDims.w + ' px screen width.',
    )
  }
  if (shortH) {
    warnings.push(
      rows + ' × ' + displayDims.h + " px projectors can't cover the " + screenDims.h + ' px screen height.',
    )
  }
  const canvas = computeBlendCanvasResolution(blend)
  if (canvas && ((canvas.width < screenDims.w && !shortW) || (canvas.height < screenDims.h && !shortH))) {
    warnings.push(
      'The blend layout makes a ' + canvas.width + ' × ' + canvas.height + ' px canvas, which can\'t cover this ' + screenDims.w + ' × ' + screenDims.h + ' px screen. Add projectors or reduce the overlap.',
    )
  }
  return warnings
}

/**
 * Informational note when the blend raster is larger than the screen (overscan).
 * The raster is centered on the screen, so this is valid, not an error.
 */
export function blendOverscanNote(screen: ScreenDraft): string | null {
  const screenDims = parseWxH(screen.resolution)
  const canvas = computeBlendCanvasResolution(screen.blend)
  if (!screenDims || !canvas) return null
  const { width: bw, height: bh } = canvas
  if (bw < screenDims.w || bh < screenDims.h || (bw === screenDims.w && bh === screenDims.h)) return null
  const parts: string[] = []
  if (bw > screenDims.w) {
    const left = Math.floor((bw - screenDims.w) / 2)
    const right = bw - screenDims.w - left
    parts.push(left === right ? left + ' px overscan per side' : left + ' px overscan left, ' + right + ' px right')
  }
  if (bh > screenDims.h) {
    const top = Math.floor((bh - screenDims.h) / 2)
    const bottom = bh - screenDims.h - top
    parts.push(top === bottom ? top + ' px overscan top and bottom' : top + ' px overscan top, ' + bottom + ' px bottom')
  }
  return (
    'Blend raster is ' + bw + ' x ' + bh + ', centered on ' + screenDims.w + ' x ' + screenDims.h +
    ' (' + parts.join('; ') + ')'
  )
}

/** True when the blend raster is smaller than the screen on either axis. */
export function blendCannotCover(screen: ScreenDraft): boolean {
  const screenDims = parseWxH(screen.resolution)
  const canvas = computeBlendCanvasResolution(screen.blend)
  if (!screenDims || !canvas) return false
  return canvas.width < screenDims.w || canvas.height < screenDims.h
}

export function computeBlendCanvasResolution(blend: BlendLayout | undefined): { width: number; height: number; text: string } | null {
  if (!blend?.display_resolution) return null
  
  const resolution = parseWxH(blend.display_resolution)
  if (!resolution) return null
  
  const cols = blend.displays?.cols ?? DEFAULT_BLEND_LAYOUT.displays.cols
  const rows = blend.displays?.rows ?? DEFAULT_BLEND_LAYOUT.displays.rows
  const overlapX = blend.overlap?.x ?? DEFAULT_BLEND_LAYOUT.overlap?.x ?? 0
  const overlapY = blend.overlap?.y ?? DEFAULT_BLEND_LAYOUT.overlap?.y ?? 0
  
  if (cols < 1 || rows < 1 || overlapX < 0 || overlapY < 0) return null
  
  const result = blendCanvas({
    cols,
    rows,
    displayW: resolution.w,
    displayH: resolution.h,
    overlapX,
    overlapY
  })
  
  if (result.width > 0 && result.height > 0) {
    return { width: result.width, height: result.height, text: formatWxH(result.width, result.height) }
  }
  
  return null
}

export function applyBlendResolutionToScreen(screen: ScreenDraft): ScreenDraft {
  const resolution = computeBlendCanvasResolution(screen.blend)
  if (!resolution) return screen
  
  return { ...screen, resolution: resolution.text }
}

function mergeDefaults<T extends Record<string, unknown>>(defaults: T, overrides?: Partial<T>): Required<T> {
  return { ...defaults, ...(overrides ?? {}) } as Required<T>
}

export function resolvedShowDefaults(testPatterns: TestPatternSettings | undefined) {
  const defaults = testPatterns ?? {}
  
  return {
    info: mergeDefaults(DEFAULT_INFO_SETTINGS, defaults.info),
    layers: mergeDefaults(DEFAULT_LAYER_SETTINGS, defaults.layers),
    horizontal_line: mergeDefaults(DEFAULT_HORIZONTAL_LINE_SETTINGS, defaults.horizontal_line),
    projection: { square_px: defaults.projection?.square_px ?? DEFAULT_PROJECTION_SETTINGS.square_px },
    led_gray: mergeDefaults(DEFAULT_LED_GRAY_SETTINGS, defaults.led_gray)
  }
}

export function resolvedScreenSettings(screen: ScreenDraft, testPatterns: TestPatternSettings | undefined, checked?: TestPatternScreenResult) {
  const showDefaults = resolvedShowDefaults(testPatterns)
  
  // The local draft is the source of truth for the controls. The backend check
  // result can lag behind or drop values while a screen has an error, which made
  // toggles look stuck. `checked` is kept for derived readouts and errors only.
  void checked
  const overrides = screen.test_pattern?.overrides ?? {}
  
  return {
    info: mergeDefaults(showDefaults.info, overrides.info),
    layers: mergeDefaults(showDefaults.layers, overrides.layers),
    horizontal_line: mergeDefaults(showDefaults.horizontal_line, overrides.horizontal_line),
    projection: { square_px: overrides.projection?.square_px ?? showDefaults.projection.square_px },
    led_gray: mergeDefaults(showDefaults.led_gray, overrides.led_gray)
  }
}

export function fieldErrorsForScreen(checked: TestPatternScreenResult | undefined): Record<string, string> {
  const errors: Record<string, string> = {}
  
  if (!checked?.errors) return errors
  
  for (const error of checked.errors) {
    let field = error.field
    
    // Normalize prefixes
    field = field
      .replace(/^screens\[\d+\]\./, '')
      .replace(/^test_pattern\.overrides\./, '')
      .replace(/^test_patterns\./, '')
    
    // Map to canonical keys
    const keyMap: Record<string, string> = {
      'panel_resolution': 'panel_resolution',
      'blend.overlap.x': 'blend.overlap.x',
      'horizontal_line.thickness_px': 'horizontal_line.thickness_px',
      'info.size_percent': 'info.size_percent',
      'led_gray.grid_line_px': 'led_gray.grid_line_px',
      'projection.square_px': 'projection.square_px'
    }
    
    const canonicalKey = keyMap[field] ?? field
    
    if (!errors[canonicalKey]) {
      errors[canonicalKey] = error.message
    }
  }
  
  return errors
}
