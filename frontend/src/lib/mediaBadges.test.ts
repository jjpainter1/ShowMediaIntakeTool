import { describe, expect, it } from 'vitest'
import { planMediaBadges } from './mediaBadges'
import type { IntakeSpecs } from './api'

function specs(partial: Partial<IntakeSpecs>): IntakeSpecs {
  return {
    width: 1920,
    height: 1080,
    framerate: 30,
    codec: 'prores_422_hq',
    probe_succeeded: true,
    probe_error: null,
    ...partial,
  }
}

describe('plan media badges', () => {
  it('shows the backend codec label, bit depth, and alpha', () => {
    const badges = planMediaBadges(
      specs({
        codec: 'prores_4444',
        codec_label: 'ProRes 4444',
        bit_depth: 10,
        has_alpha: true,
        pix_fmt: 'yuva444p10le',
      }),
      'video',
    )
    expect(badges.codec.map((badge) => badge.text)).toEqual(['ProRes 4444', '10-bit', 'Alpha'])

    const decoded = planMediaBadges(
      specs({
        codec: 'prores_4444',
        codec_label: 'ProRes 4444',
        bit_depth: null,
        bit_depth_label: '12-bit decode',
        has_alpha: true,
        pix_fmt: 'yuva444p12le',
      }),
      'video',
    )
    expect(decoded.codec.map((badge) => badge.text)).toEqual([
      'ProRes 4444',
      '12-bit decode',
      'Alpha',
    ])
    expect(badges.resolution[0]?.text).toBe('1920×1080')
    expect(badges.fps.map((badge) => badge.text)).toEqual(['30'])
  })

  it('adds a VFR badge only when the backend flagged variable frame rate', () => {
    const steady = planMediaBadges(specs({ variable_frame_rate: false }), 'video')
    expect(steady.fps.map((badge) => badge.text)).toEqual(['30'])

    const variable = planMediaBadges(
      specs({ framerate: 60, avg_framerate: 23.976, variable_frame_rate: true }),
      'video',
    )
    expect(variable.fps.map((badge) => badge.text)).toEqual(['60', 'VFR'])
    expect(variable.fps[1]?.tone).toBe('vfr')
  })

  it('does not invent an alpha badge when alpha is absent or unknown', () => {
    const absent = planMediaBadges(specs({ has_alpha: false, bit_depth: 10 }), 'video')
    expect(absent.codec.map((badge) => badge.text)).toEqual(['prores_422_hq', '10-bit'])

    const unknown = planMediaBadges(specs({ has_alpha: null, bit_depth: null }), 'video')
    expect(unknown.codec.map((badge) => badge.text)).toEqual(['prores_422_hq'])
  })

  it('keeps stills as N/A for frame rate and shows the format name', () => {
    const badges = planMediaBadges(
      specs({
        codec: 'png',
        codec_label: 'PNG',
        framerate: 25,
        has_alpha: true,
        bit_depth: 8,
        variable_frame_rate: true,
      }),
      'image',
    )
    expect(badges.codec.map((badge) => badge.text)).toEqual(['PNG', '8-bit', 'Alpha'])
    expect(badges.fps.map((badge) => badge.text)).toEqual(['N/A'])
  })

  it('tints the codec badge from the status the backend already set', () => {
    const failed = planMediaBadges(specs({ codec_label: 'H.264' }), 'video', { codec: 'fail' })
    expect(failed.codec[0]?.tone).toBe('codec-fail')
    const warned = planMediaBadges(specs({ codec_label: 'ProRes 422' }), 'video', { codec: 'warn' })
    expect(warned.codec[0]?.tone).toBe('codec-warn')
  })
})
