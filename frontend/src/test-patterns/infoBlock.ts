import type {
  Ctx2D,
  InfoBlockLayout,
  InfoBlockLineLayout,
  InfoKey,
  PatternSettings,
  TextMeasurer,
} from './types'
import {
  PLATE_FILL,
  PLATE_TEXT_MUTED,
  PLATE_TEXT_PRIMARY,
  PLATE_TEXT_SECONDARY,
  STYLE_ACCENTS,
} from './palette'

export const INFO_BLOCK_CONSTANTS = {
  baseHeight: 1080,
  paddingY: 48,
  paddingX: 76,
  cornerRadius: 26,
  borderWidth: 4,
  maxPlateFraction: 0.8,
  minBaseScale: 0.4,
  maxBaseScale: 4,
  minSliderPercent: 50,
  maxSliderPercent: 200,
} as const

interface LineSpec {
  key: InfoKey
  weight: number
  fontSize: number
  gapAbove: number
  color: string
  text: string
}

function collectVisibleLines(settings: PatternSettings): LineSpec[] {
  const { info, style } = settings
  const raw = info.lines ?? {}
  const accent = STYLE_ACCENTS[style]

  const candidates: Array<{
    key: InfoKey
    enabled: boolean
    weight: number
    fontSize: number
    gapAbove: number
    color: string
    transform?: (s: string) => string
  }> = [
    {
      key: 'project_name',
      enabled: Boolean(info.project_name),
      weight: 600,
      fontSize: 46,
      gapAbove: 0,
      color: accent,
      transform: (s) => s.toUpperCase(),
    },
    {
      key: 'screen_id',
      enabled: Boolean(info.screen_id),
      weight: 800,
      fontSize: 104,
      gapAbove: 14,
      color: PLATE_TEXT_PRIMARY,
    },
    {
      key: 'display_name',
      enabled: Boolean(info.display_name),
      weight: 500,
      fontSize: 50,
      gapAbove: 26,
      color: PLATE_TEXT_SECONDARY,
    },
    {
      key: 'resolution',
      enabled: Boolean(info.resolution),
      weight: 500,
      fontSize: 46,
      gapAbove: 34,
      color: PLATE_TEXT_PRIMARY,
    },
    {
      key: 'count',
      enabled: Boolean(info.count),
      weight: 500,
      fontSize: 46,
      gapAbove: 20,
      color: PLATE_TEXT_SECONDARY,
    },
    {
      key: 'ratio',
      enabled: Boolean(info.ratio),
      weight: 500,
      fontSize: 46,
      gapAbove: 20,
      color: PLATE_TEXT_SECONDARY,
    },
    {
      key: 'blend_summary',
      enabled: style === 'projection_blend' && Boolean(info.count),
      weight: 500,
      fontSize: 46,
      gapAbove: 20,
      color: PLATE_TEXT_SECONDARY,
    },
    {
      key: 'generated',
      enabled: Boolean(info.generated),
      weight: 400,
      fontSize: 30,
      gapAbove: 32,
      color: PLATE_TEXT_MUTED,
    },
  ]

  const visible: LineSpec[] = []
  for (const c of candidates) {
    if (!c.enabled) continue
    const rawText = raw[c.key]
    if (typeof rawText !== 'string') continue
    const trimmed = rawText.trim()
    if (!trimmed) continue
    visible.push({
      key: c.key,
      weight: c.weight,
      fontSize: c.fontSize,
      gapAbove: visible.length === 0 ? 0 : c.gapAbove,
      color: c.color,
      text: c.transform ? c.transform(trimmed) : trimmed,
    })
  }
  return visible
}

function measureLayout(
  visible: LineSpec[],
  scale: number,
  measureText: TextMeasurer,
  fontFamily: string,
): { plateW: number; plateH: number; paddingX: number; paddingY: number; lines: InfoBlockLineLayout[] } {
  const paddingX = INFO_BLOCK_CONSTANTS.paddingX * scale
  const paddingY = INFO_BLOCK_CONSTANTS.paddingY * scale
  let maxLineWidth = 0
  let cursorY = paddingY
  const laidOut: InfoBlockLineLayout[] = []

  for (const line of visible) {
    const fontSize = line.fontSize * scale
    const gap = line.gapAbove * scale
    cursorY += gap
    const font = `${line.weight} ${fontSize}px ${fontFamily}`
    const w = measureText(line.text, font)
    if (w > maxLineWidth) maxLineWidth = w
    // Baseline positioned at ~82% of font size below top of line box
    const baselineY = cursorY + fontSize * 0.82
    laidOut.push({
      key: line.key,
      text: line.text,
      weight: line.weight,
      fontSize,
      color: line.color,
      y: baselineY,
    })
    cursorY += fontSize
  }

  const plateW = maxLineWidth + paddingX * 2
  const plateH = cursorY + paddingY
  return { plateW, plateH, paddingX, paddingY, lines: laidOut }
}

