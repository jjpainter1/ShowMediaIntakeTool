import type { Ctx2D, Derived, PatternSettings } from '../types'
import { centeredGrid, fillTextOutlined, formatRowLetter, snapLineCoord } from '../geometry'
import { PROJECTION_BG, PROJECTION_GRID_COLOR, PROJECTION_LINE_COLOR } from '../palette'

export function drawProjection(
  ctx: Ctx2D,
  settings: PatternSettings,
  derived: Derived,
): void {
  const { width, height } = settings
  const squares = derived.squares

  // 1. Opaque black background
  ctx.fillStyle = PROJECTION_BG
  ctx.fillRect(0, 0, width, height)

  // 2. Red square grid, centered so both edges get matching partial cells
  if (squares && settings.layers.grid) {
    const sq = squares.square_px
    const lineWidth = Math.max(1, Math.round(height / 720))
    ctx.strokeStyle = PROJECTION_GRID_COLOR
    ctx.lineWidth = lineWidth
    ctx.beginPath()
    // Outer border
    const bx0 = snapLineCoord(0, lineWidth)
    const bx1 = snapLineCoord(width - 1, lineWidth)
    const by0 = snapLineCoord(0, lineWidth)
    const by1 = snapLineCoord(height - 1, lineWidth)
    ctx.moveTo(bx0, 0)
    ctx.lineTo(bx0, height)
    ctx.moveTo(bx1, 0)
    ctx.lineTo(bx1, height)
    ctx.moveTo(0, by0)
    ctx.lineTo(width, by0)
    ctx.moveTo(0, by1)
    ctx.lineTo(width, by1)
    for (const x of centeredGrid(width, sq).lines) {
      const sx = snapLineCoord(x, lineWidth)
      ctx.moveTo(sx, 0)
      ctx.lineTo(sx, height)
    }
    for (const y of centeredGrid(height, sq).lines) {
      const sy = snapLineCoord(y, lineWidth)
      ctx.moveTo(0, sy)
      ctx.lineTo(width, sy)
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

}

/** Edge labels, drawn by drawPattern after all geometry so lines never cut through them. */
export function drawProjectionEdgeLabels(
  ctx: Ctx2D,
  settings: PatternSettings,
  derived: Derived,
  fontFamily: string,
): void {
  const { width, height } = settings
  const squares = derived.squares

  // 6. Edge labels (1..cols top & bottom, A..Z, AA.. left & right)
  if (squares && settings.layers.edge_labels) {
    const { square_px: sq } = squares
    const fontSize = Math.max(11, Math.min(28, Math.round(sq * 0.22)))
    const edgeOffset = Math.min(sq * 0.22, 26)
    ctx.fillStyle = PROJECTION_LINE_COLOR
    ctx.font = `600 ${fontSize}px ${fontFamily}`
    ctx.textAlign = 'center'
    ctx.textBaseline = 'middle'

    const minLabelCell = sq * 0.4
    centeredGrid(width, sq).cells.forEach((cell, c) => {
      const cellW = cell.end - cell.start
      if (cellW < 18 || cellW < minLabelCell) return
      const cx = (cell.start + cell.end) / 2
      const label = String(c + 1)
      fillTextOutlined(ctx, label, cx, edgeOffset, fontSize)
      fillTextOutlined(ctx, label, cx, height - edgeOffset, fontSize)
    })

    centeredGrid(height, sq).cells.forEach((cell, r) => {
      const cellH = cell.end - cell.start
      if (cellH < 18 || cellH < minLabelCell) return
      const cy = (cell.start + cell.end) / 2
      const label = formatRowLetter(r)
      fillTextOutlined(ctx, label, edgeOffset, cy, fontSize)
      fillTextOutlined(ctx, label, width - edgeOffset, cy, fontSize)
    })
  }
}
