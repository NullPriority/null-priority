import { type CSSProperties, type ReactNode, useLayoutEffect, useRef, useState } from "react";
import { useArtworkPreload } from "./cardArtworkPreload";
import { choiceArtworkHeight } from "./tabletop/choiceCardCapacity";

type PageLayout = "row" | "column" | "grid";

function fits(space: number, size: number, gap: number): number {
  return size > 0 ? Math.max(1, Math.floor((space + gap + 0.5) / (size + gap))) : 1;
}

function useCardPages(count: number, layout: PageLayout, focusKey: string, portraitGrid: boolean, scrollAll: boolean) {
  const track = useRef<HTMLDivElement>(null);
  const [position, setPosition] = useState({ key: "", first: 0 });
  const first = position.key === focusKey ? position.first : 0;
  const [measurement, setMeasurement] = useState({ capacity: 1, cardWidth: 0 });
  const { capacity, cardWidth } = measurement;
  const page = Math.floor(Math.min(first, Math.max(0, count - 1)) / capacity);
  const pages = Math.max(1, Math.ceil(count / capacity));
  const start = page * capacity;

  useLayoutEffect(() => {
    const viewport = track.current;
    if (!viewport || scrollAll) return;
    const window = viewport.ownerDocument.defaultView!;
    let observedTile: HTMLElement | null = null;
    let frame = 0;

    const measure = () => {
      frame = 0;
      const tile = viewport.firstElementChild as HTMLElement | null;
      if (!portraitGrid && !tile) return;
      if (tile && tile !== observedTile) {
        if (observedTile) observer.unobserve(observedTile);
        observer.observe(tile);
        observedTile = tile;
      }
      if (!viewport.clientWidth || !viewport.clientHeight) return;
      const style = window.getComputedStyle(viewport);
      const horizontal = viewport.clientWidth - (parseFloat(style.paddingLeft) || 0) - (parseFloat(style.paddingRight) || 0);
      const vertical = viewport.clientHeight - (parseFloat(style.paddingTop) || 0) - (parseFloat(style.paddingBottom) || 0);
      const gap = parseFloat(style.columnGap) || 0;
      const rowGap = parseFloat(style.rowGap) || 0;
      if (portraitGrid) {
        // Custom properties retain their CSS units. Convert the responsive
        // rem values to the same pixels used by the measured card track.
        const galleryWidth = (property: string, fallback: number) => {
          const value = style.getPropertyValue(property).trim();
          const numeric = Number.parseFloat(value);
          if (value.endsWith("rem")) {
            const doc = viewport.ownerDocument;
            const root = doc.defaultView!.getComputedStyle(doc.documentElement);
            return numeric * Number.parseFloat(root.fontSize) || fallback;
          }
          return numeric || fallback;
        };
        const base = galleryWidth("--zone-gallery-min-width", 100);
        const max = galleryWidth("--zone-gallery-max-width", 166);
        const scale = Number.parseFloat(style.getPropertyValue("--zone-card-scale")) || 1;
        const limit = (value: number) => Math.max(1, Math.min(Math.floor(horizontal), Math.round(value * scale)));
        const capacityAt = (width: number) => fits(horizontal, width, gap) * fits(vertical, Math.ceil(width * 88 / 63), rowGap);
        let smallest = limit(base);
        let largest = limit(max);
        const targetPages = Math.ceil(count / capacityAt(smallest));
        while (smallest < largest) {
          const middle = Math.ceil((smallest + largest) / 2);
          if (Math.ceil(count / capacityAt(middle)) <= targetPages) smallest = middle;
          else largest = middle - 1;
        }
        const next = { cardWidth: smallest, capacity: capacityAt(smallest) };
        setMeasurement((previous) => previous.cardWidth === next.cardWidth && previous.capacity === next.capacity ? previous : next);
        return;
      }
      const { width, height } = tile!.getBoundingClientRect();
      const columns = layout === "column" ? 1 : fits(horizontal, width, gap);
      const rows = layout === "row" ? 1 : fits(vertical, height, rowGap);
      setMeasurement((previous) => previous.capacity === columns * rows ? previous : { capacity: columns * rows, cardWidth: 0 });
    };

    function scheduleMeasure() {
      if (!frame) frame = window.requestAnimationFrame(measure);
    }
    const observer = new ResizeObserver(scheduleMeasure);
    const cardsChanged = new MutationObserver(scheduleMeasure);
    observer.observe(viewport);
    cardsChanged.observe(viewport, { childList: true });
    measure();
    return () => {
      window.cancelAnimationFrame(frame);
      observer.disconnect();
      cardsChanged.disconnect();
    };
  }, [count, layout, portraitGrid, scrollAll, start]);

  return { track, page, pages, start, end: start + capacity, cardWidth,
    goTo: (next: number) => setPosition({ key: focusKey, first: next * capacity }) };
}

