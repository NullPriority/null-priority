import { useId, useRef } from "react";
import type { ProjectedView } from "./protocol";
import { asList, asRecord } from "./CardSurface";
import { SeatLabel, tableSeat } from "./SeatLabel";
import "./table-facts.css";

const dungeons = [
  ["lost_mine", "Lost Mine of Phandelver"],
  ["mad_mage", "Dungeon of the Mad Mage"],
  ["tomb", "Tomb of Annihilation"],
  ["undercity", "Undercity"],
] as const;

// Read only the public designations and approved display labels. A route is
// descriptive here. Only a separately issued decision can offer a venture.
export function TableFacts({ view }: { view: ProjectedView }) {
  const id = useId();
  const trigger = useRef<HTMLButtonElement>(null);
  function dismiss(panel: HTMLElement) {
    panel.hidePopover();
    trigger.current?.focus({ preventScroll: true });
  }
  const game = asRecord(view.state.game);
  const day = game.day_night === "day" ? "Day" : game.day_night === "night" ? "Night" : null;
  const monarch = tableSeat(game.monarch);
  const initiative = tableSeat(game.initiative);
  const assist = asRecord(view.state.assist_cast);
  const casting = typeof assist.spell === "string" && tableSeat(assist.caster) && tableSeat(assist.helper)
    ? "Seat " + assist.caster + " · " + assist.spell + " · Assist from Seat " + assist.helper : null;
  const players = Object.entries(asRecord(view.state.players));
  const bands = asList(asRecord(view.state.combat).bands).map(asList).filter(group => group.length);
  const members = new Map<string, string>();
  if (bands.length) for (const [owner, raw] of players) {
    for (const card of asList(asRecord(raw).bf).map(asRecord)) {
      if (typeof card.id !== "string") continue;
      const name = !card.fd && typeof card.n === "string" && card.n !== "?" ? card.n : "Face-down card";
      const seat = tableSeat(card.ctl) ?? tableSeat(owner);
      members.set(card.id, seat ? name + " (Seat " + seat + ")" : name);
    }
  }
  const seats = players.flatMap(([seat, raw]) => {
    if (!tableSeat(seat)) return [];
    const player = asRecord(raw);
    const journey = asRecord(player.dungeon_journey);
    const room = asRecord(player.dungeon_room_v1);
    const paths = asList(room.exits).filter((exit): exit is string => typeof exit === "string" && !!exit);
    const active = typeof room.dungeon === "string" && typeof room.room === "string"
      ? room.dungeon + " · " + room.room : null;
    const completed = typeof journey.completed === "number" && Number.isSafeInteger(journey.completed)
      && journey.completed > 0 ? journey.completed : 0;
    const counts = asRecord(journey.completed_by_dungeon);
    const history = dungeons.flatMap(([key, name]) => {
      const count = counts[key];
      return typeof count === "number" && Number.isSafeInteger(count) && count > 0 ? [name + " × " + count] : [];
    });
    const companion = asRecord(player.companion);
    const sheets = asList(asRecord(player.sticker_sheets).chosen)
      .filter((sheet): sheet is string => typeof sheet === "string" && sheet.length > 0);
    const piles = asList(player.exile_piles).flatMap((item, index) => {
      const pile = asRecord(item);
      const up = pile.face_up_count;
      const down = pile.face_down_count;
      if (typeof up !== "number" || typeof down !== "number" || up < 0 || down < 0) return [];
      return ["Exile pile " + (index + 1) + " · " + up + " face up · " + down + " face down"];
    });
    const departed = asList(player.left).map(asRecord).flatMap(card =>
      !card.fd && typeof card.n === "string" && card.n !== "?" ? [card.n] : []);
    const titles = [
      !companion.fd && typeof companion.n === "string" && companion.n !== "?" && "Companion · " + companion.n,
      monarch === seat && "Monarch",
      initiative === seat && "Initiative",
      player.citys_blessing === true && "City’s blessing",
      player.enduring_story === true && "Enduring story",
    ].filter(Boolean);
    if (!titles.length && !active && !completed && !sheets.length && !piles.length && !departed.length) return [];
    return [{ seat, titles, active, paths, completed, history, sheets, piles, departed }];
  });
  const count = seats.reduce((sum, row) => sum + row.titles.length + Number(!!row.active) + Number(!!row.completed)
    + Number(!!row.sheets.length) + Number(!!row.piles.length) + Number(!!row.departed.length), Number(!!day) + Number(!!casting) + bands.length);
  if (!count) return null;

  return <>
    <button ref={trigger} type="button" data-testid="table-facts" className="table-facts-trigger" title="Table status"
      aria-label="Table status" aria-haspopup="dialog" popoverTarget={id}>
      <svg aria-hidden="true" width="16" height="16" viewBox="0 0 20 20" fill="none" stroke="currentColor"
        strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round">
        <path d="M4 18V3m0 1c4-4 8 2 13-1v9c-5 3-9-3-13 1"/>
      </svg>
      <span>{day ?? "Status"}</span>{count}
    </button>
    <section id={id} className="table-facts-panel" popover="auto" role="dialog" aria-label="Table status"
      tabIndex={-1} onKeyDown={event => {
        if (event.key !== "Escape" || event.defaultPrevented) return;
        event.preventDefault();
        event.stopPropagation();
        dismiss(event.currentTarget);
      }} onToggle={event => {
        if (event.newState === "open") event.currentTarget.focus({ preventScroll: true });
      }} onPointerDown={event => event.stopPropagation()} onWheel={event => event.stopPropagation()}>
      <header>
        <strong>Table status</strong>
        <button type="button" aria-label="Close table status" onClick={event => {
          const panel = event.currentTarget.closest<HTMLElement>("[popover]");
          if (panel) dismiss(panel);
        }}>×</button>
      </header>
      {day && <p>{day}</p>}
      {casting && <p>{casting}</p>}
      {bands.map((group, index) => <p key={index}>Attacking band {index + 1} · {group.map(ref =>
        typeof ref === "string" && members.has(ref) ? members.get(ref) : "Unavailable attacker").join(", ")}</p>)}
      {seats.map(({ seat, titles, active, paths, completed, history, sheets, piles, departed }) => (
        <div className="table-facts-seat" key={seat}>
          <SeatLabel seat={seat} />
          <div>
            {titles.length > 0 && <strong>{titles.join(" · ")}</strong>}
            {sheets.length > 0 && <p>Sticker sheets · {sheets.join(" / ")}</p>}
            {piles.map(pile => <p key={pile}>{pile}</p>)}
            {active && <p>{active}</p>}
            {active && paths.length > 0 && <small>Paths · {paths.join(" / ")}</small>}
            {departed.length > 0 && <details><summary>Left the game · {departed.length} known</summary>
              <ul>{departed.map((name, index) => <li key={index}>{name}</li>)}</ul>
            </details>}
            {completed > 0 && <p>Dungeons completed · {completed}</p>}
            {completed > 0 && history.length > 0 && <small>{history.join(" · ")}</small>}
          </div>
        </div>
      ))}
    </section>
  </>;
}
