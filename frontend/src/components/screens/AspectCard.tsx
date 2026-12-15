import { fitScreenBox, parseDisplayResolution, reduceAspect } from './aspectRatio'

type AspectCardProps = {
  resolution: string
  accent?: string
  position?: number
}

export function AspectCard({ resolution, accent, position }: AspectCardProps) {
  const parsed = parseDisplayResolution(resolution)
  const aspect = parsed ? reduceAspect(parsed.width, parsed.height) : null
  const box = parsed ? fitScreenBox(parsed.width, parsed.height) : null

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
            {position !== undefined && <span className="aspect-card-number">{position}</span>}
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
