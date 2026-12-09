import { type CSSProperties, useLayoutEffect, useRef, useState } from "react";
import { MAX_HAND_PANEL_HEIGHT, MIN_HAND_PANEL_HEIGHT } from "./tablePreferences";
import { asRecord, CardTile, useCardArtworkWarmup } from "./CardSurface";
import { CardPages } from "./CardPages";
import type { JsonValue, LegalAction } from "./generated/protocol";
import type { HandZoneOffer } from "./handZoneOffers";
import type { ProjectedView } from "./protocol";
import type { TableObjectSelection } from "./PublicActionDraft";

function HandResizeHandle({ onResize }: { onResize: (height: number) => void }) {
  const drag = useRef<{ panel: HTMLElement; y: number; height: number } | null>(null);
  const heightProperty = "--hand-panel-height";
  function preview(panel: HTMLElement, height: number) {
    const bounded = Math.max(MIN_HAND_PANEL_HEIGHT, Math.min(MAX_HAND_PANEL_HEIGHT, height));
    panel.style.setProperty(heightProperty, bounded + "px");
  }
  function commit(panel: HTMLElement) {
    const height = Math.round(panel.getBoundingClientRect().height);
    panel.style.removeProperty(heightProperty);
    onResize(height);
  }
  return <button type="button" className="hand-resize-handle" aria-label="Resize hand"
    title="Drag up or down. Double-click to fit the full-height cards."
    onDoubleClick={(event) => {
      const panel = event.currentTarget.closest<HTMLElement>(".hand-panel");
      const track = panel?.querySelector<HTMLElement>('[data-testid="own-hand"]');
      if (!panel || !track || !track.clientWidth) return;
      const css = getComputedStyle(track);
      const count = Math.max(1, Number(css.getPropertyValue("--hand-card-count")) || 1);
      const number = (value: string) => Number.parseFloat(value) || 0;
      const available = track.clientWidth - number(css.paddingInlineStart) - number(css.paddingInlineEnd);
      const cardWidth = Math.max(0, (available - (count - 1) * number(css.columnGap)) / count);
      const chrome = panel.getBoundingClientRect().height - track.clientHeight;
      const cardFooter = 2.34 * number(getComputedStyle(document.documentElement).fontSize);
      preview(panel, chrome + cardWidth * 88 / 63 + cardFooter);
      commit(panel);
    }}
    onPointerDown={(event) => {
      const panel = event.currentTarget.closest<HTMLElement>(".hand-panel");
      if (!panel || event.button !== 0 || drag.current) return;
      event.preventDefault();
      event.currentTarget.setPointerCapture(event.pointerId);
      drag.current = { panel, y: event.clientY, height: panel.getBoundingClientRect().height };
    }}
    onPointerMove={(event) => {
      if (!event.currentTarget.hasPointerCapture(event.pointerId) || !drag.current) return;
      const { panel, y, height } = drag.current;
      preview(panel, height + y - event.clientY);
    }}
    onPointerUp={(event) => {
      if (!event.currentTarget.hasPointerCapture(event.pointerId) || !drag.current) return;
      const { panel, y } = drag.current;
      drag.current = null;
      event.currentTarget.releasePointerCapture(event.pointerId);
      if (event.clientY !== y) commit(panel);
      else panel.style.removeProperty(heightProperty);
    }}
    onLostPointerCapture={() => {
      drag.current?.panel.style.removeProperty(heightProperty);
      drag.current = null;
    }}
    onKeyDown={(event) => {
      const offset = event.key === "ArrowUp" ? 24 : event.key === "ArrowDown" ? -24 : 0;
      const panel = event.currentTarget.closest<HTMLElement>(".hand-panel");
      if (!offset || !panel) return;
      event.preventDefault();
      preview(panel, panel.getBoundingClientRect().height + offset);
      commit(panel);
    }} />;
}

