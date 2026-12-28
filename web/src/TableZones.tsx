import { memo, type ComponentPropsWithRef, type ReactElement, type ReactNode, type RefObject, useMemo, useState } from "react";
import { asList, asRecord, CardArtworkThumbnail, cardName, CardInspector, CardTile, FloatingTablePreview, useCardArtworkWarmup } from "./CardSurface";
import { maskedOrder } from "./CardDesignations";
import { CardPages } from "./CardPages";
import type { JsonValue, LegalAction } from "./generated/protocol";
import type { ProjectedView } from "./protocol";
import type { TableObjectSelection } from "./PublicActionDraft";
import { SeatLabel } from "./SeatLabel";
import { knownTopCards } from "./tabletop/motion/knownTop";
import witness from "./tabletop/libraryWitness.module.css";

const labels = { known_top: "Library", gy: "Graveyard", ex: "Exile", known_hand: "Revealed hand" } as const;
export type TableZone = keyof typeof labels;
export type OpenTableZone = { seat: string; zone: TableZone };

const zones = ["known_top", "gy", "ex"] as const;
const dockZones = ["ex", "known_top", "gy"] as const;

function zoneCards(player: Record<string, JsonValue>, zone: TableZone) {
  if (zone === "known_top") return knownTopCards(player[zone]);
  const cards = asList(player[zone]);
  return zone === "gy" ? [...cards].reverse() : cards;
}

function zoneCount(player: Record<string, JsonValue>, zone: TableZone, cards: JsonValue[]) {
  if (zone === "known_top") return Number(player.lib_n ?? 0);
  return zone === "gy" ? Number(player.gy_n ?? cards.length) : cards.length;
}

function zoneCardLabel(card: JsonValue, view: ProjectedView): string {
  const data = asRecord(card);
  const order = maskedOrder(data, view.state);
  if (order) return data.n === "?" ? order : cardName(card) + " · " + order;
  if (data.foretold && data.n !== "?") return `${cardName(card)} · Face down (foretold)`;
  return data.fd && data.n !== "?" ? `${cardName(card)} · Face down` : cardName(card);
}

export type LibraryPileButton = ReactElement<ComponentPropsWithRef<"button">>;

