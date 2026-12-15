/** Display math for the live aspect card. Saving a resolution is still checked in Python. */

const RESOLUTION_DISPLAY = /^\s*(\d+)\s*[xX×]\s*(\d+)\s*$/

export const STAGE_WIDTH = 128
export const STAGE_HEIGHT = 72
export const MIN_SCREEN_PX = 8

export type PixelSize = {
  width: number
  height: number
}

export type AspectLabel = PixelSize & {
  label: string
}

export function parseDisplayResolution(text: string | null | undefined): PixelSize | null {
  if (!text) {
    return null
  }
  const match = RESOLUTION_DISPLAY.exec(text)
  if (!match) {
    return null
  }
  const width = Number(match[1])
  const height = Number(match[2])
  if (!Number.isInteger(width) || !Number.isInteger(height) || width < 1 || height < 1) {
    return null
  }
  return { width, height }
}

export function reduceAspect(width: number, height: number): AspectLabel | null {
  if (!Number.isInteger(width) || !Number.isInteger(height) || width < 1 || height < 1) {
    return null
  }
  let x = width
  let y = height
  while (y !== 0) {
    const next = x % y
    x = y
    y = next
  }
  const divisor = x
  const reducedWidth = width / divisor
  const reducedHeight = height / divisor
  return {
    width: reducedWidth,
    height: reducedHeight,
    label: `${reducedWidth}:${reducedHeight}`,
  }
}

export function fitScreenBox(
  width: number,
  height: number,
  maxWidth = STAGE_WIDTH,
  maxHeight = STAGE_HEIGHT,
  minSize = MIN_SCREEN_PX,
): PixelSize {
  const scale = Math.min(maxWidth / width, maxHeight / height)
  let boxWidth = Math.round(width * scale)
  let boxHeight = Math.round(height * scale)
  if (boxWidth < minSize) {
    boxWidth = minSize
  }
  if (boxHeight < minSize) {
    boxHeight = minSize
  }
  if (boxWidth > maxWidth) {
    boxWidth = maxWidth
  }
  if (boxHeight > maxHeight) {
    boxHeight = maxHeight
  }
  return { width: boxWidth, height: boxHeight }
}
