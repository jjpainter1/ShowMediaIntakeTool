import { useEffect, useMemo, useRef, useState } from 'react'
import type { TestPatternScreenResult } from '../../lib/api'
import { resolvedScreenToPatternSettings } from '../../lib/testPatternExport'
import {
  computeInfoBlockLayout,
  loadPatternFonts,
  renderPreview,
  type PatternSettings,
  type TextMeasurer,
} from '../../test-patterns'

export type PatternPreviewProps = {
  screenKey: string
  checked: TestPatternScreenResult | undefined
  checking: boolean
  hasResolution: boolean
}

let sharedMeasureCtx: CanvasRenderingContext2D | null | undefined

function measureTextWidth(text: string, font: string): number {
  if (typeof document === 'undefined') return text.length * 8
  if (sharedMeasureCtx === undefined) {
    const c = document.createElement('canvas')
    sharedMeasureCtx = c.getContext('2d')
  }
  if (!sharedMeasureCtx) return text.length * 8
  sharedMeasureCtx.font = font
  return sharedMeasureCtx.measureText(text).width
}

export function PatternPreview({
  screenKey,
  checked,
  checking,
  hasResolution,
}: PatternPreviewProps) {
  const stageRef = useRef<HTMLDivElement | null>(null)
  const canvasRef = useRef<HTMLCanvasElement | null>(null)
  const [fontsReady, setFontsReady] = useState(false)
  const [stageWidth, setStageWidth] = useState(720)
  const [lastValidByKey, setLastValidByKey] = useState<Record<string, PatternSettings>>({})

  useEffect(() => {
    let cancelled = false
    void loadPatternFonts().then(() => {
      if (!cancelled) setFontsReady(true)
    })
    return () => {
      cancelled = true
    }
  }, [])

  useEffect(() => {
    const el = stageRef.current
    if (!el || typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver((entries) => {
      for (const entry of entries) {
        const w = Math.floor(entry.contentRect.width)
        if (w > 0) setStageWidth(w)
      }
    })
    ro.observe(el)
    return () => ro.disconnect()
  }, [])

  const isTooLarge = checked?.render === 'too_large'

  const validSettings = useMemo<PatternSettings | null>(() => {
    if (!checked || !checked.canvas || checked.errors.length > 0 || checked.render === 'too_large') {
      return null
    }
    try {
      return resolvedScreenToPatternSettings(checked)
    } catch {
      return null
    }
  }, [checked])

  useEffect(() => {
    if (!validSettings) return
    const frame = window.requestAnimationFrame(() => {
      setLastValidByKey((prev) =>
        prev[screenKey] === validSettings ? prev : { ...prev, [screenKey]: validSettings },
      )
    })
    return () => window.cancelAnimationFrame(frame)
  }, [screenKey, validSettings])

  const errorMessages = checked?.errors.map((e) => e.message) ?? []
  const isInvalid = !isTooLarge && errorMessages.length > 0

  const fallbackSettings = lastValidByKey[screenKey] ?? null
  const activeSettings = isTooLarge ? null : (validSettings ?? fallbackSettings)
  const showingLastValid =
    !isTooLarge && !validSettings && Boolean(fallbackSettings) && Boolean(checked && checked.errors.length > 0)

  const infoShrunk = useMemo(() => {
    if (!activeSettings || !activeSettings.info.enabled) return false
    const measurer: TextMeasurer = (text, font) => measureTextWidth(text, font)
    const layout = computeInfoBlockLayout(activeSettings, measurer)
    return Boolean(layout?.shrunkToFit)
  }, [activeSettings])

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas || !activeSettings) return
    const maxW = Math.max(240, Math.min(stageWidth - 24, 960))
    const maxH = 420
    const dpr = Math.min(typeof window !== 'undefined' ? window.devicePixelRatio || 1 : 1, 2)
    renderPreview(canvas, activeSettings, Math.round(maxW * dpr), Math.round(maxH * dpr))
    canvas.style.width = `${Math.round(canvas.width / dpr)}px`
    canvas.style.height = `${Math.round(canvas.height / dpr)}px`
  }, [activeSettings, stageWidth, fontsReady])

  const tooLargeMessage =
    checked?.errors[0]?.message ??
    'This screen exceeds the 16,384 px side or 268 MP export limit and cannot be rendered.'

  return (
    <div className="tp-preview-shell">
      <div
        className={`tp-preview-stage${isInvalid ? ' tp-preview-stage-invalid' : ''}`}
        ref={stageRef}
      >
        {isTooLarge ? (
          <div className="tp-preview-overlimit" role="alert">
            <strong>Canvas exceeds export limit</strong>
            <p>{tooLargeMessage}</p>
          </div>
        ) : activeSettings ? (
          <canvas
            ref={canvasRef}
            className="tp-preview-canvas"
            aria-label={`Test pattern preview (${activeSettings.width} by ${activeSettings.height})`}
          />
        ) : !hasResolution ? (
          <div className="tp-preview-empty">
            Set a screen resolution to preview this test pattern.
          </div>
        ) : (
          <div className="tp-preview-empty">
            {checking ? 'Updating preview…' : 'Fix the highlighted setting to preview this test pattern.'}
          </div>
        )}
        {isInvalid && (
          <div className="tp-preview-invalid-overlay" role="alert">
            <div className="tp-preview-invalid-badge">
              <strong>Preview not valid</strong>
              {errorMessages.map((m) => (
                <p key={m}>{m}</p>
              ))}
              {activeSettings && <p className="tp-preview-invalid-sub">Showing the last valid preview underneath.</p>}
            </div>
          </div>
        )}
      </div>

      <div className="tp-preview-meta">
        {activeSettings && (
          <span className="tp-preview-dims">
            {activeSettings.width} × {activeSettings.height} px
          </span>
        )}
        {showingLastValid && (
          <span className="tp-preview-badge tp-preview-badge-warn">Not valid: showing last valid preview</span>
        )}
        {infoShrunk && (
          <span className="tp-preview-notice">Info block shrunk to fit</span>
        )}
        {checked?.render === 'warn_large' && checked.warnings[0] && (
          <span className="tp-preview-notice tp-preview-notice-warn">{checked.warnings[0]}</span>
        )}
      </div>
    </div>
  )
}
