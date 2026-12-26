import styles from "./fan.module.css";

interface FanNavigationProps {
  physicalCount: number;
  entryCount: number;
  capacity: number;
  first: number;
  visibleEnd: number;
  offerIndex: number;
  sweeping: boolean;
  showSummary: boolean;
  navigationBottom: number;
  useCompactBottomVar: boolean;
  onMoveTo: (index: number, requestedStart?: number, focusCard?: boolean) => void;
}

export function FanNavigation({
  physicalCount,
  entryCount,
  capacity,
  first,
  visibleEnd,
  offerIndex,
  sweeping,
  showSummary,
  navigationBottom,
  useCompactBottomVar,
  onMoveTo,
}: FanNavigationProps) {
  const paged = capacity > 0 && entryCount > capacity;
  return (
    <div
      className={styles.navigation}
      style={{ bottom: useCompactBottomVar ? `var(--fan-page-bottom, ${navigationBottom}px)` : navigationBottom }}
      data-fan-occluder
      data-fan-compact={!showSummary || undefined}
      data-fan-navigation={sweeping ? "summary" : paged ? "pages" : offerIndex >= 0 ? "offers" : "summary"}
    >
      <div aria-hidden="true" className={showSummary ? undefined : styles.screenReaderOnly}>
        {physicalCount} in hand{offerIndex >= 0 && ` + ${entryCount - offerIndex} offers`}
      </div>
      <span role="status" aria-atomic="true" className={styles.screenReaderOnly}>
        {physicalCount} {physicalCount === 1 ? "card" : "cards"} in hand{offerIndex >= 0 && `, ${entryCount - offerIndex} offers`}.
        {paged && ` Showing ${first + 1} through ${visibleEnd} of ${entryCount}.`}
      </span>
      {!sweeping && paged && (
        <div className={styles.sectors}>
          <button
            type="button"
            aria-label="Earlier fan"
            disabled={first === 0}
            onClick={event => onMoveTo(first - capacity, first - capacity, event.detail === 0)}
          >
            ←
          </button>
          <span aria-hidden="true">{first + 1}–{visibleEnd} / {entryCount}</span>
          <button
            type="button"
            aria-label="Later fan"
            disabled={visibleEnd === entryCount}
            onClick={event => onMoveTo(visibleEnd, visibleEnd, event.detail === 0)}
          >
            →
          </button>
          {offerIndex >= 0 && <button type="button" onClick={() => onMoveTo(offerIndex, offerIndex)}>Jump to offers</button>}
        </div>
      )}
    </div>
  );
}
