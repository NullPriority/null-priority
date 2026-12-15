export type PreviewBounds = Readonly<{ left: number; top: number; right: number; bottom: number }>;

const clearance = 10;
const minimumWidth = 180;
const minimumHeight = 160;

export function intersectPreviewBounds(area: PreviewBounds, other: PreviewBounds): PreviewBounds {
  return {
    left: Math.max(area.left, other.left),
    top: Math.max(area.top, other.top),
    right: Math.min(area.right, other.right),
    bottom: Math.min(area.bottom, other.bottom),
  };
}

function clearOf(area: PreviewBounds, obstacle: PreviewBounds): PreviewBounds[] {
  const blocked = intersectPreviewBounds(area, {
    left: obstacle.left - clearance,
    right: obstacle.right + clearance,
    top: obstacle.top - clearance,
    bottom: obstacle.bottom + clearance,
  });
  if (blocked.right <= blocked.left || blocked.bottom <= blocked.top) return [area];
  // Keep full-width and full-height alternatives around the obstruction.
  return [
    { ...area, left: blocked.right },
    { ...area, right: blocked.left },
    { ...area, top: blocked.bottom },
    { ...area, bottom: blocked.top },
  ].filter(room => room.right - room.left >= minimumWidth && room.bottom - room.top >= minimumHeight);
}

function clamp(value: number, minimum: number, maximum: number) {
  return Math.max(minimum, Math.min(maximum, value));
}

export type InspectionPreviewPosition = Readonly<{ left: number; top: number; width: number; maxHeight: number }>;

export function placeInspectionPreview(area: PreviewBounds, anchor: PreviewBounds,
  exclusions: readonly PreviewBounds[], preferredWidth: number, contentHeight: number,
  point?: { x: number; y: number }): InspectionPreviewPosition | undefined {
  let best: { position: InspectionPreviewPosition; beside: boolean; usableArea: number; distance: number } | undefined;
  const rooms = exclusions.reduce((available, obstacle) => available.flatMap(room => clearOf(room, obstacle)),
    clearOf(area, anchor));
  for (const room of rooms) {
    const width = Math.min(preferredWidth, room.right - room.left);
    const maxHeight = room.bottom - room.top;
    if (width < minimumWidth || maxHeight < minimumHeight) continue;
    const preferredLeft = room.right <= anchor.left
      ? (point?.x ?? anchor.left) - width - clearance
      : (point?.x ?? anchor.right) + clearance;
    const left = clamp(preferredLeft, room.left, room.right - width);
    const top = clamp((point?.y ?? anchor.top) - clearance, room.top, room.bottom - Math.min(contentHeight, maxHeight));
    // Prefer a room with enough space for the print and text. Break close
    // ties in favor of the target so width and position stay stable on resize.
    const usableArea = width * Math.min(maxHeight, 540);
    const distance = Math.max(anchor.left - (left + width), left - anchor.right, 0)
      + Math.max(anchor.top - (top + Math.min(contentHeight, maxHeight)), top - anchor.bottom, 0);
    const beside = (room.left >= anchor.right || room.right <= anchor.left)
      && width >= Math.min(preferredWidth, 450) && maxHeight >= 315;
    if (!best || (beside && !best.beside) || (beside === best.beside
      && (usableArea > best.usableArea || (usableArea === best.usableArea && distance < best.distance)))) {
      best = { position: { left, top, width, maxHeight }, beside, usableArea, distance };
    }
  }
  return best?.position;
}