export function ZonePiles({ seat, player, view, hidden, selection, highlightedTargets, onOpen, localDock = false, renderLibrary }: {
  seat: string;
  player: Record<string, JsonValue>;
  view: ProjectedView;
  hidden: boolean;
  selection?: TableObjectSelection | null;
  highlightedTargets: string[];
  onOpen: (seat: string, zone: TableZone) => void;
  localDock?: boolean;
  renderLibrary?: (button: LibraryPileButton) => ReactNode;
}) {
  const [collapsed, setCollapsed] = useState(false);
  const [peek, setPeek] = useState<{ zone: TableZone; anchor: HTMLElement } | null>(null);
  const container = `seat-${seat}-zone-piles`;
  return <div className={`seat-zones${collapsed ? " collapsed" : ""}${localDock ? " local-zone-dock" : ""}`}>
    <div className="zone-piles" id={container} role="group" aria-label={`Seat ${seat} card zones`}>
      {(localDock ? dockZones : zones).map((zone) => {
        const cards = zoneCards(player, zone);
        const count = zoneCount(player, zone, cards);
        const foretold = zone === "ex" ? cards.filter((card) => asRecord(card).foretold === true).length : 0;
        const title = labels[zone];
        const representative = zone === "ex" ? cards.find((card) => !asRecord(card).fd) ?? cards[0] : cards[0];
        const concealedForetell = asRecord(representative).foretold && asRecord(representative).n === "?";
        const subtitle = representative ? zoneCardLabel(representative, view) : count === 0 ? "Empty" : "";
        const targeted = cards.some((card) => {
          const ref = String(asRecord(card).id ?? "");
          return selection?.refs.includes(ref) || highlightedTargets.includes(ref);
        });
        const customLibrary = localDock && zone === "known_top" ? renderLibrary : undefined;
        const pile = <button key={zone} type="button" className={`zone-pile${targeted ? " zone-target" : ""}`}
          data-testid={`zone-${seat}-${title.toLowerCase()}`} data-target-zone={`${seat}-${zone}`}
          aria-label={`${title} ${count}${foretold ? `, ${foretold} foretold ${foretold === 1 ? "card" : "cards"}` : ""}`}
          aria-haspopup="dialog" disabled={zone !== "known_top" && count === 0}
          onMouseEnter={(event) => setPeek({ zone, anchor: event.currentTarget })}
          onMouseLeave={() => setPeek(null)}
          onFocus={(event) => {
            if (event.currentTarget.matches(":focus-visible")) setPeek({ zone, anchor: event.currentTarget });
          }}
          onBlur={() => setPeek(null)}
          onClick={() => { setPeek(null); if (!customLibrary) onOpen(seat, zone); }}>
          {!collapsed && <span className={`zone-pile-thumbnail${count === 0 ? " empty" : ""}`} aria-hidden="true">
            {representative && <CardArtworkThumbnail value={representative} view={view} size={zone === "known_top" ? "large" : "small"} />}
          </span>}
          <span className="zone-pile-copy">
            <span>{title} <strong>{count}</strong></span>
            {foretold > 0 && <span className="foretold-indicator" aria-hidden="true">
              <span className="zone-pile-thumbnail foretold-card-back" />{foretold} foretold
            </span>}
            {!collapsed && subtitle && !concealedForetell && <small>{subtitle}</small>}
          </span>
        </button>;
        return customLibrary ? customLibrary(pile) : pile;
      })}
    </div>
    {!localDock && <button type="button" className="zone-pile-toggle link-button" aria-controls={container}
      aria-expanded={!collapsed} aria-label={collapsed ? "Expand zones" : "Collapse zones"}
      title={collapsed ? "Expand zones" : "Collapse zones"}
      onClick={() => { setPeek(null); setCollapsed((current) => !current); }}>
      {collapsed ? "+" : "−"}
    </button>}
    {peek && !hidden && <ZonePeek anchor={peek.anchor} player={player} view={view} zone={peek.zone} />}
  </div>;
}

function ZonePeek({ anchor, player, view, zone }: {
  anchor: HTMLElement;
  player: Record<string, JsonValue>;
  view: ProjectedView;
  zone: TableZone;
}) {
  const cards = zoneCards(player, zone);
  const shown = cards.slice(0, 4);
  if (!shown.length) return null;
  const count = zoneCount(player, zone, cards);
  return <FloatingTablePreview anchor={anchor}>
    <div className="zone-peek" data-testid="zone-peek">
      <strong>{labels[zone]} · {count}</strong>
      {zone === "known_top" && <small>Visible top cards</small>}
      {zone === "known_top" && <CardInspector value={shown[0]} view={view} previewOnly />}
      {(zone !== "known_top" || shown.length > 1) && <ul>
        {shown.map((card, index) => <li key={String(asRecord(card).id ?? index)}>{zoneCardLabel(card, view)}</li>)}
      </ul>}
      {cards.length > shown.length && <small>{cards.length - shown.length} more</small>}
    </div>
  </FloatingTablePreview>;
}

export type ZoneBrowserCardsProps = {
  opened: OpenTableZone;
  player: Record<string, JsonValue>;
  view: ProjectedView;
  selection: TableObjectSelection | null;
  selectedCardRef: string;
  actionDisabled: boolean;
  allowVisibleOffers?: boolean;
  actionsForCard: (cardRef: string) => LegalAction[];
  onIntent: (actions: LegalAction[], card: JsonValue) => void;
};