export function HandWidthDivider({ width, onResize, onToggleFit }: {
  width: number;
  onResize: (width: number) => void;
  onToggleFit: () => void;
}) {
  const drag = useRef<{ dock: HTMLElement; startX: number; handWidth: number; width: number; value: number } | null>(null);
  const property = "--table-hand-manual-width";

  function bounded(next: number) {
    return Math.round(Math.max(35, Math.min(76, next)));
  }

  return <div className="hand-width-divider" role="separator" tabIndex={0}
    aria-label="Resize hand and action panels" aria-orientation="vertical"
    aria-valuemin={35} aria-valuemax={76} aria-valuenow={width}
    title="Drag to resize. Double-click to switch between fit and wide hand."
    onDoubleClick={onToggleFit}
    onPointerDown={(event) => {
      const hand = event.currentTarget.parentElement;
      const dock = hand?.parentElement;
      if (event.button !== 0 || !hand || !dock || drag.current) return;
      const handWidth = hand.getBoundingClientRect().width;
      const width = dock.getBoundingClientRect().width;
      if (!width) return;
      event.currentTarget.setPointerCapture(event.pointerId);
      drag.current = { dock, startX: event.clientX, handWidth, width, value: bounded(100 * handWidth / width) };
    }}
    onPointerMove={(event) => {
      const current = drag.current;
      if (!current || !event.currentTarget.hasPointerCapture(event.pointerId)) return;
      current.value = bounded(100 * (current.handWidth + event.clientX - current.startX) / current.width);
      current.dock.style.setProperty(property, current.value + "%");
    }}
    onPointerUp={(event) => {
      const current = drag.current;
      if (!current || !event.currentTarget.hasPointerCapture(event.pointerId)) return;
      drag.current = null;
      current.dock.style.removeProperty(property);
      event.currentTarget.releasePointerCapture(event.pointerId);
      if (event.clientX !== current.startX) {
        onResize(bounded(100 * (current.handWidth + event.clientX - current.startX) / current.width));
      }
    }}
    onLostPointerCapture={() => {
      drag.current?.dock.style.removeProperty(property);
      drag.current = null;
    }}
    onKeyDown={(event) => {
      const hand = event.currentTarget.parentElement;
      const dockWidth = hand?.parentElement?.getBoundingClientRect().width;
      if (!hand || !dockWidth) return;
      const current = 100 * hand.getBoundingClientRect().width / dockWidth;
      const next = event.key === "ArrowLeft" ? current - 3 : event.key === "ArrowRight" ? current + 3
        : event.key === "Home" ? 35 : event.key === "End" ? 76 : undefined;
      if (next === undefined) return;
      event.preventDefault();
      onResize(bounded(next));
    }} />;
}

export function HandRail({
  cards, zoneOffers, view, selection, selectedRef, highlightedRef, actionsForCard, onIntent, onInspect, onDrag, onDrop, artFocused, onResize,
}: {
  cards: JsonValue[];
  artFocused: boolean;
  onResize?: (height: number) => void;
  zoneOffers: ReadonlyMap<string, HandZoneOffer>;
  view: ProjectedView;
  selection: TableObjectSelection | null;
  selectedRef: string;
  highlightedRef?: string;
  actionsForCard: (ref: string) => LegalAction[];
  onIntent: (actions: LegalAction[], card: JsonValue) => void;
  onInspect: (card: JsonValue) => void;
  onDrag: (ref: string | null) => void;
  onDrop: (ref: string) => void;
}) {
  const handTrack = useRef<HTMLDivElement>(null);
  const warmArtwork = useCardArtworkWarmup(view);
  const [cropArt, setCropArt] = useState(false);
  useLayoutEffect(() => {
    const track = handTrack.current;
    if (!track) return;
    const threshold = artFocused ? 165 : 130;
    const update = (height: number) => setCropArt(height < threshold);
    update(track.clientHeight);
    const observer = new ResizeObserver(([entry]) => update(entry.contentRect.height));
    observer.observe(track);
    return () => observer.disconnect();
  }, [artFocused]);

  function renderCard(card: JsonValue, index: number, origin?: string) {
    const ref = String(asRecord(card).id ?? "");
    const chosen = selection?.selected.includes(ref) ?? false;
    const choice = selection?.refs.includes(ref)
      ? { selected: chosen, select: () => selection.select(ref) } : undefined;
    return <CardTile key={ref || index} value={card} view={view} origin={origin} artCrop={cropArt} reserveManaCost
      actions={selection ? [] : actionsForCard(ref)} onIntent={selection ? undefined : onIntent}
      onInspect={onInspect} onDragCard={onDrag} onDropCard={onDrop}
      selected={selectedRef === ref || chosen} highlight={highlightedRef === ref} choice={choice} explainUnavailable={!origin} />;
  }

  return <>
    {onResize && <HandResizeHandle onResize={onResize} />}
    <div ref={handTrack} className={`hand-scroll${cropArt ? " art-focused" : ""}`}>
      {zoneOffers.size > 0 && <CardPages items={[...zoneOffers.values()]} label="Available from other zones"
        className="hand-other-pages" trackClassName="hand-cards hand-zone-offers" testId="hand-zone-offers"
        style={{ "--hand-card-count": zoneOffers.size } as CSSProperties}
        artwork={({ card }) => warmArtwork(card, cropArt ? "art_crop" : "normal")}
        render={(offer, index) => renderCard(offer.card, index, offer.origin)} />}
      <CardPages items={cards} label="Hand" className="hand-main-pages" trackClassName="hand-cards"
        testId="own-hand" style={{ "--hand-card-count": Math.max(1, cards.length) } as CSSProperties}
        artwork={(card) => warmArtwork(card, cropArt ? "art_crop" : "normal")} render={renderCard} />
    </div>
  </>;
}