export function CardPageControls({ label, page, pages, onPage }: {
  label: string;
  page: number;
  pages: number;
  onPage: (next: number) => void;
}) {
  if (pages <= 1) return null;
  return <div className="card-page-controls" aria-label={`${label} pages`}>
    <button type="button" className="link-button" aria-label={`Previous ${label} page`}
      aria-disabled={page === 0} onClick={() => { if (page > 0) onPage(page - 1); }}>‹</button>
    <span aria-live="polite">{page + 1}/{pages}</span>
    <button type="button" className="link-button" aria-label={`Next ${label} page`}
      aria-disabled={page === pages - 1} onClick={() => { if (page < pages - 1) onPage(page + 1); }}>›</button>
  </div>;
}

export function CardPages<T>({ items, label, layout = "row", className, trackClassName, style, testId, heading, focusKey = "", artwork,
  portraitGrid = false, scrollAll = false, render }: {
  items: readonly T[];
  label: string;
  layout?: PageLayout;
  className?: string;
  trackClassName?: string;
  style?: CSSProperties;
  testId?: string;
  heading?: ReactNode;
  focusKey?: string;
  artwork?: (item: T) => string | undefined;
  portraitGrid?: boolean;
  scrollAll?: boolean;
  render: (item: T, index: number) => ReactNode;
}) {
  const pageState = useCardPages(items.length, layout, focusKey, portraitGrid, scrollAll);
  const { track, page, pages, start, end, cardWidth, goTo } = scrollAll
    ? { ...pageState, page: 0, pages: 1, start: 0, end: items.length, cardWidth: 0 } : pageState;
  useLayoutEffect(() => { if (scrollAll && track.current) track.current.scrollTop = 0; }, [focusKey, scrollAll, track]);
  useLayoutEffect(() => {
    const viewport = track.current;
    if (!scrollAll || layout !== "grid" || !viewport) return;
    const measure = () => {
      if (!viewport.clientWidth || !viewport.clientHeight) return;
      const style = getComputedStyle(viewport);
      const horizontal = viewport.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
      const vertical = viewport.clientHeight - parseFloat(style.paddingTop) - parseFloat(style.paddingBottom);
      const fit = choiceArtworkHeight(items.length, horizontal, vertical, parseFloat(style.columnGap) || 0, parseFloat(style.rowGap) || 0);
      viewport.style.setProperty("--fitted-choice-height", fit + "px");
    };
    const resize = new ResizeObserver(measure);
    resize.observe(viewport);
    measure();
    return () => {
      resize.disconnect();
      viewport.style.removeProperty("--fitted-choice-height");
    };
  }, [scrollAll, layout, track, items.length]);
  const ahead = Math.min(12, Math.max(1, end - start));
  useArtworkPreload(artwork ? [...items.slice(end, end + ahead), ...items.slice(Math.max(0, start - ahead), start)].map(artwork) : [], "nearby");
  return <div className={["card-pages", className].filter(Boolean).join(" ")} role="group" aria-label={label} style={style}>
    {(heading || pages > 1 || portraitGrid) && <div className="card-page-heading">
      {heading}
      <CardPageControls label={label} page={page} pages={pages} onPage={goTo} />
    </div>}
    <div ref={track} data-scroll-all={scrollAll || undefined} className={["card-page-track", `card-page-${layout}`, trackClassName].filter(Boolean).join(" ")}
      style={cardWidth ? { "--portrait-card-width": `${cardWidth}px` } as CSSProperties : undefined}
      data-testid={testId}>
      {items.slice(start, end).map((item, index) => render(item, start + index))}
    </div>
  </div>;
}
