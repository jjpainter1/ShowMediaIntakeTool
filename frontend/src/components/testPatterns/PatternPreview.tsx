import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import type { PointerEvent as ReactPointerEvent, ReactNode, RefObject } from 'react'
import { createPortal } from 'react-dom'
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

export const MIN_ZOOM = 0.25
export const MAX_ZOOM = 4
const ZOOM_STEP = 1.25
// Above this size the canvas is rendered at the fitted size instead of native size.
const NATIVE_RENDER_MAX_PIXELS = 40_000_000

type ZoomState = { mode: 'fit' } | { mode: 'zoom'; scale: number }

const FIT: ZoomState = { mode: 'fit' }

function clampZoom(scale: number): number {
  if (!Number.isFinite(scale)) return 1
  return Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, scale))
}

type Size = { w: number; h: number }

/** Measures the content box of an element, updated on resize and when the element changes. */
function useElementSize(active: boolean): [Size, (el: HTMLDivElement | null) => void, RefObject<HTMLDivElement | null>] {
  const ref = useRef<HTMLDivElement | null>(null)
  const [node, setNode] = useState<HTMLDivElement | null>(null)
  const [size, setSize] = useState<Size>({ w: 0, h: 0 })
  // Callback ref: re-binds the observer if React swaps the element.
  const setRef = useCallback((el: HTMLDivElement | null) => {
    ref.current = el
    setNode(el)
  }, [])
  useLayoutEffect(() => {
    const el = node
    if (!el || !active) return
    const update = () => {
      const w = el.clientWidth
      const h = el.clientHeight
      setSize((prev) => (prev.w === w && prev.h === h ? prev : { w, h }))
    }
    update()
    if (typeof ResizeObserver === 'undefined') {
      window.addEventListener('resize', update)
      return () => window.removeEventListener('resize', update)
    }
    const ro = new ResizeObserver(update)
    ro.observe(el)
    return () => ro.disconnect()
  }, [node, active])
  return [size, setRef, ref]
}

/**
 * Shared zoom, pan and render logic for one preview stage (inline or lightbox).
 */
