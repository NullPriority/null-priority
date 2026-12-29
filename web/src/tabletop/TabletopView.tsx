import { useCallback, useContext, useLayoutEffect, useRef, type CSSProperties } from "react";
import { asRecord, CardArtworkThumbnail, cardName } from "../CardSurface";
import { ManaText } from "../ManaText";
import type { ProjectedView } from "../protocol";
import type { TableEpoch } from "../table/session/tablePort";
import { InspectionContext } from "../table/inspection/InspectionProvider";
import { Fan } from "./Fan";
import { MeridianOfferRail, offerGroups } from "./MeridianOfferRail";
import type { HandFanEntry } from "./selectHandFan";
import styles from "./tabletop.module.css";

export interface TabletopHandProps {
  entries: readonly HandFanEntry[];
  count: number;
  seat: string;
  selectedRef: string;
  selectedCards?: readonly string[];
  epoch: TableEpoch;
  view: Pick<ProjectedView, "tokenArt">;
  highlightPlayable?: boolean;
  reducedMotion?: boolean;
  shortcutsEnabled?: boolean;
  immediateSelection?: boolean;
  onActivate: (ref: string, epoch: TableEpoch) => void;
  onDrop: (ref: string, epoch: TableEpoch, x: number, y: number) => boolean;
}

export default function TabletopHand({ entries, count, seat, selectedRef, selectedCards, epoch, view, highlightPlayable, reducedMotion, shortcutsEnabled, immediateSelection, onActivate, onDrop }: TabletopHandProps) {
  const inspection = useContext(InspectionContext);
  const handHover = useRef<symbol | undefined>(undefined);
  const offerHover = useRef<{ anchor: HTMLButtonElement; token: symbol } | undefined>(undefined);
  const inspectHand = useCallback((entry: HandFanEntry | null, anchor?: HTMLButtonElement) => {
    if (handHover.current) inspection?.end(handHover.current);
    handHover.current = entry && anchor ? inspection?.begin(entry.id, "hand", anchor) : undefined;
  }, [inspection]);
  const inspectOffer = useCallback((entry: HandFanEntry | null, anchor: HTMLButtonElement) => {
    const previous = offerHover.current;
    if (!entry && previous?.anchor !== anchor) return;
    if (previous) inspection?.end(previous.token);
    const token = entry ? inspection?.begin(entry.id, "offer", anchor) : undefined;
    offerHover.current = token ? { anchor, token } : undefined;
  }, [inspection]);
  useLayoutEffect(() => () => {
    if (handHover.current) inspection?.end(handHover.current);
    if (offerHover.current) inspection?.end(offerHover.current.token);
    handHover.current = undefined;
    offerHover.current = undefined;
  }, [inspection]);
  const activate = useCallback((entry: HandFanEntry) => onActivate(entry.id, epoch), [epoch, onActivate]);
  const drop = useCallback((entry: HandFanEntry, { x, y }: Readonly<{ x: number; y: number }>) =>
    onDrop(entry.id, epoch, x, y), [epoch, onDrop]);
  const cards = entries.filter(entry => !entry.zone);
  const anchor = useRef<HTMLDivElement>(null);
  const alignCommand = useCallback((width: number) => {
    anchor.current?.style.setProperty("--to-hand", width + "px");
  }, []);
  const commandEntries = entries.filter(entry => entry.zone === "cmd");
  const zoneEntries = entries.filter(entry => entry.zone && entry.zone !== "cmd");
  const command = offerGroups(commandEntries, seat);
  const zones = offerGroups(zoneEntries, seat);
  const visibleWidth = (groups: typeof command) => groups.reduce((sum, group) => sum + (group.entries.length + 1) / 2, 0);
  const rail = { view, enabled: Boolean(highlightPlayable), selectedRef, onActivate: activate, onInspect: inspectOffer,
    onDrop: (entry: HandFanEntry, x: number, y: number) => drop(entry, { x, y }) };
  return <div ref={anchor} id="meridian-hand" tabIndex={-1} role="group" aria-label="Your hand"
    className={styles.anchor} data-testid="tabletop-hand" data-hand-count={count} data-motion-off={reducedMotion || undefined}
    data-command-offers={Boolean(command.length) || undefined} data-zone-offers={Boolean(zones.length) || undefined}
    style={{ "--zone-card-count": visibleWidth(zones), "--commander-card-count": visibleWidth(command) } as CSSProperties}>
    <div className={styles.hand}>
      <Fan key={JSON.stringify([epoch.game, epoch.principal, epoch.timeline, seat])}
      leadingSpace={command.length ? alignCommand : undefined} railLayout={visibleWidth(command) + "/" + visibleWidth(zones)}
      reorderable shortcutsEnabled={shortcutsEnabled} immediateSelection={immediateSelection} reducedMotion={reducedMotion} entries={cards} physicalCount={count} selectedCards={selectedCards} selectedId={selectedCards ? undefined : selectedRef} highlightPlayable={highlightPlayable} showSummary={false}
      epoch={JSON.stringify(epoch)} onInspect={inspectHand} onActivate={activate} onDrop={drop}
      renderFace={entry => <span className={styles.portrait}>
        <span className={styles.fallback}>
          <strong>{cardName(entry.card)}</strong>
          <span>{String(asRecord(entry.card).t ?? "")}</span>
          {entry.costs.length === 1 && <ManaText text={entry.costs[0]} />}
        </span>
        <CardArtworkThumbnail handPrint value={entry.card} view={view} size="png" previewWidth={976} className={styles.image} />
      </span>} />
    </div>
    <MeridianOfferRail key={JSON.stringify(["command", epoch.game, epoch.principal, epoch.timeline])} groups={command} command {...rail} />
    <MeridianOfferRail key={JSON.stringify(["outside", epoch.game, epoch.principal, epoch.timeline])} groups={zones} {...rail} />
  </div>;
}
