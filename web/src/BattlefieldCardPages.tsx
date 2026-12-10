import { type CSSProperties, type ReactNode, useLayoutEffect, useRef, useState } from "react";
import { CardPageControls } from "./CardPages";

const CARD_RATIO = 63 / 88;
const CAPTION_HEIGHT = 24;
const SLOT_PADDING = 4;
const MIN_SLOT_WIDTH = 54;
const ATTACHMENT_GAP = 6;
const MIN_CARD_HEIGHT = 58;
const CARD_GAP = 4;
const SECTION_GAP = 12;
const LANE_HEADING_HEIGHT = 18;
const MIN_LANDS_TRACK_HEIGHT = 52;

type Footprint = { tapped: boolean; attached: boolean };
type Packing = { height: number; rail: number; starts: number[]; count: number };
type SharedLane = { id: string; label: string; count: number; attachments: number; preferredHeight: number };
export type SharedLanePacking = { height: number; rail: number; width: number; rows: number[]; blockSize: number };

export function sharedBattlefieldPacking(lanes: SharedLane[], width: number, height: number, hasLands: boolean) {
  const usableHeight = height - CARD_GAP;
  const landHeight = Math.max(usableHeight / 2.65, Math.min(MIN_LANDS_TRACK_HEIGHT, height / 2));
  const laneHeight = Math.floor(hasLands ? usableHeight - landHeight : height) - LANE_HEADING_HEIGHT;
  const preferred = Math.max(...lanes.map((lane) => lane.preferredHeight));
  const attachmentWidth = 42;

  function planAt(baseHeight: number, allowSecondRow: boolean) {
    const sections = new Map<string, SharedLanePacking>();
    let used = SECTION_GAP * (lanes.length - 1);
    for (const lane of lanes) {
      const cardHeight = Math.max(1, Math.floor(baseHeight * lane.preferredHeight / preferred));
      const rowHeight = cardHeight + CAPTION_HEIGHT;
      if (rowHeight > laneHeight) return;
      // Reserve landscape width and portrait height. The actual card uses only the space it needs.
      const split = allowSecondRow && lane.count > 1 && 2 * rowHeight + CARD_GAP <= laneHeight;
      const columns = split ? Math.ceil(lane.count / 2) : lane.count;
      const rowWidth = columns * (Math.max(MIN_SLOT_WIDTH, cardHeight) + SLOT_PADDING + CARD_GAP) - CARD_GAP
        + Math.min(columns, lane.attachments) * (attachmentWidth + ATTACHMENT_GAP);
      const sectionWidth = Math.max(lane.label.length * 7 + 18, rowWidth + 2);
      used += sectionWidth;
      if (used > width) return;
      sections.set(lane.id, {
        height: cardHeight, rail: attachmentWidth, width: sectionWidth, rows: split ? [0, columns] : [0],
        blockSize: LANE_HEADING_HEIGHT + (split ? 2 * rowHeight + CARD_GAP : rowHeight),
      });
    }
    return sections;
  }

  let bestHeight = 0;
  let best: Map<string, SharedLanePacking> | undefined;
  for (const allowSecondRow of [false, true]) {
    let low = Math.max(MIN_CARD_HEIGHT, bestHeight + 1);
    let high = Math.min(Math.floor(preferred), laneHeight - CAPTION_HEIGHT);
    while (low <= high) {
      const middle = Math.floor((low + high) / 2);
      const plan = planAt(middle, allowSecondRow);
      if (plan) {
        best = plan;
        bestHeight = middle;
        low = middle + 1;
      } else high = middle - 1;
    }
  }
  return best;
}

function pack(footprints: Footprint[], width: number, height: number, cardHeight: number, rail: number, xGap: number, yGap: number,
  reserveTapWidth: boolean) {
  const starts = [0];
  let rowWidth = 0;
  let rowHeight = 0;
  let usedHeight = 0;
  for (const [index, card] of footprints.entries()) {
    const cardWidth = Math.max(MIN_SLOT_WIDTH, Math.ceil(cardHeight * (card.tapped || reserveTapWidth ? 1 : CARD_RATIO))) + SLOT_PADDING
      + (card.attached ? rail + ATTACHMENT_GAP : 0);
    const tileHeight = Math.ceil(cardHeight * (card.tapped ? CARD_RATIO : 1)) + CAPTION_HEIGHT;
    if (rowWidth && rowWidth + xGap + cardWidth > width) {
      usedHeight += rowHeight + yGap;
      rowWidth = 0;
      rowHeight = 0;
    }
    if (index > starts.at(-1)! && usedHeight + Math.max(rowHeight, tileHeight) > height) {
      starts.push(index);
      usedHeight = 0;
      rowWidth = 0;
      rowHeight = 0;
    }
    rowWidth += (rowWidth ? xGap : 0) + cardWidth;
    rowHeight = Math.max(rowHeight, tileHeight);
  }
  return starts;
}

