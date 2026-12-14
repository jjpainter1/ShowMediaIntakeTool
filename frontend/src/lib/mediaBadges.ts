import type { IntakeSpecs, SpecStatus } from './api'

export type BadgeTone = 'codec' | 'codec-warn' | 'codec-fail' | 'depth' | 'alpha' | 'resolution' | 'fps' | 'vfr'

export type MediaBadge = {
  key: string
  text: string
  tone: BadgeTone
}

export type PlanBadges = {
  codec: MediaBadge[]
  resolution: MediaBadge[]
  fps: MediaBadge[]
}

function codecTone(status: SpecStatus | undefined): BadgeTone {
  if (status === 'fail') {
    return 'codec-fail'
  }
  if (status === 'warn') {
    return 'codec-warn'
  }
  return 'codec'
}

function formatFps(value: number): string {
  const rounded = Math.round(value * 1000) / 1000
  const text = rounded.toFixed(3)
  return text.replace(/\.?0+$/, '')
}

/**
 * Badges for one intake row. Every decision (codec name, alpha, VFR, depth)
 * is already on the spec. This only chooses how to show those fields.
 */
export function planMediaBadges(
  specs: IntakeSpecs | null | undefined,
  mediaKind: string | undefined,
  specStatus?: { codec?: SpecStatus; fps?: SpecStatus },
): PlanBadges {
  const kind = mediaKind ?? specs?.media_kind
  const still = kind === 'image' || kind === 'image_sequence'

  const codec: MediaBadge[] = []
  const codecText = specs?.codec_label || specs?.codec
  if (codecText) {
    codec.push({ key: 'codec', text: codecText, tone: codecTone(specStatus?.codec) })
  }
  if (specs?.bit_depth_label) {
    codec.push({ key: 'depth', text: specs.bit_depth_label, tone: 'depth' })
  } else if (specs?.bit_depth != null && specs.bit_depth > 0) {
    codec.push({ key: 'depth', text: `${specs.bit_depth}-bit`, tone: 'depth' })
  }
  if (specs?.has_alpha === true) {
    codec.push({ key: 'alpha', text: 'Alpha', tone: 'alpha' })
  }

  const resolution: MediaBadge[] = []
  if (specs?.width && specs.height) {
    resolution.push({
      key: 'resolution',
      text: `${specs.width}×${specs.height}`,
      tone: 'resolution',
    })
  }

  const fps: MediaBadge[] = []
  if (still) {
    fps.push({ key: 'fps', text: 'N/A', tone: 'fps' })
  } else if (specs?.framerate != null) {
    fps.push({ key: 'fps', text: formatFps(specs.framerate), tone: 'fps' })
    if (specs.variable_frame_rate) {
      fps.push({ key: 'vfr', text: 'VFR', tone: 'vfr' })
    }
  }

  return { codec, resolution, fps }
}
