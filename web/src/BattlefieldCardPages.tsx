import { type CSSProperties, type ReactNode, useLayoutEffect, useRef, useState } from "react";
import { CardPageControls } from "./CardPages";

const CARD_RATIO = 63 / 88;
const CAPTION_HEIGHT = 24;
const SLOT_PADDING = 4;
const MIN_SLOT_WIDTH = 54;
const ATTACHMENT_GAP = 6;
const MIN_CARD_HEIGHT = 58;

type Footprint = { tapped: boolean; attached: boolean };
type Packing = { height: number; rail: number; starts: number[]; count: number };

function pack(footprints: Footprint[], width: number, height: number, cardHeight: number, rail: number, xGap: number, yGap: number) {
  const starts = [0];
  let rowWidth = 0;
  let rowHeight = 0;
  let usedHeight = 0;
  for (const [index, card] of footprints.entries()) {
    const cardWidth = Math.max(MIN_SLOT_WIDTH, Math.ceil(cardHeight * (card.tapped ? 1 : CARD_RATIO))) + SLOT_PADDING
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

function choosePacking(footprints: Footprint[], width: number, height: number, preferred: number, xGap: number, yGap: number): Packing {
  const rail = Math.round(Math.max(24, Math.min(52, width * .12)));
  const widthLimit = footprints.reduce((limit, card) => Math.min(limit,
    (width - SLOT_PADDING - (card.attached ? rail + ATTACHMENT_GAP : 0)) / (card.tapped ? 1 : CARD_RATIO)), Infinity);
  const maxHeight = Math.max(1, Math.floor(Math.min(preferred, height - CAPTION_HEIGHT, widthLimit)));
  let low = Math.min(MIN_CARD_HEIGHT, maxHeight);
  let high = maxHeight;
  const startsAt = (size: number) => pack(footprints, width, height, size, rail, xGap, yGap);
  const targetPages = startsAt(low).length;
  while (low < high) {
    const middle = Math.ceil((low + high) / 2);
    if (startsAt(middle).length <= targetPages) low = middle;
    else high = middle - 1;
  }
  return { height: low, rail, starts: startsAt(low), count: footprints.length };
}

export function BattlefieldCardPages<T>({ items, footprints, label, heading, className, trackClassName, style,
  focusKey, preferredHeight, render }: {
  items: T[];
  footprints: Footprint[];
  label: string;
  heading: ReactNode;
  className: string;
  trackClassName: string;
  style: CSSProperties;
  focusKey: string;
  preferredHeight: number;
  render: (item: T, index: number) => ReactNode;
}) {
  const track = useRef<HTMLDivElement>(null);
  const geometryKey = footprints.map(({ tapped, attached }) => Number(tapped) + 2 * Number(attached)).join("");
  const [packing, setPacking] = useState<Packing>({ height: MIN_CARD_HEIGHT, rail: 36, starts: [0], count: 1 });
  const [position, setPosition] = useState({ key: "", first: 0 });
  const first = position.key === focusKey ? Math.min(position.first, items.length - 1) : 0;
  const nextPage = packing.starts.findIndex((start) => start > first);
  const page = nextPage < 0 ? packing.starts.length - 1 : Math.max(0, nextPage - 1);
  const start = packing.starts[page] ?? 0;
  const end = Math.min(packing.starts[page + 1] ?? packing.count, items.length);
  useLayoutEffect(() => {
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
      const next = choosePacking(shapes, width, height, preferredHeight, number(css.columnGap), number(css.rowGap));
      setPacking((previous) => previous.height === next.height && previous.rail === next.rail
        && previous.count === next.count && previous.starts.join(",") === next.starts.join(",") ? previous : next);
    }
    const observer = new ResizeObserver(() => {
      if (!frame) frame = window.requestAnimationFrame(update);
    });
    observer.observe(viewport);
    update();
    return () => { window.cancelAnimationFrame(frame); observer.disconnect(); };
  }, [geometryKey, preferredHeight]);

  return <div className={`card-pages ${className}`} role="group" aria-label={label} style={style}>
    <div className="card-page-heading">
      {heading}
      <CardPageControls label={label} page={page} pages={packing.starts.length}
        onPage={(next) => setPosition({ key: focusKey, first: packing.starts[next] })} />
    </div>
    <div ref={track} className={`card-page-track card-page-grid ${trackClassName}`} data-packed-battlefield="true"
      style={{ "--packed-card-height": packing.height + "px", "--packed-attachment-width": packing.rail + "px" } as CSSProperties}>
      {items.slice(start, end).map((item, index) => render(item, start + index))}
    </div>
  </div>;
}
