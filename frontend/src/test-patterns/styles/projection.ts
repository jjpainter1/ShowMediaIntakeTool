import type { Ctx2D, Derived, PatternSettings } from '../types'
import { formatRowLetter, snapLineCoord } from '../geometry'
import { PROJECTION_BG, PROJECTION_GRID_COLOR, PROJECTION_LINE_COLOR } from '../palette'

export function drawProjection(
  ctx: Ctx2D,
  settings: PatternSettings,
  derived: Derived,
  fontFamily: string,
): void {
  const { width, height } = settings
  const squares = derived.squares

  // 1. Opaque black background
  ctx.fillStyle = PROJECTION_BG
  ctx.fillRect(0, 0, width, height)

  // 2. Red square grid
  if (squares && settings.layers.grid) {
    const { cols, rows, square_px: sq } = squares
    const lineWidth = Math.max(1, Math.round(height / 720))
    ctx.strokeStyle = PROJECTION_GRID_COLOR
    ctx.lineWidth = lineWidth
    ctx.beginPath()
    for (let c = 0; c <= cols; c++) {
      const x = snapLineCoord(Math.min(c * sq, width - 1), lineWidth)
      ctx.moveTo(x, 0)
      ctx.lineTo(x, height)
    }
    for (let r = 0; r <= rows; r++) {
      const y = snapLineCoord(Math.min(r * sq, height - 1), lineWidth)
      ctx.moveTo(0, y)
      ctx.lineTo(width, y)
    }
    ctx.stroke()
  }

  const strokeWidth = Math.max(1.5, Math.min(3, height / 540))

  // 3. White diagonals
  if (settings.layers.diagonals) {
    ctx.strokeStyle = PROJECTION_LINE_COLOR
    ctx.lineWidth = strokeWidth
    ctx.beginPath()
    ctx.moveTo(0, 0)
    ctx.lineTo(width, height)
    ctx.moveTo(width, 0)
    ctx.lineTo(0, height)
    ctx.stroke()
  }

  // 4. White corner & centre circles
  if (settings.layers.circles) {
    ctx.strokeStyle = PROJECTION_LINE_COLOR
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

  // 5. Centre crosshair
  if (settings.layers.crosshair) {
    const lineWidth = 1
    const cx = snapLineCoord(width / 2, lineWidth)
    const cy = snapLineCoord(height / 2, lineWidth)
    ctx.strokeStyle = 'rgba(255, 255, 255, 0.65)'
    ctx.lineWidth = lineWidth
    ctx.beginPath()
    ctx.moveTo(0, cy)
    ctx.lineTo(width, cy)
    ctx.moveTo(cx, 0)
    ctx.lineTo(cx, height)
    ctx.stroke()
  }

  // 6. Edge labels (1..cols top & bottom, A..Z, AA.. left & right)
  if (squares && settings.layers.edge_labels) {
    const { cols, rows, square_px: sq } = squares
    const fontSize = Math.max(11, Math.min(28, Math.round(sq * 0.22)))
    const edgeOffset = Math.min(sq * 0.22, 26)
    ctx.fillStyle = PROJECTION_LINE_COLOR
    ctx.font = `600 ${fontSize}px ${fontFamily}`
    ctx.textAlign = 'center'
    ctx.textBaseline = 'middle'

    for (let c = 0; c < cols; c++) {
      const cellW = Math.min(sq, width - c * sq)
      if (cellW < 18) continue
      const cx = c * sq + cellW / 2
      const label = String(c + 1)
      ctx.fillText(label, cx, edgeOffset)
      ctx.fillText(label, cx, height - edgeOffset)
    }

    for (let r = 0; r < rows; r++) {
      const cellH = Math.min(sq, height - r * sq)
      if (cellH < 18) continue
      const cy = r * sq + cellH / 2
      const label = formatRowLetter(r)
      ctx.fillText(label, edgeOffset, cy)
      ctx.fillText(label, width - edgeOffset, cy)
    }
  }
}
