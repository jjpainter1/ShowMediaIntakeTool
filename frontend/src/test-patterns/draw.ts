import type { Ctx2D, PatternSettings, DrawOptions } from './types';
import { derive } from './geometry';
import { safeHexColor } from './palette';
import { PATTERN_FONT_FAMILY } from './fonts';
import { drawLedColor, drawLedColorPanelLabels } from './styles/ledColor';
import { drawLedGray, drawLedGrayPanelLabels } from './styles/ledGray';
import { drawProjection, drawProjectionEdgeLabels } from './styles/projection';
import { drawProjectionBlend } from './styles/projectionBlend';
import { computeInfoBlockLayout, drawInfoBlock } from './infoBlock';

function drawHorizontalLine(ctx: Ctx2D, settings: PatternSettings, derived: ReturnType<typeof derive>): void {
  if (!settings.horizontalLine.enabled) return;

  const thickness = Math.max(1, Math.min(settings.height, Math.round(settings.horizontalLine.thickness_px)));
  const y = derived.horizontalLineY;
  ctx.fillStyle = safeHexColor(settings.horizontalLine.color, '#00ff00');
  ctx.fillRect(0, y, settings.width, thickness);
}

export function drawPattern(ctx: Ctx2D, settings: PatternSettings, options?: DrawOptions): void {
  // 1. Save ctx state
  ctx.save();

  try {
    // 2. Clip to region rect if provided
    if (options?.region) {
      const { x, y, width, height } = options.region;
      ctx.beginPath();
      ctx.rect(x, y, width, height);
      ctx.clip();
    }

    // 3. Scale if provided and not 1
    if (options?.scale && options.scale !== 1) {
      ctx.scale(options.scale, options.scale);
    }

    // 4. Disable image smoothing for crisp rendering
    ctx.imageSmoothingEnabled = false;

    // 5. Compute derived values and font family
    const derived = derive(settings);
    const fontFamily = options?.fontFamily ?? PATTERN_FONT_FAMILY;

    // 6. Draw the selected style
    switch (settings.style) {
      case 'led_color':
        drawLedColor(ctx, settings, derived);
        break;
      case 'led_gray':
        drawLedGray(ctx, settings, derived);
        break;
      case 'projection':
        drawProjection(ctx, settings, derived);
        break;
      case 'projection_blend':
        drawProjectionBlend(ctx, settings, derived, fontFamily);
        break;
    }

    // 7 & 8. Layering order for horizontal line and info block
    // Horizontal line BEFORE info block if not above_info_block
    if (settings.horizontalLine.enabled && !settings.horizontalLine.above_info_block) {
      drawHorizontalLine(ctx, settings, derived);
    }

    // Panel and edge labels sit on top of all geometry (grid, diagonals, circles,
    // crosshair, blend zones and the horizontal line), but under the Info Block.
    switch (settings.style) {
      case 'led_color':
        drawLedColorPanelLabels(ctx, settings, derived, fontFamily);
        break;
      case 'led_gray':
        drawLedGrayPanelLabels(ctx, settings, derived, fontFamily);
        break;
      case 'projection':
      case 'projection_blend':
        drawProjectionEdgeLabels(ctx, settings, derived, fontFamily);
        break;
    }

    // Info block
    if (settings.info.enabled !== false) {
      const measure = (text: string, font: string): number => {
        ctx.font = font;
        return ctx.measureText(text).width;
      };
      const layout = computeInfoBlockLayout(settings, measure, fontFamily);
      if (layout) {
        drawInfoBlock(ctx, layout, fontFamily);
      }
    }

    // Horizontal line ON TOP of info block if above_info_block
    if (settings.horizontalLine.enabled && settings.horizontalLine.above_info_block) {
      drawHorizontalLine(ctx, settings, derived);
    }
  } finally {
    // 9. Restore ctx state
    ctx.restore();
  }
}
