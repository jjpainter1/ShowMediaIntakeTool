/** Colour palettes and style accents matching the approved round-3 mockups. */

import type { PatternStyle } from './types'

/** Rich dark-saturated LED panel colours (neighbours never share a colour). */
export const LED_COLOR_PALETTE: readonly string[] = [
  '#0f4c5c', // deep teal
  '#3b5221', // olive green
  '#5f3d12', // dark amber
  '#5c1a33', // dark burgundy
  '#232c68', // deep indigo
  '#1b4332', // forest green
  '#4a1f5c', // dark plum
  '#0d3b66', // navy blue
  '#6b2d1a', // burnt sienna
  '#1f4e5f', // slate cyan
  '#4f4a19', // dark ochre
  '#3d1e4f', // royal violet
]

/** Accent colour for the info block border and project title per style. */
export const STYLE_ACCENTS: Record<PatternStyle, string> = {
  led_color: '#f0b429',
  led_gray: '#d62828',
  projection: '#d62828',
  projection_blend: '#d62828',
}

export const PLATE_FILL = 'rgba(12, 14, 18, 0.87)'
export const PLATE_TEXT_PRIMARY = '#ffffff'
export const PLATE_TEXT_SECONDARY = '#e5e7eb'
export const PLATE_TEXT_MUTED = '#9ca3af'

export const PROJECTION_BG = '#000000'
export const PROJECTION_GRID_COLOR = '#c81e1e'
export const PROJECTION_LINE_COLOR = '#ffffff'
export const LED_COLOR_GRID_COLOR = 'rgba(255, 255, 255, 0.42)'
export const LED_COLOR_LINE_COLOR = 'rgba(255, 255, 255, 0.85)'

export const BLEND_TINT_FILL = 'rgba(37, 99, 235, 0.32)'
export const BLEND_EDGE_COLOR = '#60a5fa'
export const BLEND_BADGE_FILL = 'rgba(30, 58, 138, 0.90)'
export const BLEND_BADGE_STROKE = '#93c5fd'
export const PROJECTOR_BADGE_FILL = 'rgba(12, 14, 18, 0.85)'
export const PROJECTOR_BADGE_STROKE = 'rgba(255, 255, 255, 0.65)'

/**
 * Deterministic panel colour index where no horizontal or vertical neighbour matches.
 */
export function ledPanelColor(col: number, row: number): string {
  const n = LED_COLOR_PALETTE.length
  const idx = (col * 5 + row * 7) % n
  return LED_COLOR_PALETTE[idx]
}

const HEX_COLOR_RE = /^#[0-9a-fA-F]{6}$/

/** Strictly validate a #RRGGBB hex string, falling back safely if malformed. */
export function safeHexColor(value: string | undefined, fallback: string): string {
  if (typeof value === 'string' && HEX_COLOR_RE.test(value)) {
    return value
  }
  return fallback
}