export function ZoneBrowser({ dialogRef, onClose, ...content }: ZoneBrowserCardsProps & {
  dialogRef: RefObject<HTMLElement | null>;
  onClose: () => void;
}) {
  const { opened: { seat, zone }, player, selection } = content;
  const cards = zoneCards(player, zone);
  const title = labels[zone];
  const count = zoneCount(player, zone, cards);
  const canChoose = cards.some((card) => selection?.refs.includes(String(asRecord(card).id ?? "")));
  return <div className="choice-overlay" role="presentation" onMouseDown={(event) => {
    if (event.target === event.currentTarget) onClose();
  }}>
    <section ref={dialogRef} className="choice-dialog zone-browser" data-seat={seat} data-zone={zone} role="dialog"
      data-few-known={zone === "known_hand" && cards.length <= 3 || undefined}
      aria-modal="true" aria-labelledby="zone-browser-title" data-testid="zone-browser">
      <header>
        <div>
          <SeatLabel seat={seat} /><h2 id="zone-browser-title">{title} · {count}</h2>
          {zone === "known_hand" && typeof player.hand_n === "number" && <p>{count} known of {player.hand_n} cards</p>}
          {zone === "known_top" && cards.length > 0 && <p>Visible top cards{cards.length > 1 && " · Top first"}</p>}
        </div>
        <button type="button" className="secondary-button" onClick={onClose}>{canChoose ? "Back to table" : "Close"}</button>
      </header>
      {count === 0 && <p className="zone-empty">Empty</p>}
      {cards.length > 0 && <ZoneBrowserCards {...content} />}
    </section>
  </div>;
}

const ZoneCardTile = memo(function ZoneCardTile({ card, view, onIntent, onPreview, selection, selectedCardRef,
  ownZone, actionDisabled, actionsForCard }: Pick<ZoneBrowserCardsProps,
    "view" | "selection" | "selectedCardRef" | "actionDisabled" | "actionsForCard" | "onIntent"> & {
  card: JsonValue; ownZone: boolean; onPreview: (reference: string) => void;
}) {
  const ref = String(asRecord(card).id ?? "");
  const actions = !selection && ownZone && !actionDisabled ? actionsForCard(ref) : [];
  return <CardTile value={card} view={view} actions={actions} showFaceStatus showPrintedCost={false}
    previewOnHover={false} onInspect={() => onPreview(ref)} onIntent={onIntent}
    selected={selectedCardRef === ref || selection?.selected.includes(ref)}
    choice={!actionDisabled && selection?.refs.includes(ref) ? {
      selected: selection.selected.includes(ref), select: () => selection.select(ref),
    } : undefined} />;
});

export function ZoneBrowserCards({ opened: { seat, zone }, player, view, selection, selectedCardRef, actionDisabled, allowVisibleOffers,
  actionsForCard, onIntent }: ZoneBrowserCardsProps) {
  const projected = player[zone];
  const cards = useMemo(() => zoneCards({ [zone]: projected }, zone), [projected, zone]);
  const [previewRef, setPreviewRef] = useState("");
  const preview = cards.find(card => asRecord(card).id === previewRef);
  if (zone === "known_top" && previewRef && !preview) setPreviewRef("");
  const currentPreview = preview ?? cards[0] ?? null;
  const warmArtwork = useCardArtworkWarmup(view);
  return <div className="zone-browser-layout">
    <CardPages items={cards} className={`zone-card-pages ${zone === "gy" ? "graveyard" : zone === "ex" ? "exile" : "library"}-pages`}
      label={labels[zone]} trackClassName="zone-card-grid" layout="grid" portraitGrid
      artwork={(card) => warmArtwork(card, "normal")} render={(card, index) => {
        const key = String(asRecord(card).id ?? index);
        const tile = <ZoneCardTile key={key}
          card={card} view={view} ownZone={Boolean(allowVisibleOffers || view.principal === `pilot:${seat}`)} onPreview={setPreviewRef}
          selection={selection} selectedCardRef={selectedCardRef} actionDisabled={actionDisabled} actionsForCard={actionsForCard}
          onIntent={onIntent} />;
        if (zone !== "known_top" || cards.length < 2) return tile;
        return <div key={key} className={witness.position} role="group"
          aria-label={index === 0 ? "Top card" : "Card " + (index + 1) + " from the top"}>
          {tile}
          <span aria-hidden="true">{index === 0 ? "1 · Top" : index + 1}</span>
        </div>;
      }} />
    <CardInspector value={currentPreview} view={view} imageSize="normal" expanded />
  </div>;
}
