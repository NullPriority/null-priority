import { useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode } from "react";
import {
  groupBattlefieldLands, laneLabels, layoutBattlefieldLane, type BattlefieldItem, type BattlefieldLaneKind,
} from "./battlefieldLayout";
import styles from "./battlefieldLanes.module.css";

interface LanesProps<Entry extends BattlefieldItem> {
  lanes: Readonly<Record<BattlefieldLaneKind, readonly Entry[]>>;
  local?: boolean;
  render: (item: Entry) => ReactNode;
}

const upperKinds = ["creatures", "support", "planeswalkers"] as const;
const localWeights = { creatures: "1.2fr", support: "1.18fr", planeswalkers: "0.72fr" };

function Lane<Entry extends BattlefieldItem>({ kind, items, local, render }: {
  kind: BattlefieldLaneKind;
  items: readonly Entry[];
  local: boolean;
  render: (item: Entry) => ReactNode;
}) {
  const track = useRef<HTMLDivElement>(null);
  const dialog = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ width: 0, height: 0, reference: 0 });
  const [firstMember, setFirstMember] = useState<string>();
  const [open, setOpen] = useState<{ id: string; launcher: HTMLButtonElement }>();
  const groups = useMemo(() => kind === "lands" ? groupBattlefieldLands(items) : items.map(item => [item]), [items, kind]);
  const faces = useMemo(() => groups.map(group => group[0]), [groups]);
  const pages = useMemo(() => layoutBattlefieldLane(faces, kind, size.width, size.height, local, size.reference || undefined),
    [faces, kind, size, local]);
  const previous = pages.findIndex(page => page.some(card => faces[card.index]?.id === firstMember));
  const page = Math.max(0, previous);
  const placements = pages[page];
  const label = laneLabels[kind];
  const expanded = open && groups.find(group => group[0].id === open.id && group.length > 1);
  const expandedLabel = expanded ? `${expanded.length} ${expanded[0].tapped ? "tapped" : "untapped"} lands` : "";

  useLayoutEffect(() => {
    const element = track.current;
    if (!element) return;
    const well = element.closest("[data-seat]")?.querySelector<HTMLElement>("[data-zone-well]");
    function measure() {
      if (!element) return;
      const width = element.clientWidth;
      const height = Math.max(0, element.clientHeight - 6);
      const reference = well?.offsetHeight ?? 0;
      setSize(old => old.width === width && old.height === height && old.reference === reference
        ? old : { width, height, reference });
    }
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    if (well) observer.observe(well);
    measure();
    return () => observer.disconnect();
  }, []);

  const showingStack = Boolean(expanded);
  useLayoutEffect(() => {
    if (!open || !showingStack || !dialog.current) return;
    const panel = dialog.current;
    if (!panel.matches(":popover-open")) panel.showPopover();
    panel.querySelector<HTMLElement>("button")?.focus();
  }, [open, showingStack]);

  function goTo(index: number) {
    const placement = pages[index]?.[0];
    if (placement) setFirstMember(faces[placement.index].id);
  }

  function close() {
    setOpen(undefined);
    open?.launcher.focus({ preventScroll: true });
  }

  return <section className={styles.lane} role="group" aria-label={label} data-lane={kind}>
    <header className={styles.heading}>
      <span title={label}>{local ? label : kind === "support" ? "Other" : kind === "planeswalkers" ? "Walkers" : label}</span>
      <span className={styles.total} aria-label={`${items.length} cards`}>{items.length}</span>
      {pages.length > 1 && <div className={styles.pager} aria-label={label + " pages"} data-fan-occluder>
        <button type="button" aria-label={`Previous ${label} page`} disabled={page === 0} onClick={() => goTo(page - 1)}>‹</button>
        <span aria-live="polite" aria-label={`${label} page ${page + 1} of ${pages.length}`}>{page + 1}/{pages.length}</span>
        <button type="button" aria-label={`Next ${label} page`} disabled={page + 1 >= pages.length} onClick={() => goTo(page + 1)}>›</button>
      </div>}
    </header>
    <div ref={track} className={styles.track} data-lane-track>
      {placements.map(({ index, x, y, width, height }) => {
        const group = groups[index];
        const item = group[0];
        const stacked = group.length > 1;
        return <div key={item.id} className={styles.slot} data-lane-card={item.id}
          data-tapped={item.tapped || undefined} data-land-stack-size={stacked ? group.length : undefined}
          style={{ left: x, top: y, width, height }}>
          {stacked && <span className={styles.stackEdges} aria-hidden="true" />}
          {render(item)}
          {stacked && <button type="button" className={styles.stackCount} aria-haspopup="dialog"
            aria-label={`Inspect ${group.length} ${item.tapped ? "tapped" : "untapped"} lands`}
            onClick={event => setOpen({ id: item.id, launcher: event.currentTarget })}>×{group.length}</button>}
        </div>;
      })}
    </div>
    {open && expanded && <div ref={dialog} className={styles.stackGallery} popover="auto"
      role="dialog" aria-label={expandedLabel} data-fan-occluder
      onToggle={event => { if (event.newState === "closed") close(); }}>
      <header><strong>{expandedLabel}</strong><button type="button" onClick={() => dialog.current?.hidePopover()}>Close</button></header>
      <ul>{expanded.map(item => <li key={item.id}>{render(item)}</li>)}</ul>
    </div>}
  </section>;
}

export function BattlefieldLanes<Entry extends BattlefieldItem>({ lanes, local = false, render }: LanesProps<Entry>) {
  const upper = upperKinds.filter(kind => lanes[kind].length);
  const showLands = lanes.lands.length > 0;
  if (!upper.length && !showLands) return null;
  const columns = upper.map(kind => `minmax(0, ${local ? localWeights[kind] : "1fr"})`).join(" ");
  return <div className={styles.bands} data-battlefield-lanes data-single-band={!upper.length || !showLands || undefined}
    data-land-only={!upper.length || undefined}>
    {upper.length > 0 && <div className={styles.upper} style={{ gridTemplateColumns: columns } as CSSProperties}>
      {upper.map(kind => <Lane key={kind} kind={kind} items={lanes[kind]} local={local} render={render} />)}
    </div>}
    {showLands && <Lane kind="lands" items={lanes.lands} local={local} render={render} />}
  </div>;
}
