import type { Ctx2D, Derived, PatternSettings } from '../types'
import { fillTextOutlined, formatPanelLabel, snapLineCoord } from '../geometry'
import { LED_COLOR_GRID_COLOR, LED_COLOR_LINE_COLOR, ledPanelColor } from '../palette'

export function drawLedColor(
  ctx: Ctx2D,
  settings: PatternSettings,
  derived: Derived,
): void {
  const { width, height } = settings
  const panels = derived.panels
  if (!panels) return

  const { cols, rows, panel_w: pw, panel_h: ph } = panels

  // 1. Opaque black background
  ctx.fillStyle = '#000000'
  ctx.fillRect(0, 0, width, height)

  // 2. Coloured panel tiles (neighbours never match)
  for (let r = 0; r < rows; r++) {
    const y = r * ph
    const h = Math.min(ph, height - y)
    for (let c = 0; c < cols; c++) {
      const x = c * pw
      const w = Math.min(pw, width - x)
      ctx.fillStyle = ledPanelColor(c, r)
      ctx.fillRect(x, y, w, h)
    }
  }

  // 3. Panel grid lines (crisp whole-pixel alignment)
  if (settings.layers.grid) {
    const lineWidth = 1
    ctx.strokeStyle = LED_COLOR_GRID_COLOR
    ctx.lineWidth = lineWidth
    ctx.beginPath()
    for (let c = 0; c <= cols; c++) {
      const x = snapLineCoord(Math.min(c * pw, width - 1), lineWidth)
      ctx.moveTo(x, 0)
      ctx.lineTo(x, height)
    }
    for (let r = 0; r <= rows; r++) {
      const y = snapLineCoord(Math.min(r * ph, height - 1), lineWidth)
      ctx.moveTo(0, y)
      ctx.lineTo(width, y)
    }
    ctx.stroke()
  }

  const strokeWidth = Math.max(1.5, Math.min(3, height / 540))

  // 5. Diagonals
  if (settings.layers.diagonals) {
    ctx.strokeStyle = LED_COLOR_LINE_COLOR
    ctx.lineWidth = strokeWidth
    ctx.beginPath()
    ctx.moveTo(0, 0)
    ctx.lineTo(width, height)
    ctx.moveTo(width, 0)
    ctx.lineTo(0, height)
    ctx.stroke()
  }

  // 6. Circles (4 corner circles + outer & inner centre circles)
  if (settings.layers.circles) {
    ctx.strokeStyle = LED_COLOR_LINE_COLOR
    ctx.lineWidth = strokeWidth
    const cr = derived.cornerCircleRadius
    const corners: [number, number][] = [
      [0, 0],
      [width, 0],
      [0, height],
      [width, height],
    ]
    for (const [cx, cy] of corners) {
      ctx.beginPath()
      ctx.arc(cx, cy, cr, 0, Math.PI * 2)
      ctx.stroke()
    }
    ctx.beginPath()
    ctx.arc(width / 2, height / 2, derived.centerOuterRadius, 0, Math.PI * 2)
    ctx.stroke()
    ctx.beginPath()
    ctx.arc(width / 2, height / 2, derived.centerInnerRadius, 0, Math.PI * 2)
    ctx.stroke()
  }

  // 7. Centre crosshair
  if (settings.layers.crosshair) {
    const chWidth = 2
    const cx = snapLineCoord(width / 2, chWidth)
    const cy = snapLineCoord(height / 2, chWidth)
    ctx.strokeStyle = '#ffffff'
    ctx.lineWidth = chWidth
    ctx.beginPath()
    ctx.moveTo(0, cy)
    ctx.lineTo(width, cy)
    ctx.moveTo(cx, 0)
    ctx.lineTo(cx, height)
    ctx.stroke()
  }
}

/** Panel labels, drawn by drawPattern after all geometry so lines never cut through them. */
export function drawLedColorPanelLabels(
  ctx: Ctx2D,
  settings: PatternSettings,
  derived: Derived,
  fontFamily: string,
): void {
  const { width, height } = settings
  const panels = derived.panels
  if (!panels) return
  const { cols, rows, panel_w: pw, panel_h: ph } = panels

  // 4. Panel labels (C01·R1 ...)
  if (settings.layers.panel_labels) {
    const minSide = Math.min(pw, ph)
    const fontSize = Math.max(10, Math.floor(minSide * 0.16))
    const inset = Math.max(4, Math.round(minSide * 0.07))
    ctx.fillStyle = 'rgba(255, 255, 255, 0.92)'
    ctx.font = `600 ${fontSize}px ${fontFamily}`
    ctx.textAlign = 'left'
    ctx.textBaseline = 'top'

    for (let r = 0; r < rows; r++) {
      const y = r * ph
      const actualH = Math.min(ph, height - y)
      if (actualH < 18) continue
      for (let c = 0; c < cols; c++) {
        const x = c * pw
        const actualW = Math.min(pw, width - x)
        if (actualW < 24) continue
        fillTextOutlined(ctx, formatPanelLabel(c, r, cols, rows), x + inset, y + inset, fontSize)
      }
    }
  }
}
