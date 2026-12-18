import type { Ctx2D, Derived, PatternSettings } from '../types'
import { fillTextOutlined, formatPanelLabel, snapLineCoord } from '../geometry'
import { safeHexColor } from '../palette'

export function drawLedGray(
  ctx: Ctx2D,
  settings: PatternSettings,
  derived: Derived,
): void {
  const { width, height, ledGray } = settings
  const panels = derived.panels
  if (!panels) return

  const { cols, rows, panel_w: pw, panel_h: ph } = panels
  const panel1 = safeHexColor(ledGray.panel_color_1, '#9c9c9c')
  const panel2 = safeHexColor(ledGray.panel_color_2, '#525252')
  const gridColor = safeHexColor(ledGray.grid_color, '#d62828')
  const crosshairColor = safeHexColor(ledGray.crosshair_color, '#ffffff')

  // 1. Opaque background
  ctx.fillStyle = panel2
  ctx.fillRect(0, 0, width, height)

  // 2. Alternating checkerboard panels
  for (let r = 0; r < rows; r++) {
    const y = r * ph
    const h = Math.min(ph, height - y)
    for (let c = 0; c < cols; c++) {
      const x = c * pw
      const w = Math.min(pw, width - x)
      ctx.fillStyle = (c + r) % 2 === 0 ? panel1 : panel2
      ctx.fillRect(x, y, w, h)
    }
  }

  // 3. Grid lines
  if (settings.layers.grid) {
    const gridPx = Math.max(1, Math.min(64, Math.round(ledGray.grid_line_px || 3)))
    ctx.strokeStyle = gridColor
    ctx.lineWidth = gridPx
    ctx.beginPath()
    for (let c = 0; c <= cols; c++) {
      const pos = c === cols ? width - gridPx / 2 : c === 0 ? gridPx / 2 : c * pw
      const x = snapLineCoord(pos, gridPx)
      ctx.moveTo(x, 0)
      ctx.lineTo(x, height)
    }
    for (let r = 0; r <= rows; r++) {
      const pos = r === rows ? height - gridPx / 2 : r === 0 ? gridPx / 2 : r * ph
      const y = snapLineCoord(pos, gridPx)
      ctx.moveTo(0, y)
      ctx.lineTo(width, y)
    }
    ctx.stroke()
  }

  const strokeWidth = Math.max(1.5, Math.min(3, height / 540))

  // 5. Diagonals
  if (settings.layers.diagonals) {
    ctx.strokeStyle = '#ffffff'
    ctx.lineWidth = strokeWidth
    ctx.beginPath()
    ctx.moveTo(0, 0)
    ctx.lineTo(width, height)
    ctx.moveTo(width, 0)
    ctx.lineTo(0, height)
    ctx.stroke()
  }

  // 6. Circles
  if (settings.layers.circles) {
    ctx.strokeStyle = '#ffffff'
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

  // 7. Crosshair (full-span by default, or fixed length when crosshair_length_px is set)
  if (settings.layers.crosshair) {
    const chWidth = Math.max(1, Math.min(64, Math.round(ledGray.crosshair_px || 4)))
    const cx = snapLineCoord(width / 2, chWidth)
    const cy = snapLineCoord(height / 2, chWidth)
    const len = ledGray.crosshair_length_px
    ctx.strokeStyle = crosshairColor
    ctx.lineWidth = chWidth
    ctx.beginPath()
    if (len != null && len > 0) {
      const half = len / 2
      ctx.moveTo(Math.max(0, cx - half), cy)
      ctx.lineTo(Math.min(width, cx + half), cy)
      ctx.moveTo(cx, Math.max(0, cy - half))
      ctx.lineTo(cx, Math.min(height, cy + half))
    } else {
      ctx.moveTo(0, cy)
      ctx.lineTo(width, cy)
      ctx.moveTo(cx, 0)
      ctx.lineTo(cx, height)
    }
    ctx.stroke()
  }
}

/** Panel labels, drawn by drawPattern after all geometry so lines never cut through them. */
export function drawLedGrayPanelLabels(
  ctx: Ctx2D,
  settings: PatternSettings,
  derived: Derived,
  fontFamily: string,
): void {
  const { width, height } = settings
  const panels = derived.panels
  if (!panels) return
  const { cols, rows, panel_w: pw, panel_h: ph } = panels
  const textColor = safeHexColor(settings.ledGray.text_color, '#ffffff')

  // 4. Panel labels
  if (settings.layers.panel_labels) {
    const minSide = Math.min(pw, ph)
    const fontSize = Math.max(10, Math.floor(minSide * 0.16))
    const inset = Math.max(4, Math.round(minSide * 0.07))
    ctx.fillStyle = textColor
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
