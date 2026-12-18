import type { TestPatternScreenResult } from './api'
import { LimitError, renderPngBlob, type BlendConfig, type PatternSettings } from '../test-patterns'
import type { RenderWorkerRequest, RenderWorkerResponse } from '../test-patterns/render.worker'

function parseWxH(text: string | undefined, fallbackW: number, fallbackH: number): [number, number] {
  if (!text) return [fallbackW, fallbackH]
  const parts = text.split('x').map(Number)
  if (parts.length === 2 && Number.isInteger(parts[0]) && parts[0] > 0 && Number.isInteger(parts[1]) && parts[1] > 0) {
    return [parts[0], parts[1]]
  }
  return [fallbackW, fallbackH]
}

export function resolvedScreenToPatternSettings(screen: TestPatternScreenResult): PatternSettings {
  if (!screen.canvas) {
    throw new Error(`${screen.id ?? 'This screen'} has no resolution yet, so a pattern can't be made.`)
  }

  const [panelW, panelH] = parseWxH(screen.settings.panel_resolution, 192, 192)
  const squarePx = screen.settings.projection?.square_px ?? 120

  let blend: BlendConfig | null = null
  if (screen.settings.blend) {
    const [displayW, displayH] = parseWxH(screen.settings.blend.display_resolution, 1920, 1080)
    blend = {
      cols: screen.settings.blend.displays.cols,
      rows: screen.settings.blend.displays.rows,
      displayW,
      displayH,
      overlapX: screen.settings.blend.overlap?.x ?? 0,
      overlapY: screen.settings.blend.overlap?.y ?? 0,
    }
  }

  const info = screen.settings.info ?? {}
  const layers = screen.settings.layers ?? {}
  const ledGray = screen.settings.led_gray ?? {}
  const hLine = screen.settings.horizontal_line ?? {}

  return {
    style: screen.style,
    width: screen.canvas.width,
    height: screen.canvas.height,
    label: screen.id ?? undefined,
    panel: { w: panelW, h: panelH },
    squarePx,
    blend,
    info: {
      enabled: info.enabled ?? true,
      project_name: info.project_name ?? true,
      screen_id: info.screen_id ?? true,
      display_name: info.display_name ?? true,
      resolution: info.resolution ?? true,
      count: info.count ?? true,
      ratio: info.ratio ?? true,
      generated: info.generated ?? true,
      size_percent: info.size_percent ?? 100,
      lines: screen.lines ?? {},
    },
    layers: {
      panel_labels: layers.panel_labels ?? true,
      edge_labels: layers.edge_labels ?? true,
      circles: layers.circles ?? true,
      diagonals: layers.diagonals ?? true,
      crosshair: layers.crosshair ?? true,
      grid: layers.grid ?? true,
    },
    ledGray: {
      panel_color_1: ledGray.panel_color_1 ?? '#9c9c9c',
      panel_color_2: ledGray.panel_color_2 ?? '#525252',
      grid_color: ledGray.grid_color ?? '#d62828',
      text_color: ledGray.text_color ?? '#ffffff',
      crosshair_color: ledGray.crosshair_color ?? '#ffffff',
      grid_line_px: ledGray.grid_line_px ?? 3,
      crosshair_px: ledGray.crosshair_px ?? 4,
      crosshair_length_px: ledGray.crosshair_length_px ?? null,
    },
    horizontalLine: {
      enabled: hLine.enabled ?? false,
      color: hLine.color ?? '#00ff00',
      thickness_px: hLine.thickness_px ?? 4,
      y_percent: hLine.y_percent ?? 50,
      above_info_block: hLine.above_info_block ?? false,
    },
  }
}

export async function renderPatternPngOffThread(settings: PatternSettings): Promise<Blob> {
  if (typeof Worker === 'undefined') {
    return renderPngBlob(settings)
  }

  let worker: Worker | null = null
  try {
    worker = new Worker(new URL('../test-patterns/render.worker.ts', import.meta.url), {
      type: 'module',
    })
  } catch {
    return renderPngBlob(settings)
  }

  try {
    return await new Promise<Blob>((resolve, reject) => {
      const activeWorker = worker!
      activeWorker.onmessage = (event: MessageEvent<RenderWorkerResponse>) => {
        const msg = event.data
        if (msg.id !== 1) return
        if (msg.ok) {
          resolve(msg.blob)
        } else if (msg.isLimitError) {
          reject(new LimitError(msg.error, settings.width, settings.height))
        } else {
          reject(new Error(msg.error))
        }
      }
      activeWorker.onerror = () => {
        reject(new Error('Test pattern worker failed.'))
      }
      const req: RenderWorkerRequest = { id: 1, settings }
      activeWorker.postMessage(req)
    })
  } catch (err) {
    if (err instanceof LimitError) {
      throw err
    }
    return renderPngBlob(settings)
  } finally {
    worker.terminate()
  }
}
