import { readOutcomes } from "./outcomes";
import { OutcomeTray, outcomeSummary } from "./OutcomeTray";
import type { PublicGameEvent } from "./api";
import { SeatLabel, tableSeat } from "./SeatLabel";
import { asRecord, cardName } from "./CardSurface";
import type { JsonValue } from "./generated/protocol";
import { type CSSProperties, type ReactNode, useEffect, useId, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { impactRows, type FeedRow } from "./tabletop/impactRows";
import { useCampaignDuel } from "./gameSession/CampaignDuel";
import { ActivityEventText } from "./ActivityEventText";
import { TableResizeHandle } from "./TableResizeHandle";
import {
  activityAction, activityActions, activityRowSummary, activitySourceLabel, activityTurns, type ActivityEvent,
} from "./activityPresentation";
import { nearOlderLogEntries, useLogScrollAnchor, useOlderLogFooter } from "./usePublicEventHistory";
import "./recent-activity.css";

const lowDetailEvents = new Set([
  "priority.pass", "step.begin", "turn.cleanup", "combat.end", "combat.remove", "combat.damage.assigned",
  "combat.attack_transition", "combat.block_transition", "cleanup.discard", "card.draw.discard",
]);

export function isRoutineActivity(code: string) {
  return lowDetailEvents.has(code) || code.startsWith("decision.");
}

type CompactRow = FeedRow & { openingDraws?: number };

// Group only adjacent, public, single-card setup draws in the unfiltered rail.
// The complete log, filters and inspection-bearing events remain verbatim.
function openingRows(rows: readonly FeedRow[], opening: boolean): CompactRow[] {
  const result: CompactRow[] = [];
  for (const row of rows) {
    // The rail is newest-first. Keep opening draws grouped after turn one begins.
    if (row.code === "mulligan.round" || row.code === "mulligan.redraw") opening = true;
    const seat = tableSeat(row.actor);
    if (!opening || !seat || row.private || row.source || row.detail || row.cards?.length || row.result_v1
      || row.code !== "card.draw" || row.summary !== seat + " drew 1 card(s).") {
      result.push(row);
      continue;
    }
    const previous = result.at(-1);
    if (previous?.openingDraws && previous.actor === seat) previous.openingDraws += 1;
    else result.push({ ...row, openingDraws: 1 });
  }
  return result;
}

function campaignRow(event: ActivityEvent, summary: string) {
  if (event.private || !event.actor || !summary.startsWith(event.actor + " ")) return summary;
  if (event.code !== "game.win" && !event.code.startsWith("mulligan.")) return summary;
  // The compact row already identifies its commander. Keep the public history untouched.
  const action = summary.slice(event.actor.length + 1).replace(/ after 0 mulligan\(s\)\.$/, ".")
    .replace(/(\d+) (card|mulligan)\(s\)/g, (_, count, word) => count + " " + word + (count === "1" ? "" : "s"));
  return action.charAt(0).toUpperCase() + action.slice(1);
}

function showActivity(event: PublicGameEvent, events: PublicGameEvent[]): boolean {
  if (isRoutineActivity(event.code)) return false;
  // Omit only explicit zero declarations from the compact rail. Full history
  // retains both the declaration and its turn and seat filters.
  if (event.code === "combat.attack" && /^(?:[ABCD] )?attacked with 0 creature\(s\)\.$/i.test(event.summary)) return false;
  if (event.code === "combat.block" && /^(?:[ABCD] )?declared (?:0 blocker\(s\)|no blockers)\.$/i.test(event.summary)) return false;
  // A cast from a keyword is already represented by its corresponding cast
  // entry. Keep the keyword's own outcome when it did not cast anything.
  if (["suspend.cast.resolve", "cascade.resolve"].includes(event.code) && event.summary.startsWith("Cast ")) return false;
  if (event.code === "stack.trigger" && event.summary.endsWith(" — cast from Suspend.")) return false;
  if (event.code !== "state.creatures_died" || !event.cards?.length || event.summary.includes("more permanents")) return true;
  const destroyed = events.filter((row) => row.code === "permanent.destroyed"
    && row.id < event.id && event.id - row.id <= 8).map((row) => asRecord(row.cards?.[0]).id);
  return !event.cards.every((card) => destroyed.includes(asRecord(card).id));
}

export function RecentActivity({ events, impactFacts, cards, describeEvent, seatTurns, latestTurn, onInspect, collapsed = false, onToggle,
  showPanel, fullScreen, onFullScreenChange, dialogHost, detachedHost, onDetach, choiceInterrupt, stack, history }: {
  events: ActivityEvent[];
  impactFacts?: readonly Record<string, JsonValue>[];
  cards?: ReadonlyMap<string, JsonValue>;
  describeEvent: (event: PublicGameEvent) => string;
  seatTurns?: Record<string, JsonValue>;
  latestTurn?: number;
  onInspect?: (card: JsonValue, wasPubliclyReferenced: boolean) => void;
  collapsed?: boolean;
  onToggle?: () => void;
  showPanel: boolean;
  fullScreen: boolean;
  onFullScreenChange: (open: boolean) => void;
  dialogHost?: HTMLElement | null;
  detachedHost?: HTMLElement;
  onDetach?: () => boolean;
  choiceInterrupt?: { key: string; focus: () => void };
  stack?: ReactNode;
  history?: {
    ready: boolean;
    hasOlder: boolean;
    loading: string | null;
    problem: string;
    loadOlder: () => void;
    retryOlder: () => void;
    refresh: () => void;
    startLabel: string;
  };
}) {
  const [height, setHeight] = useState<number>();
  const [showRoutine, setShowRoutine] = useState(!detachedHost);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [detachDenied, setDetachDenied] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const movedToWindow = useRef(false);
  const lastChoice = useRef(choiceInterrupt?.key);
  const focusAfterInterrupt = useRef<(() => void) | undefined>(undefined);
  const fullFeed = useRef<HTMLOListElement>(null);
  const scrollAnchor = useLogScrollAnchor(fullFeed, events);
  const autoLoadOlder = fullScreen && history?.hasOlder && !history.loading && !history.problem
    ? history.loadOlder : undefined;
  const historyFooter = useOlderLogFooter(fullFeed, Boolean(autoLoadOlder), autoLoadOlder);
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
    movedToWindow.current = false;
    setDetachDenied(false);
    screen.showModal();
    fullFeed.current?.scrollTo({ top: 0 });
    back.current?.focus({ preventScroll: true });
    return () => {
      if (screen.open) screen.close();
      const focusChoice = focusAfterInterrupt.current;
      focusAfterInterrupt.current = undefined;
      if (focusChoice) focusChoice();
      else if (!movedToWindow.current && opener instanceof HTMLElement && opener.isConnected) opener.focus();
    };
  }, [fullScreen, dialogHost]);
  useEffect(() => {
    const previous = lastChoice.current;
    lastChoice.current = choiceInterrupt?.key;
    if (fullScreen && choiceInterrupt && previous !== choiceInterrupt.key) {
      focusAfterInterrupt.current = choiceInterrupt.focus;
      onFullScreenChange(false);
    }
  }, [choiceInterrupt, fullScreen, onFullScreenChange]);
  const byName = useMemo(() => {
    const found = new Map<string, JsonValue>();
    for (const card of cards?.values() ?? []) {
      const name = cardName(card);
      if (name.length >= 3 && !found.has(name)) found.set(name, card);
    }
    return found;
  }, [cards]);
  const campaign = useCampaignDuel();
  const authorizedEvents = useMemo(() => fullScreen ? events.filter((event) => !event.private) : events, [events, fullScreen]);
  const visibleEvents = useMemo(() => fullScreen
    ? authorizedEvents.filter((event) => showRoutine || !isRoutineActivity(event.code))
    : events.filter((event) => showActivity(event, events)), [authorizedEvents, events, fullScreen, showRoutine]);
  const turns = useMemo(() => activityTurns(authorizedEvents, seatTurns ?? {}, latestTurn ?? 0),
    [authorizedEvents, seatTurns, latestTurn]);
  const turnOptions = [...new Set(turns.byEvent.values())];
  const seatOptions = [...new Set<string>(visibleEvents.map((event) => tableSeat(event.actor) ?? "none"))].sort();
  const shownTurn = turnOptions.includes(Number(turnFilter)) ? turnFilter : "";
  const shownSeat = seatOptions.includes(seatFilter) ? seatFilter : "";
  const filtered = visibleEvents.filter((event) =>
    (!shownTurn || turns.byEvent.get(event.id) === Number(shownTurn))
    && (!shownSeat || (tableSeat(event.actor) ?? "none") === shownSeat)
    && (!actionFilter || activityAction(event.code) === actionFilter));
  function describe(event: ActivityEvent) {
    const turn = turns.starts.get(event.id);
    const step = event.code === "step.begin" && turns.labels.get(turns.byEvent.get(event.id) ?? -1);
    const summary = turn ? "Turn " + turn.number + " began" + (turn.extra ? " (extra turn)." : ".")
      : step ? describeEvent(event).replace(/^Turn \d+/, step)
      : fullScreen ? describeEvent(event) : activityRowSummary(describeEvent(event), tableSeat(event.actor) || undefined);
    const text = !fullScreen && campaign?.duel ? campaignRow(event, summary) : summary;
    if (!event.private && event.result_v1) {
      const results = readOutcomes([event]);
      const result = results[0];
      if (result?.kind === "die" || result?.kind === "coin") return outcomeSummary(result);
      if (result && fullScreen) return <details className="combat-activity-details">
        <summary>{text}</summary>
        <OutcomeTray results={results} reducedMotion catchUp />
      </details>;
    }
    if (event.detail && !event.private) {
      return <details className="combat-activity-details">
        <summary>{text}</summary>
        <ul>{event.detail.split("\n").map((line, index) => <li key={index}>
          <ActivityEventText text={line} cards={event.cards} onInspect={onInspect} previewOnHover publicReader={Boolean(detachedHost)} />
        </li>)}</ul>
      </details>;
    }
    return <ActivityEventText text={text} cards={event.private ? undefined : event.cards}
      visibleCards={fullScreen || event.private ? undefined : byName} onInspect={onInspect}
      previewOnHover={fullScreen && !event.private} publicReader={Boolean(detachedHost)} />;
  }
  const filterControl = <button type="button" className="link-button" aria-expanded={filtersOpen}
    aria-controls={filtersId} onClick={() => setFiltersOpen((open) => !open)}>Filters</button>;
  const filters = <div id={filtersId} className="activity-filters" role="group" aria-label="Filter recent activity" hidden={!filtersOpen}>
    <label>Turn<select value={shownTurn} onChange={(event) => setTurnFilter(event.target.value)}>
      <option value="">All turns</option>
      {turnOptions.map((turn) => <option value={turn} key={turn}>{turns.labels.get(turn) ?? `Turn ${turn}`}</option>)}
    </select></label>
    <label>Seat<select value={shownSeat} onChange={(event) => setSeatFilter(event.target.value)}>
      <option value="">All seats</option>
      {seatOptions.map((seat) => <option value={seat} key={seat}>{seat === "none" ? "No seat" : "Seat " + seat}</option>)}
    </select></label>
    <label>Action<select value={actionFilter} onChange={(event) => setActionFilter(event.target.value)}>
      <option value="">All actions</option>
      {Object.entries(activityActions).map(([key, label]) => <option value={key} key={key}>{label}</option>)}
    </select></label>
  </div>;
  const rows: readonly FeedRow[] = fullScreen ? filtered
    : (impactFacts && !shownTurn && !shownSeat && !actionFilter
      ? impactRows(filtered,impactFacts,seatTurns) : filtered).slice(-30).reverse();
  const displayed: readonly CompactRow[] = campaign && !fullScreen && !shownTurn && !shownSeat && !actionFilter
    ? openingRows(rows, campaign.opening) : rows;
  const feed = <ol className="activity-event-list" aria-label={fullScreen ? "Game events" : "Recent activity"} tabIndex={0}
    ref={fullScreen ? fullFeed : undefined}
    onScroll={fullScreen ? (event) => {
      scrollAnchor.remember(event.currentTarget);
      if (autoLoadOlder && nearOlderLogEntries(event.currentTarget)) autoLoadOlder();
    } : undefined}>
    {displayed.map((event) => {
      const source = activitySourceLabel(event);
      return <li key={event.id} data-event-id={event.id} data-testid={fullScreen ? "public-log-entry" : undefined}>
        {(source || tableSeat(event.actor)) && <div className="activity-attribution">
          {source && <strong className="activity-source">{source}</strong>}
          {campaign?.duel && !fullScreen && (event.actor === "A" || event.actor === "B")
            ? <span className="seat-label" data-seat={event.actor} title={"Seat " + event.actor}>
              {event.actor === "A" ? "You" : campaign.duel.opponent.short}
            </span>
            : <SeatLabel seat={event.actor} />}
        </div>}
        {event.openingDraws && event.openingDraws > 1
          ? <div className="activity-description" data-opening-draws={event.openingDraws}>Drew {event.openingDraws} cards.</div>
          : event.move ? <details className="impact-summary" data-mass-move={event.move.destination}>
          <summary>
            <strong>{event.move.moved.length} {event.move.destination === "gy" ? "destroyed" : "exiled"}</strong>
            <span className="impact-tally" aria-label={event.move.destination === "gy" ? "To graveyards" : "To exile"}>
              {event.move.bySeat.map(([seat, count]) => <b key={seat} title={`Seat ${seat} · ${count}`}>
                <span className="seat-label" data-seat={seat} aria-label={`Seat ${seat}`}>{seat}</span> {count}
              </b>)}
            </span>
          </summary>
          <div className="impact-destinations">
            <span>{event.move.destination === "gy" ? "To graveyards" : "To exile"}</span>
            {event.move.moved.map(row => <div key={String(asRecord(row.cards?.[0]).id ?? row.id)} className="activity-description">
              <SeatLabel seat={row.destinationSeat} />
              <ActivityEventText text={cardName(row.cards![0])} cards={row.cards} onInspect={onInspect} />
            </div>)}
          </div>
        </details> : event.impact ? <details className="impact-summary">
          <summary>
            <strong>{event.impact.damage} damage each</strong>
            <span>{event.impact.affected} hit · {event.impact.destroyed.length} destroyed</span>
          </summary>
          <div className="impact-destinations">
            <span>To graveyard</span>
            {event.impact.destroyed.map(outcome =>
              <div key={outcome.id} className="activity-description">
                <SeatLabel seat={outcome.destinationSeat} />
                <ActivityEventText text={cardName(outcome.cards![0])} cards={outcome.cards}
                  onInspect={onInspect} />
              </div>)}
          </div>
        </details> : <div className="activity-description">{describe(event)}</div>}
      </li>;
    })}
    {!filtered.length && <li className="empty-activity">{visibleEvents.length
      ? "No events match these filters." : fullScreen && history?.loading ? "Loading game events…" : "Game events will appear here."}</li>}
    {fullScreen && history?.hasOlder && <li ref={historyFooter} className="log-history-end">
      <button type="button" className="link-button" disabled={Boolean(history.loading)}
        onClick={history.retryOlder}>{history.loading === "older" ? "Loading older events…" : "Load older events"}</button>
    </li>}
    {fullScreen && history?.ready && !history.hasOlder && authorizedEvents.length > 0 &&
      <li className="log-history-end">{history.startLabel}</li>}
  </ol>;

  const log = fullScreen && <>
    <header className="activity-fullscreen-toolbar">
      <h2 id={titleId}>Complete game log</h2>
      <div>
        {filterControl}
        {history && <button type="button" className="link-button" data-testid="refresh-public-log"
          onClick={() => { scrollAnchor.reset(); fullFeed.current?.scrollTo({ top: 0 }); history.refresh(); }}>
          {history.loading === "newer" ? "Refreshing…" : detachedHost ? "Latest" : "Refresh"}
        </button>}
        {onDetach && <button type="button" className="link-button" onClick={() => {
          movedToWindow.current = onDetach();
          setDetachDenied(!movedToWindow.current);
        }}>Open log in window</button>}
        <button ref={back} type="button" className="secondary-button" onClick={() => onFullScreenChange(false)}>
          {detachedHost ? "Close" : "Back to table"}
        </button>
      </div>
    </header>
    {filters}
    <label className="log-routine-toggle">
      <input type="checkbox" checked={showRoutine} onChange={(event) => setShowRoutine(event.target.checked)} />
      Show routine entries
    </label>
    {history?.problem && <p role="alert">{history.problem}</p>}
    {detachDenied && <p role="status">Allow pop-ups to open the game log in a window.</p>}
    {feed}
    {stack && <div className="activity-fullscreen-stack" data-testid="activity-fullscreen-stack">{stack}</div>}
  </>;

  if (detachedHost) return createPortal(<main className="activity-fullscreen activity-detached"
    aria-labelledby={titleId} data-testid="public-game-log">{log}</main>, detachedHost);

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
      onCancel={(event) => { event.preventDefault(); onFullScreenChange(false); }}>{log}</dialog>, dialogHost ?? document.body)}
  </>;
}
