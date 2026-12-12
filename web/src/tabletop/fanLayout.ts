export type FanBounds = Readonly<{
  width: number;
  height: number;
  referenceHeight: number;
  bottomInset?: number;
  leftInset?: number;
  rightInset?: number;
  preferredCenter?: number;
  maximumSlots?: number;
}>;

type Point = Readonly<{ x: number; y: number }>;

export type FanSlot = Readonly<{
  index: number;
  x: number;
  top: number;
  angle: number;
  hitLeft: number;
  hitRight: number;
  hitTop: number;
  liftX: number;
  liftTop: number;
  liftScale: number;
}>;

const clamp = (value: number, minimum: number, maximum: number) =>
  Math.min(Math.max(value, minimum), Math.max(minimum, maximum));

export function layoutFan(bounds: FanBounds, total: number, cursor: number, start: number) {
  const left = bounds.leftInset ?? 0;
  const width = Math.max(0, bounds.width - left - (bounds.rightInset ?? 0));
  const bottom = Math.max(0, bounds.height - (bounds.bottomInset ?? 0));
  const narrow = width < 600;
  const height = Math.min(narrow ? 158 : bounds.referenceHeight > 1200 ? 300 : 282, bounds.referenceHeight * 0.279, bottom * 0.58, width * 0.58);
  const cardWidth = height * 0.715;
  const span = Math.max(0, (narrow ? 0.94 : 0.71) * width - cardWidth - (narrow ? 16 : 40));
  const capacity = Math.min(total, Math.max(1, 1 + Math.floor(span / (narrow ? 36 : 48))), narrow ? 7 : total,
    bounds.maximumSlots ?? total);
  const pitch = Math.min(cardWidth * 0.56, span / Math.max(1, capacity - 1));
  const lastStart = Math.max(0, total - capacity);
  const active = clamp(cursor, 0, total - 1);
  const first = clamp(start, Math.max(0, active - capacity + 1), Math.min(active, lastStart));
  const scale = Math.min(1.68, Math.max(0, width - 24) / cardWidth, Math.max(0, bottom - 44) / height);
  const liftedTop = bottom - 24 - height * scale;
  const restingHalfWidth = cardWidth / 2 + height * .44 * Math.sin(14 * Math.PI / 180) + pitch * Math.max(0, capacity - 1) / 2;
  const center = bounds.preferredCenter === undefined ? left + width * (narrow ? 0.5 : 0.525)
    : clamp(bounds.preferredCenter, left + restingHalfWidth, left + width - restingHalfWidth);
  const slots: FanSlot[] = [];

  if (cardWidth > 0) {
    for (let offset = 0; offset < capacity; offset++) {
      const u = offset - (capacity - 1) / 2;
      const t = u / Math.max(3, (capacity - 1) / 2);
      const x = center + pitch * u;
      const angle = 14 * t;
      const top = bottom - height * (0.27 - 0.065 * t * t);
      const corner = cardWidth / 2 + height * 0.44 * Math.sin(Math.abs(angle) * Math.PI / 180);
      const hitLeft = Math.max(left, x - (offset === 0 ? corner : pitch / 2));
      const hitRight = Math.min(left + width, x + (offset === capacity - 1 ? corner : pitch / 2));
      const liftX = clamp(x, left + 12 + cardWidth * scale / 2, left + width - 12 - cardWidth * scale / 2);
      slots.push({
        index: first + offset, x, top, angle, hitLeft, hitRight, hitTop: top - 8,
        liftX, liftTop: liftedTop, liftScale: scale,
      });
    }
  }

  return { slots, first, capacity, bottom, height, width: cardWidth, engagedRise: Math.min(36, height * 0.13) };
}

export function pickFanSlot(layout: ReturnType<typeof layoutFan>, point: Point, previousIndex: number | undefined) {
  const { x, y } = point;
  if (y > layout.bottom) return undefined;

  const previous = layout.slots.find(slot => slot.index === previousIndex);
  if (previous && y >= previous.hitTop && x >= previous.hitLeft - 4 && x < previous.hitRight + 4) {
    return previous.index;
  }

  const slot = layout.slots.find(candidate => y >= candidate.hitTop && x >= candidate.hitLeft && x < candidate.hitRight);
  if (slot) return slot.index;

  if (previous && y < previous.hitTop && y >= previous.liftTop - 12) {
    const liftedHalfWidth = layout.width * previous.liftScale / 2;
    const left = Math.min(previous.liftX - liftedHalfWidth, previous.hitLeft);
    const right = Math.max(previous.liftX + liftedHalfWidth, previous.hitRight);
    if (x >= left && x <= right) return previous.index;
  }
  return undefined;
}