function useZoomStage(
  settings: PatternSettings | null,
  fontsReady: boolean,
  active: boolean,
  canvasRef: RefObject<HTMLCanvasElement | null>,
) {
  const [zoom, setZoom] = useState<ZoomState>(FIT)
  const [stage, setStageRef, stageRef] = useElementSize(active)
  const drag = useRef<{ x: number; y: number; left: number; top: number } | null>(null)
  const [dragging, setDragging] = useState(false)

  const fitScale = useMemo(() => {
    if (!settings || stage.w <= 0 || stage.h <= 0) return 1
    const availW = Math.max(40, stage.w - 24)
    const availH = Math.max(40, stage.h - 24)
    return Math.min(availW / settings.width, availH / settings.height)
  }, [settings, stage])

  const isFit = zoom.mode === 'fit'
  const scale = isFit ? fitScale : zoom.scale

  // Scale actually shown while in Fit mode, read from the rendered canvas so
  // stepping with - / + or the wheel always starts from what is on screen.
  const currentFitScale = useCallback(() => {
    const canvas = canvasRef.current
    if (canvas && settings && settings.width > 0) {
      const shown = canvas.getBoundingClientRect().width
      if (shown > 0) return shown / settings.width
    }
    return fitScale
  }, [canvasRef, settings, fitScale])

  // Render the canvas (native size when reasonable so zooming stays crisp).
  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas || !settings || !active) return
    const dpr = Math.min(typeof window !== 'undefined' ? window.devicePixelRatio || 1 : 1, 2)
    const native = settings.width * settings.height <= NATIVE_RENDER_MAX_PIXELS
    if (native) {
      renderPreview(canvas, settings, settings.width, settings.height)
    } else {
      renderPreview(
        canvas,
        settings,
        Math.round(settings.width * Math.max(fitScale, 1) * dpr),
        Math.round(settings.height * Math.max(fitScale, 1) * dpr),
      )
    }
    if (isFit) {
      // Fit mode: CSS sizes the canvas to the viewport (see .tp-zoom-fit rules).
      canvas.style.width = ''
      canvas.style.height = ''
    } else {
      canvas.style.width = Math.max(1, Math.round(settings.width * scale)) + 'px'
      canvas.style.height = Math.max(1, Math.round(settings.height * scale)) + 'px'
    }
  }, [settings, scale, isFit, fitScale, fontsReady, active, canvasRef])

  // Reset scroll position when switching back to Fit.
  useLayoutEffect(() => {
    const el = stageRef.current
    if (!el || !isFit) return
    el.scrollLeft = 0
    el.scrollTop = 0
  }, [isFit, stageRef, settings])

  const zoomBy = useCallback(
    (factor: number) => {
      setZoom((prev) => {
        const base = prev.mode === 'fit' ? currentFitScale() : prev.scale
        return { mode: 'zoom', scale: clampZoom(base * factor) }
      })
    },
    [currentFitScale],
  )
  const zoomIn = useCallback(() => zoomBy(ZOOM_STEP), [zoomBy])
  const zoomOut = useCallback(() => zoomBy(1 / ZOOM_STEP), [zoomBy])
  const setFit = useCallback(() => setZoom(FIT), [])
  const setActual = useCallback(() => setZoom({ mode: 'zoom', scale: 1 }), [])
  const toggleFit = useCallback(() => {
    setZoom((prev) => (prev.mode === 'fit' ? { mode: 'zoom', scale: 1 } : FIT))
  }, [])
  const reset = useCallback(() => setZoom(FIT), [])

  // Wheel zoom with a non-passive listener so the page does not scroll.
  useEffect(() => {
    const el = stageRef.current
    if (!el || !active || !settings) return
    const onWheel = (event: WheelEvent) => {
      event.preventDefault()
      const factor = event.deltaY < 0 ? 1.1 : 1 / 1.1
      setZoom((prev) => {
        const base = prev.mode === 'fit' ? currentFitScale() : prev.scale
        return { mode: 'zoom', scale: clampZoom(base * factor) }
      })
    }
    el.addEventListener('wheel', onWheel, { passive: false })
    return () => el.removeEventListener('wheel', onWheel)
  }, [active, settings, currentFitScale, stageRef, stage])

  const canPan = Boolean(
    settings &&
      (settings.width * scale > stage.w - 2 || settings.height * scale > stage.h - 2),
  )

  const onPointerDown = (event: ReactPointerEvent<HTMLDivElement>) => {
    const el = stageRef.current
    if (!el || !canPan || event.button !== 0) return
    drag.current = { x: event.clientX, y: event.clientY, left: el.scrollLeft, top: el.scrollTop }
    setDragging(true)
    el.setPointerCapture?.(event.pointerId)
  }
  const onPointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    const el = stageRef.current
    const d = drag.current
    if (!el || !d) return
    el.scrollLeft = d.left - (event.clientX - d.x)
    el.scrollTop = d.top - (event.clientY - d.y)
  }
  const endDrag = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (!drag.current) return
    drag.current = null
    setDragging(false)
    stageRef.current?.releasePointerCapture?.(event.pointerId)
  }

  const stageHandlers = {
    onPointerDown,
    onPointerMove,
    onPointerUp: endDrag,
    onPointerCancel: endDrag,
    onDoubleClick: toggleFit,
  }
  const stageClass =
    (isFit ? ' tp-zoom-fit' : canPan ? ' tp-zoom-pannable' : '') + (dragging && !isFit ? ' tp-zoom-dragging' : '')
  const readout = zoom.mode === 'fit' ? 'Fit' : Math.round(scale * 100) + '%'

  return {
    zoom,
    scale,
    readout,
    zoomIn,
    zoomOut,
    setFit,
    setActual,
    reset,
    setStageRef,
    stageHandlers,
    stageClass,
  }
}

type ZoomStage = ReturnType<typeof useZoomStage>

function ZoomToolbar({ stage, children }: { stage: ZoomStage; children?: ReactNode }) {
  return (
    <div className="tp-zoom-toolbar" role="group" aria-label="Preview zoom">
      <button
        type="button"
        className={'tp-zoom-btn' + (stage.zoom.mode === 'fit' ? ' tp-zoom-btn-active' : '')}
        onClick={stage.setFit}
        title="Fit the whole pattern in the preview"
      >
        Fit
      </button>
      <button
        type="button"
        className={'tp-zoom-btn' + (stage.zoom.mode === 'zoom' && stage.scale === 1 ? ' tp-zoom-btn-active' : '')}
        onClick={stage.setActual}
        title="Show at 100% (one pattern pixel per screen pixel)"
      >
        100%
      </button>
      <button
        type="button"
        className="tp-zoom-btn"
        onClick={stage.zoomOut}
        disabled={stage.zoom.mode === 'zoom' && stage.scale <= MIN_ZOOM}
        aria-label="Zoom out"
        title="Zoom out"
      >
        -
      </button>
      <span className="tp-zoom-readout" aria-live="polite">
        {stage.readout}
      </span>
      <button
        type="button"
        className="tp-zoom-btn"
        onClick={stage.zoomIn}
        disabled={stage.zoom.mode === 'zoom' && stage.scale >= MAX_ZOOM}
        aria-label="Zoom in"
        title="Zoom in"
      >
        +
      </button>
      {children}
    </div>
  )
}

