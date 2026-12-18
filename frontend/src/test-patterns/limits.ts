/** Canvas size limits for single-canvas PNG export. */

export const MAX_SIDE = 16384
export const MAX_PIXELS = 268_435_456
export const WARN_PIXELS = 100_000_000

export type LimitStatus = 'ok' | 'warn_large' | 'too_large'

export class LimitError extends Error {
  readonly width: number
  readonly height: number

  constructor(message: string, width: number, height: number) {
    super(message)
    this.name = 'LimitError'
    this.width = width
    this.height = height
  }
}

export function checkCanvasLimits(
  width: number,
  height: number,
  label = 'This screen',
): { status: LimitStatus; message: string | null } {
  if (!Number.isInteger(width) || !Number.isInteger(height) || width < 1 || height < 1) {
    return {
      status: 'too_large',
      message: `${label} has an invalid canvas size (${width} x ${height} px).`,
    }
  }
  const pixels = width * height
  if (width > MAX_SIDE || height > MAX_SIDE || pixels > MAX_PIXELS) {
    return {
      status: 'too_large',
      message: `${label} is ${width} x ${height} px. One test pattern can be at most ${MAX_SIDE} px on a side and 268 million pixels in total. Large-canvas export isn't available yet.`,
    }
  }
  if (pixels > WARN_PIXELS) {
    const megapixels = Math.round(pixels / 1_000_000)
    return {
      status: 'warn_large',
      message: `${label} is ${megapixels} megapixels. Exporting will take a while and the file will be large.`,
    }
  }
  return { status: 'ok', message: null }
}

export function assertCanvasWithinLimits(width: number, height: number, label = 'This screen'): void {
  const result = checkCanvasLimits(width, height, label)
  if (result.status === 'too_large') {
    throw new LimitError(result.message ?? 'Canvas exceeds maximum export size.', width, height)
  }
}
