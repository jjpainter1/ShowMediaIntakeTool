import type { BlendConfig, BlendZones, Ctx2D, GridCounts, Derived, PatternSettings } from './types';

export function gridCounts(width: number, height: number, cellW: number, cellH: number): GridCounts {
  const cols = Math.ceil(width / cellW);
  const rows = Math.ceil(height / cellH);
  const count = cols * rows;
  const last_col_px = width - (cols - 1) * cellW;
  const last_row_px = height - (rows - 1) * cellH;

  return { cols, rows, count, last_col_px, last_row_px };
}

export function blendCanvas(blend: BlendConfig): { width: number; height: number } {
  const width = blend.cols * blend.displayW - (blend.cols - 1) * blend.overlapX;
  const height = blend.rows * blend.displayH - (blend.rows - 1) * blend.overlapY;

  return { width, height };
}

/** Offset of the blend raster on the screen. Negative when the raster is larger (overscan, centered). */
export function blendOffsets(
  blend: BlendConfig,
  screenW?: number,
  screenH?: number,
): { x: number; y: number } {
  const size = blendCanvas(blend);
  return {
    x: screenW !== undefined && size.width > screenW ? -Math.floor((size.width - screenW) / 2) : 0,
    y: screenH !== undefined && size.height > screenH ? -Math.floor((size.height - screenH) / 2) : 0,
  };
}

export function blendZones(blend: BlendConfig, screenW?: number, screenH?: number): BlendZones {
  const offset = blendOffsets(blend, screenW, screenH);
  const stepX = blend.displayW - blend.overlapX;
  const stepY = blend.displayH - blend.overlapY;
  const canvasHeight = blendCanvas(blend).height;

  const vertical: { x: number; y: number; width: number; height: number }[] = [];
  for (let c = 1; c < blend.cols; c++) {
    if (blend.overlapX > 0) {
      vertical.push({
        x: offset.x + c * stepX,
        y: offset.y,
        width: blend.overlapX,
        height: canvasHeight
      });
    }
  }

  const horizontal: { x: number; y: number; width: number; height: number }[] = [];
  for (let r = 1; r < blend.rows; r++) {
    if (blend.overlapY > 0) {
      horizontal.push({
        x: offset.x,
        y: offset.y + r * stepY,
        width: blendCanvas(blend).width,
        height: blend.overlapY
      });
    }
  }

  const projectors: { label: string; x: number; y: number; width: number; height: number }[] = [];
  let idx = 0;
  for (let r = 0; r < blend.rows; r++) {
    for (let c = 0; c < blend.cols; c++) {
      projectors.push({
        label: `P${idx + 1}`,
        x: offset.x + c * stepX,
        y: offset.y + r * stepY,
        width: blend.displayW,
        height: blend.displayH
      });
      idx++;
    }
  }

  return { vertical, horizontal, projectors };
}

export function horizontalLineY(height: number, thicknessPx: number, yPercent: number): number {
  const thickness = Math.max(1, Math.min(height, Math.round(thicknessPx)));
  let y = Math.round((yPercent / 100) * (height - thickness));
  const max = Math.max(0, height - thickness);
  y = Math.max(0, Math.min(y, max));

  return y;
}

export function snapLineCoord(pos: number, lineWidth: number): number {
  const roundedPos = Math.round(pos);
  const remainder = Math.round(lineWidth) % 2;

  return roundedPos + (remainder === 1 ? 0.5 : 0);
}

export type GridCell = { start: number; end: number }

/**
 * Grid anchored on the exact center of a span so partial edge cells match on both sides.
 * Lines sit at center + k * step. Lines on the span edges (0 or length) are left to the border.
 */
