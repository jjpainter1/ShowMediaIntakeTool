/** Plain data types for the self-contained test pattern renderer. No external imports. */

export type PatternStyle = 'led_color' | 'led_gray' | 'projection' | 'projection_blend'

export type ScreenType = 'led' | 'projection' | 'display'

export type InfoKey =
  | 'project_name'
  | 'screen_id'
  | 'display_name'
  | 'resolution'
  | 'count'
  | 'ratio'
  | 'blend_summary'
  | 'generated'

export interface PatternInfoConfig {
  /** Master switch for the entire info block plate and all lines. Default true. */
  enabled: boolean
  project_name: boolean
  screen_id: boolean
  display_name: boolean
  resolution: boolean
  count: boolean
  ratio: boolean
  generated: boolean
  size_percent: number
  /** Pre-formatted text lines resolved by Python (or caller). */
  lines: Partial<Record<InfoKey, string>>
}

export interface PatternLayerConfig {
  panel_labels: boolean
  edge_labels: boolean
  circles: boolean
  diagonals: boolean
  crosshair: boolean
  grid: boolean
}

export interface PatternLedGrayConfig {
  panel_color_1: string
  panel_color_2: string
  grid_color: string
  text_color: string
  crosshair_color: string
  grid_line_px: number
  crosshair_px: number
  /** null means full-span crosshair across the entire canvas. */
  crosshair_length_px: number | null
}

export interface PatternHorizontalLineConfig {
  enabled: boolean
  color: string
  thickness_px: number
  y_percent: number
  /** false = drawn underneath info block plate; true = drawn on top of info block plate. */
  above_info_block: boolean
}

export interface BlendConfig {
  cols: number
  rows: number
  displayW: number
  displayH: number
  overlapX: number
  overlapY: number
}

export interface PatternSettings {
  style: PatternStyle
  width: number
  height: number
  label?: string
  panel?: { w: number; h: number }
  squarePx?: number
  blend?: BlendConfig | null
  info: PatternInfoConfig
  layers: PatternLayerConfig
  ledGray: PatternLedGrayConfig
  horizontalLine: PatternHorizontalLineConfig
}

export interface Rect {
  x: number
  y: number
  width: number
  height: number
}

export interface DrawOptions {
  /** Scale factor applied to the drawing context (used by preview). */
  scale?: number
  /** Optional clip region in canvas coordinates. */
  region?: Rect
  /** Font family override (defaults to loaded Inter or sans-serif). */
  fontFamily?: string
}

export interface GridCounts {
  cols: number
  rows: number
  count: number
  last_col_px: number
  last_row_px: number
}

export interface BlendZoneRect {
  x: number
  y: number
  width: number
  height: number
}

export interface BlendProjectorRect {
  label: string
  x: number
  y: number
  width: number
  height: number
}

export interface BlendZones {
  vertical: BlendZoneRect[]
  horizontal: BlendZoneRect[]
  projectors: BlendProjectorRect[]
}

export interface Derived {
  width: number
  height: number
  ratio: number
  panels?: GridCounts & { panel_w: number; panel_h: number }
  squares?: GridCounts & { square_px: number }
  blend?: {
    canvasW: number
    canvasH: number
    zones: BlendZones
  }
  cornerCircleRadius: number
  centerOuterRadius: number
  centerInnerRadius: number
  horizontalLineY: number
}

/** Minimal 2D context interface shared by CanvasRenderingContext2D and OffscreenCanvasRenderingContext2D. */
export type Ctx2D = CanvasRenderingContext2D | OffscreenCanvasRenderingContext2D

export type TextMeasurer = (text: string, font: string) => number

export interface InfoBlockLineLayout {
  key: InfoKey
  text: string
  weight: number
  fontSize: number
  color: string
  /** Baseline Y coordinate relative to plate top (in canvas pixels). */
  y: number
}

export interface InfoBlockLayout {
  x: number
  y: number
  width: number
  height: number
  paddingX: number
  paddingY: number
  radius: number
  borderWidth: number
  accentColor: string
  scale: number
  shrunkToFit: boolean
  lines: InfoBlockLineLayout[]
}