function PatternLightbox({
  settings,
  fontsReady,
  onClose,
}: {
  settings: PatternSettings
  fontsReady: boolean
  onClose: () => void
}) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null)
  const stage: ZoomStage = useZoomStage(settings, fontsReady, true, canvasRef)
  const closeRef = useRef<HTMLButtonElement | null>(null)

  useEffect(() => {
    closeRef.current?.focus()
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.stopPropagation()
        onClose()
      }
    }
    window.addEventListener('keydown', onKey)
    const prevOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => {
      window.removeEventListener('keydown', onKey)
      document.body.style.overflow = prevOverflow
    }
  }, [onClose])

  return createPortal(
    <div className="tp-lightbox" role="dialog" aria-modal="true" aria-label="Test pattern preview, expanded">
      <div className="tp-lightbox-bar">
        <ZoomToolbar stage={stage} />
        <span className="tp-lightbox-dims">
          {settings.width} × {settings.height} px
        </span>
        <button type="button" className="tp-zoom-btn tp-lightbox-close" ref={closeRef} onClick={onClose}>
          Close
        </button>
      </div>
      <div
        className={'tp-lightbox-stage' + stage.stageClass}
        ref={stage.setStageRef}
        {...stage.stageHandlers}
      >
        <div className="tp-zoom-center">
          <canvas
            ref={canvasRef}
            className="tp-preview-canvas tp-zoom-canvas"
            aria-label={'Test pattern preview (' + settings.width + ' by ' + settings.height + ')'}
          />
        </div>
      </div>
    </div>,
    document.body,
  )
}

export function PatternPreview({
  screenKey,
  checked,
  checking,
  hasResolution,
}: PatternPreviewProps) {
  const [fontsReady, setFontsReady] = useState(false)
  const [lastValidByKey, setLastValidByKey] = useState<Record<string, PatternSettings>>({})
  const [lightboxOpen, setLightboxOpen] = useState(false)

  useEffect(() => {
    let cancelled = false
    void loadPatternFonts().then(() => {
      if (!cancelled) setFontsReady(true)
    })
    return () => {
      cancelled = true
    }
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

  const canvasRef = useRef<HTMLCanvasElement | null>(null)
  const stage: ZoomStage = useZoomStage(activeSettings, fontsReady, true, canvasRef)

  const closeLightbox = useCallback(() => setLightboxOpen(false), [])

  const tooLargeMessage =
    checked?.errors[0]?.message ??
    'This screen exceeds the 16,384 px side or 268 MP export limit and cannot be rendered.'

  return (
    <div className="tp-preview-shell" key={screenKey}>
      {activeSettings && (
        <ZoomToolbar stage={stage}>
          <button
            type="button"
            className="tp-zoom-btn tp-zoom-expand"
            onClick={() => setLightboxOpen(true)}
            title="Open the preview full screen"
          >
            Expand
          </button>
        </ZoomToolbar>
      )}
      <div
        className={'tp-preview-stage' + (isInvalid ? ' tp-preview-stage-invalid' : '') + stage.stageClass}
        ref={stage.setStageRef}
        {...(activeSettings ? stage.stageHandlers : {})}
      >
        {isTooLarge ? (
          <div className="tp-preview-overlimit" role="alert">
            <strong>Canvas exceeds export limit</strong>
            <p>{tooLargeMessage}</p>
          </div>
        ) : activeSettings ? (
          <div className="tp-zoom-center">
            <canvas
              ref={canvasRef}
              className="tp-preview-canvas tp-zoom-canvas"
              aria-label={'Test pattern preview (' + activeSettings.width + ' by ' + activeSettings.height + ')'}
            />
          </div>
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

      {lightboxOpen && activeSettings && (
        <PatternLightbox settings={activeSettings} fontsReady={fontsReady} onClose={closeLightbox} />
      )}
    </div>
  )
}
