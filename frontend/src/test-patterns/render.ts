import type { PatternSettings } from './types';
import { assertCanvasWithinLimits } from './limits';
import { drawPattern } from './draw';
import { loadPatternFonts } from './fonts';

function fnv1a32(data: string): number {
  let hash = 0x811c9dc5;
  for (let i = 0; i < data.length; i++) {
    hash ^= data.charCodeAt(i);
    hash = Math.imul(hash, 0x01000193);
  }
  return hash >>> 0;
}

export function settingsKey(settings: PatternSettings): string {
  // Sort keys deterministically
  const sortedKeys = Object.keys(settings).sort();
  const sortedObj: Record<string, unknown> = {};
  for (const key of sortedKeys) {
    sortedObj[key] = (settings as unknown as Record<string, unknown>)[key];
  }
  
  // Stringify with deterministic ordering
  const jsonString = JSON.stringify(sortedObj);
  
  // Compute FNV-1a hash and convert to hex
  const hash = fnv1a32(jsonString);
  const hashHex = hash.toString(16).padStart(8, '0');
  
  // Include dimensions and style for uniqueness
  const dimensions = `${settings.width}x${settings.height}`;
  const style = settings.style ?? 'default';
  
  return `pattern:${hashHex}:${dimensions}:${style}`;
}

export function renderPreview(
  canvas: HTMLCanvasElement | OffscreenCanvas,
  settings: PatternSettings,
  maxW: number,
  maxH: number,
  fontFamily?: string
): void {
  const scale = Math.min(maxW / settings.width, maxH / settings.height, 1);
  const clampedScale = Math.max(0.001, scale); // Ensure > 0
  
  canvas.width = Math.max(1, Math.round(settings.width * clampedScale));
  canvas.height = Math.max(1, Math.round(settings.height * clampedScale));
  
  const ctx = canvas.getContext('2d', { alpha: false });
  if (!ctx) {
    throw new Error('Failed to get 2D context from canvas');
  }
  
  ctx.imageSmoothingEnabled = false;
  drawPattern(ctx, settings, { scale: clampedScale, fontFamily });
}

export async function renderPngBlob(settings: PatternSettings): Promise<Blob> {
  // Validate dimensions
  assertCanvasWithinLimits(
    settings.width,
    settings.height,
    settings.label ?? settings.info?.lines?.screen_id ?? 'This screen'
  );
  
  // Load fonts
  await loadPatternFonts();
  
  // Prefer OffscreenCanvas when available
  let canvas: HTMLCanvasElement | OffscreenCanvas;
  if (typeof OffscreenCanvas !== 'undefined') {
    canvas = new OffscreenCanvas(settings.width, settings.height);
  } else {
    canvas = document.createElement('canvas');
    canvas.width = settings.width;
    canvas.height = settings.height;
  }
  
  const ctx = canvas.getContext('2d', { alpha: false });
  if (!ctx) {
    throw new Error('Failed to get 2D context from canvas for PNG rendering');
  }
  
  ctx.imageSmoothingEnabled = false;
  drawPattern(ctx, settings);
  
  // Convert to blob
  let blob: Blob | null;
  try {
    if (typeof OffscreenCanvas !== 'undefined' && canvas instanceof OffscreenCanvas) {
      blob = await canvas.convertToBlob({ type: 'image/png' });
    } else {
      blob = await new Promise<Blob | null>((resolve, reject) => {
        (canvas as HTMLCanvasElement).toBlob(
          (result) => {
            if (result === null) {
              reject(new Error('Failed to encode canvas as PNG'));
            } else {
              resolve(result);
            }
          },
          'image/png'
        );
      });
    }
  } catch (err) {
    throw new Error(`PNG encoding failed: ${err instanceof Error ? err.message : String(err)}`, { cause: err });
  }
  
  if (!blob) {
    throw new Error('Canvas conversion to PNG blob returned null');
  }
  
  return blob;
}