export function centeredGrid(
  length: number,
  step: number,
): { lines: number[]; cells: GridCell[] } {
  const lines: number[] = [];
  if (!(step > 0) || !(length > 0)) {
    return { lines, cells: [{ start: 0, end: Math.max(0, length) }] };
  }
  const center = length / 2;
  const eps = 1e-6;
  const kStart = Math.ceil((0 - center) / step - eps);
  const kEnd = Math.floor((length - center) / step + eps);
  for (let k = kStart; k <= kEnd; k++) {
    const line = center + k * step;
    if (line > eps && line < length - eps) lines.push(line);
  }
  const boundaries = [0, ...lines, length];
  const cells: GridCell[] = [];
  for (let i = 0; i < boundaries.length - 1; i++) {
    cells.push({ start: boundaries[i], end: boundaries[i + 1] });
  }
  return { lines, cells };
}

/** Draws text with a crisp dark outline and a subtle drop shadow so it stays readable over guides. */
export function fillTextOutlined(
  ctx: Ctx2D,
  text: string,
  x: number,
  y: number,
  fontSize: number,
): void {
  ctx.save();
  ctx.lineJoin = 'round';
  ctx.miterLimit = 2;
  ctx.strokeStyle = 'rgba(0, 0, 0, 0.88)';
  ctx.lineWidth = Math.max(3, fontSize * 0.16);
  ctx.shadowColor = 'rgba(0, 0, 0, 0.7)';
  ctx.shadowBlur = 4;
  ctx.shadowOffsetX = 0;
  ctx.shadowOffsetY = 1;
  ctx.strokeText(text, x, y);
  ctx.fillText(text, x, y);
  ctx.restore();
}

export function formatPanelLabel(colIndex: number, rowIndex: number, totalCols: number, totalRows: number): string {
  const colDigits = Math.max(2, String(totalCols).length);
  const rowDigits = Math.max(1, String(totalRows).length);

  return `C${String(colIndex + 1).padStart(colDigits, '0')}·R${String(rowIndex + 1).padStart(rowDigits, '0')}`;
}

export function formatRowLetter(rowIndex: number): string {
  let result = '';
  let n = rowIndex;

  while (n >= 0) {
    const remainder = n % 26;
    result = String.fromCharCode(65 + remainder) + result;
    n = Math.floor(n / 26) - 1;
  }

  return result;
}

export function derive(settings: PatternSettings): Derived {
  const isLed = settings.style === 'led_color' || settings.style === 'led_gray';
  
  let panels: GridCounts & { panel_w: number; panel_h: number } | undefined;
  let squares: GridCounts & { square_px: number } | undefined;
  let blend: { canvasW: number; canvasH: number; zones: BlendZones } | undefined;

  const ratio = Math.round((settings.width / settings.height) * 100) / 100;

  if (isLed) {
    const panel_w = settings.panel?.w ?? 192;
    const panel_h = settings.panel?.h ?? 192;
    panels = { ...gridCounts(settings.width, settings.height, panel_w, panel_h), panel_w, panel_h };
  } else {
    const square_px = settings.squarePx ?? 120;
    squares = { ...gridCounts(settings.width, settings.height, square_px, square_px), square_px };
  }

  if (settings.style === 'projection_blend' && settings.blend) {
    const canvasSize = blendCanvas(settings.blend);
    blend = {
      canvasW: canvasSize.width,
      canvasH: canvasSize.height,
      zones: blendZones(settings.blend, settings.width, settings.height)
    };
  }

  const cornerCircleRadius = isLed 
    ? Math.min(panels!.panel_w, panels!.panel_h) * 1.5 
    : settings.height / 4;
  
  const centerOuterRadius = settings.height / 2;
  const centerInnerRadius = settings.height / 4;

  const horizontalLineYValue = horizontalLineY(
    settings.height,
    settings.horizontalLine.thickness_px,
    settings.horizontalLine.y_percent
  );

  return {
    width: settings.width,
    height: settings.height,
    ratio,
    panels,
    squares,
    blend,
    cornerCircleRadius,
    centerOuterRadius,
    centerInnerRadius,
    horizontalLineY: horizontalLineYValue
  };
}
