import type { PatternSettings } from './types'
import { renderPngBlob } from './render'
import { LimitError } from './limits'

export interface RenderWorkerRequest {
  id: number
  settings: PatternSettings
}

export type RenderWorkerResponse =
  | { id: number; ok: true; blob: Blob }
  | { id: number; ok: false; error: string; isLimitError: boolean }

self.addEventListener('message', async (event: MessageEvent<RenderWorkerRequest>) => {
  const { id, settings } = event.data
  try {
    const blob = await renderPngBlob(settings)
    const response: RenderWorkerResponse = { id, ok: true, blob }
    self.postMessage(response)
  } catch (err) {
    const response: RenderWorkerResponse = {
      id,
      ok: false,
      error: err instanceof Error ? err.message : String(err),
      isLimitError: err instanceof LimitError,
    }
    self.postMessage(response)
  }
})