export function computeInfoBlockLayout(
  settings: PatternSettings,
  measureText: TextMeasurer,
  fontFamily = '"SMIT Inter", Inter, sans-serif',
): InfoBlockLayout | null {
  if (settings.info.enabled === false) {
    return null
  }
  const visible = collectVisibleLines(settings)
  if (visible.length === 0) {
    return null
  }

  const baseScale = Math.max(
    INFO_BLOCK_CONSTANTS.minBaseScale,
    Math.min(INFO_BLOCK_CONSTANTS.maxBaseScale, settings.height / INFO_BLOCK_CONSTANTS.baseHeight),
  )
  const clampedPercent = Math.max(
    INFO_BLOCK_CONSTANTS.minSliderPercent,
    Math.min(INFO_BLOCK_CONSTANTS.maxSliderPercent, settings.info.size_percent ?? 100),
  )
  let scale = baseScale * (clampedPercent / 100)
  let shrunkToFit = false

  let measured = measureLayout(visible, scale, measureText, fontFamily)
  const maxW = settings.width * INFO_BLOCK_CONSTANTS.maxPlateFraction
  const maxH = settings.height * INFO_BLOCK_CONSTANTS.maxPlateFraction

  if (measured.plateW > maxW || measured.plateH > maxH) {
    const shrinkFactor = Math.min(maxW / measured.plateW, maxH / measured.plateH)
    scale *= shrinkFactor
    shrunkToFit = true
    measured = measureLayout(visible, scale, measureText, fontFamily)
  }

  return {
    x: (settings.width - measured.plateW) / 2,
    y: (settings.height - measured.plateH) / 2,
    width: measured.plateW,
    height: measured.plateH,
    paddingX: measured.paddingX,
    paddingY: measured.paddingY,
    radius: INFO_BLOCK_CONSTANTS.cornerRadius * scale,
    borderWidth: Math.max(1, INFO_BLOCK_CONSTANTS.borderWidth * scale),
    accentColor: STYLE_ACCENTS[settings.style],
    scale,
    shrunkToFit,
    lines: measured.lines,
  }
}

function traceRoundedRect(ctx: Ctx2D, x: number, y: number, w: number, h: number, r: number): void {
  const radius = Math.max(0, Math.min(r, w / 2, h / 2))
  ctx.beginPath()
  ctx.moveTo(x + radius, y)
  ctx.lineTo(x + w - radius, y)
  ctx.quadraticCurveTo(x + w, y, x + w, y + radius)
  ctx.lineTo(x + w, y + h - radius)
  ctx.quadraticCurveTo(x + w, y + h, x + w - radius, y + h)
  ctx.lineTo(x + radius, y + h)
  ctx.quadraticCurveTo(x, y + h, x, y + h - radius)
  ctx.lineTo(x, y + radius)
  ctx.quadraticCurveTo(x, y, x + radius, y)
  ctx.closePath()
}

export function drawInfoBlock(
  ctx: Ctx2D,
  layout: InfoBlockLayout,
  fontFamily = '"SMIT Inter", Inter, sans-serif',
): void {
  ctx.save()
  traceRoundedRect(ctx, layout.x, layout.y, layout.width, layout.height, layout.radius)
  ctx.fillStyle = PLATE_FILL
  ctx.fill()
  ctx.lineWidth = layout.borderWidth
  ctx.strokeStyle = layout.accentColor
  ctx.stroke()

  ctx.textAlign = 'center'
  ctx.textBaseline = 'alphabetic'
  const centerX = layout.x + layout.width / 2
  for (const line of layout.lines) {
    ctx.font = `${line.weight} ${line.fontSize}px ${fontFamily}`
    ctx.fillStyle = line.color
    ctx.fillText(line.text, centerX, layout.y + line.y)
  }
  ctx.restore()
}
