import type { PublicGameEvent } from "./api";
import { SeatLabel, tableSeat } from "./SeatLabel";
import { asRecord, cardName } from "./CardSurface";
import type { JsonValue } from "./generated/protocol";
import { type CSSProperties, type ReactNode, useEffect, useId, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { ActivityEventText } from "./ActivityEventText";
import { TableResizeHandle } from "./TableResizeHandle";
import { activityAction, activityActions, activityRowSummary, activityTurns, type ActivityEvent } from "./activityPresentation";
import { nearOlderLogEntries, useOlderLogFooter } from "./usePublicEventHistory";
import "./recent-activity.css";

const lowDetailEvents = new Set([
  "priority.pass", "combat.remove", "combat.damage.assigned", "cleanup.discard", "card.draw.discard",
]);

export function isRoutineActivity(code: string) {
  return lowDetailEvents.has(code) || code.startsWith("decision.");
}

function showActivity(event: PublicGameEvent, events: PublicGameEvent[]): boolean {
  if (isRoutineActivity(event.code)) return false;
  // A cast from a keyword is already represented by its corresponding cast
  // entry. Keep the keyword's own outcome when it did not cast anything.
  if (["suspend.cast.resolve", "cascade.resolve"].includes(event.code) && event.summary.startsWith("Cast ")) return false;
  if (event.code === "stack.trigger" && event.summary.endsWith(" — cast from Suspend.")) return false;
  if (event.code !== "state.creatures_died" || !event.cards?.length || event.summary.includes("more permanents")) return true;
  const destroyed = events.filter((row) => row.code === "permanent.destroyed"
    && row.id < event.id && event.id - row.id <= 8).map((row) => asRecord(row.cards?.[0]).id);
  return !event.cards.every((card) => destroyed.includes(asRecord(card).id));
}

export function RecentActivity({ events, cards, describeEvent, seatTurns, latestTurn, onInspect, collapsed, onToggle,
  showPanel, fullScreen, onFullScreenChange, dialogHost, stack, history }: {
  events: ActivityEvent[];
  cards: ReadonlyMap<string, JsonValue>;
  describeEvent: (event: PublicGameEvent) => string;
  seatTurns?: Record<string, JsonValue>;
  latestTurn?: number;
  onInspect: (card: JsonValue, wasPubliclyReferenced: boolean) => void;
  collapsed: boolean;
  onToggle: () => void;
  showPanel: boolean;
  fullScreen: boolean;
  onFullScreenChange: (open: boolean) => void;
  dialogHost: HTMLElement | null;
  stack?: ReactNode;
  history?: { ready: boolean; hasOlder: boolean; loading: string | null; problem: string; loadOlder: () => void; refresh: () => void; startLabel: string };
}) {
  const [height, setHeight] = useState<number>();
  const [showRoutine, setShowRoutine] = useState(true);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const fullFeed = useRef<HTMLOListElement>(null);
  const historyFooter = useOlderLogFooter(
    fullFeed, Boolean(fullScreen && history?.hasOlder && !history.loading), history?.loadOlder,
  );
  const back = useRef<HTMLButtonElement>(null);
  const titleId = useId();
  const filtersId = useId();
  const [turnFilter, setTurnFilter] = useState("");
  const [seatFilter, setSeatFilter] = useState("");
  const [actionFilter, setActionFilter] = useState("");
  useEffect(() => {
    const screen = dialog.current;
    if (!fullScreen || !screen) return;
    const opener = document.activeElement;
    screen.showModal();
    fullFeed.current?.scrollTo({ top: 0 });
    back.current?.focus({ preventScroll: true });
    return () => {
      if (screen.open) screen.close();
      if (opener instanceof HTMLElement && opener.isConnected) opener.focus();
    };
  }, [fullScreen, dialogHost]);
  const byName = useMemo(() => {
    const found = new Map<string, JsonValue>();
    for (const card of cards.values()) {
      const name = cardName(card);
      if (name.length >= 3 && !found.has(name)) found.set(name, card);
    }
    return found;
  }, [cards]);
  const visibleEvents = useMemo(() => fullScreen
    ? events.filter((event) => showRoutine || !isRoutineActivity(event.code))
    : events.filter((event) => showActivity(event, events)), [events, fullScreen, showRoutine]);
  const turns = useMemo(() => activityTurns(events, seatTurns ?? {}, latestTurn ?? 0), [events, seatTurns, latestTurn]);
  const turnOptions = [...new Set(turns.byEvent.values())];
  const seatOptions = [...new Set<string>(visibleEvents.map((event) => tableSeat(event.actor) ?? "game"))].sort();
  const shownTurn = turnOptions.includes(Number(turnFilter)) ? turnFilter : "";
  const shownSeat = seatOptions.includes(seatFilter) ? seatFilter : "";
  const filtered = visibleEvents.filter((event) =>
    (!shownTurn || turns.byEvent.get(event.id) === Number(shownTurn))
    && (!shownSeat || (tableSeat(event.actor) ?? "game") === shownSeat)
    && (!actionFilter || activityAction(event.code) === actionFilter));
  function describe(event: ActivityEvent) {
    const turn = turns.starts.get(event.id);
    const text = fullScreen ? describeEvent(event) : turn
      ? "Turn " + turn.number + " began" + (turn.extra ? " (extra turn)." : ".")
      : activityRowSummary(describeEvent(event), tableSeat(event.actor) || undefined);
    if (event.detail && !event.private) {
      return <details className="combat-activity-details">
        <summary>{text}</summary>
        <ul>{event.detail.split("\n").map((line, index) => <li key={index}>
          <ActivityEventText text={line} cards={event.cards} onInspect={onInspect} previewOnHover />
        </li>)}</ul>
      </details>;
    }
    return <ActivityEventText text={text} cards={event.private ? undefined : event.cards}
      visibleCards={fullScreen || event.private ? undefined : byName} onInspect={onInspect}
      previewOnHover={fullScreen && !event.private} />;
  }
  const filterControl = <button type="button" className="link-button" aria-expanded={filtersOpen}
    aria-controls={filtersId} onClick={() => setFiltersOpen((open) => !open)}>Filters</button>;
  const filters = <div id={filtersId} className="activity-filters" role="group" aria-label="Filter recent activity" hidden={!filtersOpen}>
    <label>Turn<select value={shownTurn} onChange={(event) => setTurnFilter(event.target.value)}>
      <option value="">All turns</option>
      {turnOptions.map((turn) => <option value={turn} key={turn}>Turn {turn}</option>)}
    </select></label>
    <label>Seat<select value={shownSeat} onChange={(event) => setSeatFilter(event.target.value)}>
      <option value="">All seats</option>
      {seatOptions.map((seat) => <option value={seat} key={seat}>{seat === "game" ? "Game" : "Seat " + seat}</option>)}
    </select></label>
    <label>Action<select value={actionFilter} onChange={(event) => setActionFilter(event.target.value)}>
      <option value="">All actions</option>
      {Object.entries(activityActions).map(([key, label]) => <option value={key} key={key}>{label}</option>)}
    </select></label>
  </div>;
  const feed = <ol className="activity-event-list" aria-label={fullScreen ? "Game events" : "Recent activity"} tabIndex={0}
    ref={fullScreen ? fullFeed : undefined}
    onScroll={fullScreen && history ? (event) => {
      if (nearOlderLogEntries(event.currentTarget)) history.loadOlder();
    } : undefined}>
    {(fullScreen ? filtered : filtered.slice(-30).reverse()).map((event) => <li key={event.id} data-event-id={event.id} data-testid={fullScreen ? "public-log-entry" : undefined}>
      {tableSeat(event.actor) ? <SeatLabel seat={event.actor} /> : <span>Game</span>}<span>{describe(event)}</span>
    </li>)}
    {!filtered.length && <li className="empty-activity">{visibleEvents.length
      ? "No events match these filters." : fullScreen && history?.loading ? "Loading game events…" : "Game events will appear here."}</li>}
    {fullScreen && history?.hasOlder && <li ref={historyFooter} className="log-history-end">
      <button type="button" className="link-button" disabled={Boolean(history.loading)}
        onClick={history.loadOlder}>{history.loading === "older" ? "Loading older events…" : "Load older events"}</button>
    </li>}
    {fullScreen && history?.ready && !history.hasOlder && events.length > 0 &&
      <li className="log-history-end">{history.startLabel}</li>}
  </ol>;

  return <>
    {showPanel && <section className="activity-panel" data-testid="activity-panel"
      style={height ? { "--activity-height": height + "px" } as CSSProperties : undefined}>
      <header>
        <button type="button" className="link-button" aria-expanded={!collapsed} onClick={onToggle}>
          {collapsed ? "Show recent activity" : "Collapse recent activity"}
        </button>
        {!collapsed && !fullScreen && filterControl}
        <button type="button" className="link-button" aria-haspopup="dialog"
          onClick={() => onFullScreenChange(true)}>Full screen</button>
      </header>
      {!collapsed && !fullScreen && <>{filters}{feed}
        <TableResizeHandle label="Resize recent activity" axis="y" value={height ?? 260}
          minimum={100} maximum={640} reset={260} property="--activity-preview-height" onResize={setHeight} />
      </>}
    </section>}
    {fullScreen && createPortal(<dialog ref={dialog} className="activity-fullscreen" aria-labelledby={titleId} data-testid="public-game-log"
      onCancel={(event) => { event.preventDefault(); onFullScreenChange(false); }}>
      <header className="activity-fullscreen-toolbar">
        <h2 id={titleId}>Complete game log</h2>
        <div>
          {filterControl}
          {history && <button type="button" className="link-button" data-testid="refresh-public-log"
            onClick={() => { fullFeed.current?.scrollTo({ top: 0 }); history.refresh(); }}>
            {history.loading === "newer" ? "Refreshing…" : "Refresh"}
          </button>}
          <button ref={back} type="button" className="secondary-button"
            onClick={() => onFullScreenChange(false)}>Back to table</button>
        </div>
      </header>
      {filters}
      <label className="log-routine-toggle">
        <input type="checkbox" checked={showRoutine} onChange={(event) => setShowRoutine(event.target.checked)} />
        Show routine entries
      </label>
      {history?.problem && <p role="alert">{history.problem}</p>}
      {feed}
      {stack && <div className="activity-fullscreen-stack" data-testid="activity-fullscreen-stack">{stack}</div>}
    </dialog>, dialogHost ?? document.body)}
  </>;
}
