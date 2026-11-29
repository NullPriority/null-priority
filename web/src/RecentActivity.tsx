import type { PublicGameEvent } from "./api";
import { SeatLabel, tableSeat } from "./SeatLabel";
import { asRecord, cardName } from "./CardSurface";
import type { JsonValue } from "./generated/protocol";
import { useMemo, useState } from "react";
import { activityAction, activityActions, activityRowSummary, activityTurns } from "./activityPresentation";
import "./recent-activity.css";

const lowDetailEvents = new Set(["priority.pass", "combat.remove", "combat.damage.assigned"]);

function showActivity(event: PublicGameEvent, events: PublicGameEvent[]): boolean {
  if (lowDetailEvents.has(event.code) || event.code.startsWith("decision.")) return false;
  // A cast from a keyword is already represented by its corresponding cast
  // entry. Keep the keyword's own outcome when it did not cast anything.
  if (["suspend.cast.resolve", "cascade.resolve"].includes(event.code) && event.summary.startsWith("Cast ")) return false;
  if (event.code === "stack.trigger" && event.summary.endsWith(" — cast from Suspend.")) return false;
  if (event.code !== "state.creatures_died" || !event.cards?.length || event.summary.includes("more permanents")) return true;
  const destroyed = events.filter((row) => row.code === "permanent.destroyed"
    && row.id < event.id && event.id - row.id <= 8).map((row) => asRecord(row.cards?.[0]).id);
  return !event.cards.every((card) => destroyed.includes(asRecord(card).id));
}

export function RecentActivity({ events, cards, describeEvent, seatTurns, latestTurn, onInspect, onOpenLog, collapsed, onToggle }: {
  events: PublicGameEvent[];
  cards: ReadonlyMap<string, JsonValue>;
  describeEvent: (event: PublicGameEvent) => string;
  seatTurns?: Record<string, JsonValue>;
  latestTurn?: number;
  onInspect: (card: JsonValue, wasPubliclyReferenced: boolean) => void;
  onOpenLog: () => void;
  collapsed: boolean;
  onToggle: () => void;
}) {
  const [expanded, setExpanded] = useState(true);
  const [turnFilter, setTurnFilter] = useState("");
  const [seatFilter, setSeatFilter] = useState("");
  const [actionFilter, setActionFilter] = useState("");
  const [byName, names] = useMemo(() => {
    const found = new Map<string, JsonValue>();
    for (const card of cards.values()) {
      const name = cardName(card);
      if (name.length >= 3 && !found.has(name)) found.set(name, card);
    }
    return [found, [...found.keys()].sort((a, b) => b.length - a.length)] as const;
  }, [cards]);
  const visibleEvents = useMemo(() => events.filter((event) => showActivity(event, events)), [events]);
  const turns = useMemo(() => activityTurns(events, seatTurns ?? {}, latestTurn ?? 0), [events, seatTurns, latestTurn]);
  const turnOptions = [...new Set(turns.byEvent.values())];
  const seatOptions = [...new Set<string>(visibleEvents.map((event) => tableSeat(event.actor) ?? "game"))].sort();
  const shownTurn = turnOptions.includes(Number(turnFilter)) ? turnFilter : "";
  const shownSeat = seatOptions.includes(seatFilter) ? seatFilter : "";
  const filtered = visibleEvents.filter((event) =>
    (!shownTurn || turns.byEvent.get(event.id) === Number(shownTurn))
    && (!shownSeat || (tableSeat(event.actor) ?? "game") === shownSeat)
    && (!actionFilter || activityAction(event.code) === actionFilter));
  function describe(event: PublicGameEvent) {
    const turn = turns.starts.get(event.id);
    const text = turn
      ? "Turn " + turn.number + " began" + (turn.extra ? " (extra turn)." : ".")
      : activityRowSummary(describeEvent(event), tableSeat(event.actor) || undefined);
    const matches: { index: number; name: string; card: JsonValue }[] = [];
    const eventCards = new Map((event.cards ?? []).map((card) => [cardName(card), card]));
    const candidates = [...new Set([...eventCards.keys(), ...names])].sort((a, b) => b.length - a.length);
    for (const name of candidates) {
      const card = eventCards.get(name) ?? byName.get(name);
      if (!card) continue;
      let index = text.indexOf(name);
      while (index >= 0) {
        const end = index + name.length;
        if (!/[\p{L}\p{N}]/u.test(text[index - 1] ?? "") && !/[\p{L}\p{N}]/u.test(text[end] ?? "")
          && !matches.some((match) => index < match.index + match.name.length && match.index < end)) {
          matches.push({ index, name, card });
        }
        index = text.indexOf(name, end);
      }
    }
    matches.sort((a, b) => a.index - b.index);
    const parts = [];
    let cursor = 0;
    for (const { index, name, card } of matches) {
      parts.push(text.slice(cursor, index));
      const inspect = () => onInspect(card, eventCards.has(name));
      parts.push(<button key={index} type="button" className="activity-card-link"
        onMouseEnter={inspect} onFocus={inspect} onClick={inspect}>{name}</button>);
      cursor = index + name.length;
    }
    parts.push(text.slice(cursor));
    return parts;
  }
  return (
    <section className={`activity-panel${expanded ? " activity-panel-expanded" : ""}`} data-testid="activity-panel">
      <header>
        <button type="button" className="link-button" aria-expanded={!collapsed} onClick={onToggle}>
          {collapsed ? "Show recent activity" : "Collapse recent activity"}
        </button>
        {!collapsed && <button type="button" className="link-button" aria-pressed={expanded}
          onClick={() => setExpanded((value) => !value)}>{expanded ? "Compact" : "Enlarge"}</button>}
        <button type="button" className="link-button" onClick={onOpenLog}>Full log</button>
      </header>
      {!collapsed && <>
        <div className="activity-filters" role="group" aria-label="Filter recent activity">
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
        </div>
        <ol aria-label="Recent activity" tabIndex={0}>
          {filtered.slice(-30).reverse().map((event) => <li key={event.id}>
            {tableSeat(event.actor) ? <SeatLabel seat={event.actor} /> : <span>Game</span>}<span>{describe(event)}</span>
          </li>)}
          {!filtered.length && <li className="empty-activity">{visibleEvents.length
            ? "No recent activity matches these filters." : "Game events will appear here."}</li>}
        </ol>
      </>}
    </section>
  );
}
