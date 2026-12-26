import type { layoutFan } from "./fanLayout";

export type FanBounds = Parameters<typeof layoutFan>[0];

export function measureFanBounds(field: HTMLElement, showSummary: boolean): FanBounds {
  const referenceHeight = field.ownerDocument.defaultView?.innerHeight ?? field.clientHeight;
  const width = field.clientWidth;
  const height = field.clientHeight;
  const viewportWidth = field.ownerDocument.defaultView?.innerWidth;
  const compact = !showSummary && field.closest<HTMLElement>("[data-compact-table]");
  const pair = compact && compact.hasAttribute("data-player-pair");
  const pageWidth = pair ? Math.min(width * 0.36, 104) : undefined;
  const liftInset = compact && !pair
    ? Math.min(height * 0.35, (parseFloat(compact.style.getPropertyValue("--compact-reserve")) || 0) + 10)
    : undefined;
  const preferredCenter = showSummary || viewportWidth === undefined
    ? undefined
    : viewportWidth / 2 - field.getBoundingClientRect().left;
  const maximumSlots = compact ? 7 : undefined;
  const local = field.closest("#meridian-battlefield")?.querySelector("[data-local-seat] [data-zone-well='gy']");
  const extent = (local?.getBoundingClientRect().right ?? 0) - field.getBoundingClientRect().left;
  const screen = field.closest("#meridian-battlefield")?.getBoundingClientRect();
  const inset = field.getBoundingClientRect().left - (screen?.left ?? 0);
  const reserved = (screen?.width ?? width) * 0.166 - inset;
  const leftInset = !showSummary && (screen?.width ?? width) > 700
    ? Math.max(4, Math.min(width * 0.29, Math.max(reserved, extent + 8)))
    : 3;
  return { width, height, referenceHeight, preferredCenter, maximumSlots, pageWidth, liftInset, leftInset };
}

export function fanBoundsEqual(a: FanBounds, b: FanBounds): boolean {
  return a.leftInset === b.leftInset
    && a.width === b.width
    && a.height === b.height
    && a.referenceHeight === b.referenceHeight
    && a.preferredCenter === b.preferredCenter
    && a.maximumSlots === b.maximumSlots
    && a.pageWidth === b.pageWidth
    && a.liftInset === b.liftInset;
}
