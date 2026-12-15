import { useLayoutEffect, useRef } from 'react'
import { fitScreenBox, parseDisplayResolution, reduceAspect } from './aspectRatio'
import { fitPreviewLabel } from './previewLabel'

type AspectCardProps = {
  resolution: string
  accent?: string
  screenId?: string
  name?: string
}

export function AspectCard({ resolution, accent, screenId, name }: AspectCardProps) {
  const parsed = parseDisplayResolution(resolution)
  const aspect = parsed ? reduceAspect(parsed.width, parsed.height) : null
  const box = parsed ? fitScreenBox(parsed.width, parsed.height) : null
  const idText = (screenId ?? '').trim()
  const nameText = (name ?? '').trim()
  const labelRef = useRef<HTMLDivElement>(null)
  const boxWidth = box?.width ?? 0
  const boxHeight = box?.height ?? 0
  useLayoutEffect(() => {
    if (labelRef.current) {
      fitPreviewLabel(labelRef.current)
    }
  }, [boxWidth, boxHeight, idText, nameText])

  return (
    <div
      className={`aspect-card${aspect ? '' : ' aspect-card-empty'}`}
      aria-label={
        aspect && parsed
          ? `${parsed.width} by ${parsed.height}, aspect ${aspect.label}`
          : 'Aspect ratio waiting for a resolution'
      }
    >
      <div className="aspect-card-stage" aria-hidden="true">
        {box ? (
          <div
            className="aspect-card-screen"
            style={{
              width: box.width,
              height: box.height,
              ...(accent ? { borderColor: accent, boxShadow: `inset 0 0 0 1px ${accent}55` } : {}),
            }}
          >
            {(idText || nameText) && (
              <div className="aspect-card-label" ref={labelRef} aria-hidden="true">
                {idText && <span className="aspect-card-label-id">{idText}</span>}
                {nameText && <span className="aspect-card-label-name">{nameText}</span>}
              </div>
            )}
          </div>
        ) : (
          <div className="aspect-card-placeholder" />
        )}
      </div>
      <div className="aspect-card-meta">
        {aspect && parsed ? (
          <>
            <span className="aspect-card-res">
              {parsed.width}×{parsed.height}
            </span>
            <span className="aspect-card-ratio">{aspect.label}</span>
          </>
        ) : (
          <span className="aspect-card-wait">Aspect appears with a resolution like 1920x1080</span>
        )}
      </div>
    </div>
  )
}