function choosePacking(footprints: Footprint[], width: number, height: number, preferred: number, xGap: number, yGap: number,
  reserveTapWidth: boolean): Packing {
  const rail = Math.round(Math.max(24, Math.min(52, width * .12)));
  const widthLimit = footprints.reduce((limit, card) => Math.min(limit,
    (width - SLOT_PADDING - (card.attached ? rail + ATTACHMENT_GAP : 0)) / (card.tapped || reserveTapWidth ? 1 : CARD_RATIO)), Infinity);
  const maxHeight = Math.max(1, Math.floor(Math.min(preferred, height - CAPTION_HEIGHT, widthLimit)));
  let low = Math.min(MIN_CARD_HEIGHT, maxHeight);
  let high = maxHeight;
  const startsAt = (size: number) => pack(footprints, width, height, size, rail, xGap, yGap, reserveTapWidth);
  const targetPages = startsAt(low).length;
  while (low < high) {
    const middle = Math.ceil((low + high) / 2);
    if (startsAt(middle).length <= targetPages) low = middle;
    else high = middle - 1;
  }
  return { height: low, rail, starts: startsAt(low), count: footprints.length };
}

export function BattlefieldCardPages<T>({ items, footprints, label, heading, className, trackClassName, style,
  focusKey, preferredHeight, reserved, reserveTapWidth = false, render }: {
  items: T[];
  footprints: Footprint[];
  label: string;
  heading: ReactNode;
  className: string;
  trackClassName: string;
  style: CSSProperties;
  focusKey: string;
  preferredHeight: number;
  reserved?: SharedLanePacking;
  reserveTapWidth?: boolean;
  render: (item: T, index: number) => ReactNode;
}) {
  const track = useRef<HTMLDivElement>(null);
  const geometryKey = footprints.map(({ tapped, attached }) => Number(tapped && !reserveTapWidth) + 2 * Number(attached)).join("");
  const [packing, setPacking] = useState<Packing>({ height: MIN_CARD_HEIGHT, rail: 36, starts: [0], count: 1 });
  const [position, setPosition] = useState({ key: "", first: 0 });
  const first = position.key === focusKey ? Math.min(position.first, items.length - 1) : 0;
  const nextPage = packing.starts.findIndex((start) => start > first);
  const page = nextPage < 0 ? packing.starts.length - 1 : Math.max(0, nextPage - 1);
  const start = packing.starts[page] ?? 0;
  const end = Math.min(packing.starts[page + 1] ?? packing.count, items.length);
  useLayoutEffect(() => {
    if (reserved) return;
    const viewport = track.current;
    const window = viewport?.ownerDocument.defaultView;
    if (!viewport || !window) return;
    const shapes = [...geometryKey].map((code) => ({ tapped: Boolean(Number(code) & 1), attached: Number(code) >= 2 }));
    let frame = 0;
    function update() {
      if (!viewport || !window) return;
      frame = 0;
      if (!viewport.clientWidth || !viewport.clientHeight) return;
      const css = window.getComputedStyle(viewport);
      const number = (value: string) => Number.parseFloat(value) || 0;
      const width = viewport.clientWidth - number(css.paddingLeft) - number(css.paddingRight);
      const height = viewport.clientHeight - number(css.paddingTop) - number(css.paddingBottom);
      const next = choosePacking(shapes, width, height, preferredHeight, number(css.columnGap), number(css.rowGap), reserveTapWidth);
      setPacking((previous) => previous.height === next.height && previous.rail === next.rail
        && previous.count === next.count && previous.starts.join(",") === next.starts.join(",") ? previous : next);
    }
    const observer = new ResizeObserver(() => {
      if (!frame) frame = window.requestAnimationFrame(update);
    });
    observer.observe(viewport);
    update();
    return () => { window.cancelAnimationFrame(frame); observer.disconnect(); };
  }, [geometryKey, preferredHeight, reserved, reserveTapWidth]);

  return <div className={`card-pages ${className}`} role="group" aria-label={label} style={style}>
    <div className="card-page-heading">
      {heading}
      {!reserved && <CardPageControls label={label} page={page} pages={packing.starts.length}
        onPage={(next) => setPosition({ key: focusKey, first: packing.starts[next] })} />}
    </div>
    <div ref={track} className={`card-page-track card-page-grid ${trackClassName}`} data-packed-battlefield="true"
      data-reserved-battlefield={reserved ? "true" : undefined}
      style={{ "--packed-card-height": (reserved ?? packing).height + "px", "--packed-attachment-width": (reserved ?? packing).rail + "px" } as CSSProperties}>
      {reserved ? reserved.rows.map((from, row) => from < items.length && <div className="battlefield-packed-line" key={from}>
        {items.slice(from, reserved.rows[row + 1]).map((item, index) => render(item, from + index))}
      </div>) : items.slice(start, end).map((item, index) => render(item, start + index))}
    </div>
  </div>;
}
