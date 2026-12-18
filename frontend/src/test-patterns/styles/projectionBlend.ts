import type { BlendProjectorRect, Ctx2D, Derived, PatternSettings } from '../types';
import { snapLineCoord } from '../geometry';
import { BLEND_TINT_FILL, BLEND_EDGE_COLOR, BLEND_BADGE_FILL, BLEND_BADGE_STROKE, PROJECTOR_BADGE_FILL, PROJECTOR_BADGE_STROKE } from '../palette';
import { drawProjection } from './projection';

export function drawProjectionBlend(ctx: Ctx2D, settings: PatternSettings, derived: Derived, fontFamily: string): void {
  // Step 1: Draw base projection
  drawProjection(ctx, settings, derived, fontFamily);

  // Step 2: Early return if no blend data
  if (!derived.blend) {
    return;
  }

  const { width, height } = settings;

  // Helper to draw pill badge
  function drawPillBadge(x: number, y: number, label: string, fill: string, stroke: string): void {
    ctx.save();
    
    // Measure text for badge width calculation
    ctx.font = `bold 14px ${fontFamily}`;
    const textWidth = ctx.measureText(label).width;
    const paddingX = 12;
        const badgeRadius = 8;
    const badgeHeight = 28;
    
    // Draw rounded rectangle
    ctx.fillStyle = fill;
    ctx.strokeStyle = stroke;
    ctx.lineWidth = 1.5;
    
    const rectX = x - (textWidth / 2 + paddingX);
    const rectY = y - badgeHeight / 2;
    
    // Create rounded rectangle path
    const r = badgeRadius;
    const w = textWidth + paddingX * 2;
    const h = badgeHeight;
    
    ctx.beginPath();
    ctx.moveTo(rectX + r, rectY);
    ctx.lineTo(rectX + w - r, rectY);
    ctx.quadraticCurveTo(rectX + w, rectY, rectX + w, rectY + r);
    ctx.lineTo(rectX + w, rectY + h - r);
    ctx.quadraticCurveTo(rectX + w, rectY + h, rectX + w - r, rectY + h);
    ctx.lineTo(rectX + r, rectY + h);
    ctx.quadraticCurveTo(rectX, rectY + h, rectX, rectY + h - r);
    ctx.lineTo(rectX, rectY + r);
    ctx.quadraticCurveTo(rectX, rectY, rectX + r, rectY);
    ctx.closePath();
    
    ctx.fill();
    ctx.stroke();
    
    // Draw text
    ctx.fillStyle = '#FFFFFF';
    ctx.font = `bold 14px ${fontFamily}`;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(label, x, y);
    
    ctx.restore();
  }

  // Helper to draw projector badge
  function drawProjectorBadge(x: number, y: number, label: string, index: number, p: BlendProjectorRect): void {
    ctx.save();
    
    const badgeRadius = 10;
    const paddingX = 16;
    const paddingY = 8;
    const lineHeight = 24;
    
    // Measure text for badge width calculation
    ctx.font = `bold 16px ${fontFamily}`;
    const line1Width = ctx.measureText(label).width;
    ctx.font = `14px ${fontFamily}`;
    const line2Label = `Projector ${index + 1} · px ${p.x}–${p.x + p.width}`;
    const line2Width = ctx.measureText(line2Label).width;
    
    const badgeHeight = lineHeight * 2 + paddingY * 2;
    const badgeWidth = Math.max(line1Width, line2Width) + paddingX * 2;
    
    const rectX = x - badgeWidth / 2;
    const rectY = y - badgeHeight / 2;
    
    // Draw rounded rectangle
    ctx.fillStyle = PROJECTOR_BADGE_FILL;
    ctx.strokeStyle = PROJECTOR_BADGE_STROKE;
    ctx.lineWidth = 1.5;
    
    const r = badgeRadius;
    
    ctx.beginPath();
    ctx.moveTo(rectX + r, rectY);
    ctx.lineTo(rectX + badgeWidth - r, rectY);
    ctx.quadraticCurveTo(rectX + badgeWidth, rectY, rectX + badgeWidth, rectY + r);
    ctx.lineTo(rectX + badgeWidth, rectY + badgeHeight - r);
    ctx.quadraticCurveTo(rectX + badgeWidth, rectY + badgeHeight, rectX + badgeWidth - r, rectY + badgeHeight);
    ctx.lineTo(rectX + r, rectY + badgeHeight);
    ctx.quadraticCurveTo(rectX, rectY + badgeHeight, rectX, rectY + badgeHeight - r);
    ctx.lineTo(rectX, rectY + r);
    ctx.quadraticCurveTo(rectX, rectY, rectX + r, rectY);
    ctx.closePath();
    
    ctx.fill();
    ctx.stroke();
    
    // Draw text lines
    const line1Y = y - lineHeight / 2;
    const line2Y = y + lineHeight / 2;
    
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    
    ctx.fillStyle = '#FFFFFF';
    ctx.font = `bold 16px ${fontFamily}`;
    ctx.fillText(label, x, line1Y);
    
    ctx.fillStyle = '#B0B0B0'; // muted light gray
    ctx.font = `14px ${fontFamily}`;
    ctx.fillText(line2Label, x, line2Y);
    
    ctx.restore();
  }

  // Step 3: Draw vertical blend zones
  const vZones = derived.blend.zones.vertical || [];
  for (const z of vZones) {
    // Fill with tint color
    ctx.fillStyle = BLEND_TINT_FILL;
    ctx.fillRect(z.x, z.y, z.width, z.height);
    
    // Draw dashed vertical boundaries
    const leftX = snapLineCoord(z.x, 2);
    const rightX = snapLineCoord(z.x + z.width, 2);
    
    ctx.save();
    ctx.strokeStyle = BLEND_EDGE_COLOR;
    ctx.lineWidth = 2;
    ctx.setLineDash([10, 6]);
    
    // Left boundary
    ctx.beginPath();
    ctx.moveTo(leftX, z.y);
    ctx.lineTo(leftX, z.y + z.height);
    ctx.stroke();
    
    // Right boundary
    ctx.beginPath();
    ctx.moveTo(rightX, z.y);
    ctx.lineTo(rightX, z.y + z.height);
    ctx.stroke();
    
    ctx.restore();
    
    // Draw pill badges at top and bottom positions
    const badgeYTop = Math.min(height * 0.14, 140);
    const badgeYBottom = height - Math.min(height * 0.14, 140);
    const centerX = z.x + z.width / 2;
    
    drawPillBadge(centerX, badgeYTop, `BLEND ${z.width} px`, BLEND_BADGE_FILL, BLEND_BADGE_STROKE);
    drawPillBadge(centerX, badgeYBottom, `BLEND ${z.width} px`, BLEND_BADGE_FILL, BLEND_BADGE_STROKE);
  }

  // Step 4: Draw horizontal blend zones
  const hZones = derived.blend.zones.horizontal || [];
  for (const z of hZones) {
    // Fill with tint color
    ctx.fillStyle = BLEND_TINT_FILL;
    ctx.fillRect(z.x, z.y, z.width, z.height);
    
    // Draw dashed horizontal boundaries
    const topY = snapLineCoord(z.y, 2);
    const bottomY = snapLineCoord(z.y + z.height, 2);
    
    ctx.save();
    ctx.strokeStyle = BLEND_EDGE_COLOR;
    ctx.lineWidth = 2;
    ctx.setLineDash([10, 6]);
    
    // Top boundary
    ctx.beginPath();
    ctx.moveTo(z.x, topY);
    ctx.lineTo(z.x + z.width, topY);
    ctx.stroke();
    
    // Bottom boundary
    ctx.beginPath();
    ctx.moveTo(z.x, bottomY);
    ctx.lineTo(z.x + z.width, bottomY);
    ctx.stroke();
    
    ctx.restore();
    
    // Draw pill badges at left and right positions
    const badgeXLeft = Math.min(width * 0.14, 140);
    const badgeXRight = width - Math.min(width * 0.14, 140);
    const centerY = z.y + z.height / 2;
    
    drawPillBadge(badgeXLeft, centerY, `BLEND ${z.height} px`, BLEND_BADGE_FILL, BLEND_BADGE_STROKE);
    drawPillBadge(badgeXRight, centerY, `BLEND ${z.height} px`, BLEND_BADGE_FILL, BLEND_BADGE_STROKE);
  }

  // Step 5: Draw projector badges
  const projectors = derived.blend.zones.projectors || [];
  for (let i = 0; i < projectors.length; i++) {
    const p = projectors[i];
    
    // Position badge near top of projector area
    const badgeY = p.y + Math.min(p.height * 0.18, 175);
    const centerX = p.x + p.width / 2;
    
    drawProjectorBadge(centerX, badgeY, p.label, i, p);
  }
}
