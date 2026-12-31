import { useLayoutEffect, useRef, useState } from "react";
import type { PlayerStats } from "./AdminPlayerStats";
import { mediumDateTimeFormat as time } from "./formatLabel";

export type Player = {
  profile?: string; stats?: PlayerStats; discord_linked?: boolean; name: string; online: boolean;
  first_login: string | null; last_seen: string | null; last_login: string | null;
};
const columns = {
  name: "Player", online: "Status", decks: "Decks", published: "Public", games: "Games",
  completed: "Completed", hosted: "Hosted", first_login: "First sign-in",
  last_login: "Last sign-in", last_seen: "Last seen",
};
type Column = keyof typeof columns;
const keys = Object.keys(columns) as Column[];
const initial = { query: "", online: false, activity: "", login: "", order: "last_seen" as Column, desc: true };
export type PlayerView = typeof initial & { scroll?: [number,number]; focus?: string };

function value(row: Player, field: Column) {
  if (field === "online") return Number(row.online);
  if (field === "name") return row.name;
  if (field === "first_login" || field === "last_seen" || field === "last_login") return row[field] ? Date.parse(row[field]) : -1;
  return row.stats?.[field] ?? 0;
}

function matches(row: Player, filters: PlayerView) {
  if (filters.online && !row.online) return false;
  if (!row.name.toLocaleLowerCase().includes(filters.query.trim().toLocaleLowerCase())) return false;
  if (filters.login && Boolean(row.discord_linked) !== (filters.login === "linked")) return false;
  if (filters.activity === "decks") return Boolean(row.stats?.decks);
  if (filters.activity === "public") return Boolean(row.stats?.published);
  if (filters.activity === "games") return Boolean(row.stats?.games);
  if (filters.activity === "new") return row.stats?.games === 0;
  return true;
}

function timestamp(date: string | null) {
  return date ? <time dateTime={date} title={date}>{time.format(new Date(date))}</time> : "Unknown";
}

export function AdminPlayers({ players, view, seconds }: {
  players: Player[]; view: {current: PlayerView | undefined}; seconds: number;
}) {
  const [filters, set] = useState<PlayerView>(() => view.current ?? initial);
  const scroll = useRef<HTMLDivElement>(null);
  const { order, desc } = filters;
  const selected = players.filter(row => matches(row, filters)).sort((a,b) => {
    if (order === "first_login" && Boolean(a.first_login) !== Boolean(b.first_login)) {
      return a.first_login ? -1 : 1;
    }
    const left = value(a, order), right = value(b, order);
    const diff = typeof left === "string" ? left.localeCompare(String(right)) : left - Number(right);
    return (desc ? -diff : diff) || a.name.localeCompare(b.name)
      || (a.profile ?? "").localeCompare(b.profile ?? "");
  });
  useLayoutEffect(() => {
    const previous = view.current;
    if (!scroll.current || !previous?.scroll) return;
    scroll.current.scrollTo(...previous.scroll);
    if (previous.focus) scroll.current.querySelector<HTMLAnchorElement>(
      '[data-profile="' + CSS.escape(previous.focus) + '"]')?.focus();
  }, [view]);
  function change(update: Partial<PlayerView>) {
    scroll.current?.scrollTo(0,0);
    view.current = { ...filters, ...update, scroll: undefined, focus: undefined };
    set(view.current);
  }
  function remember(profile?: string) {
    view.current = { ...filters, focus: profile, scroll:[scroll.current?.scrollLeft ?? 0,scroll.current?.scrollTop ?? 0] };
  }
  return <section className="admin-panel admin-players">
    <div className="monitor-heading">
      <h3>Players <small>{selected.length} of {players.length}</small></h3>
      <input type="search" aria-label="Find player" placeholder="Find player" value={filters.query}
        onChange={e => change({query:e.target.value})} />
      <select aria-label="Account type" value={filters.login} onChange={e => change({login:e.target.value})}>
        <option value="">All accounts</option><option value="linked">Discord linked</option><option value="guest">Guests</option>
      </select>
      <select aria-label="Activity filter" value={filters.activity} onChange={e => change({activity:e.target.value})}>
        <option value="">Any activity</option><option value="games">Has played</option><option value="new">No games yet</option>
        <option value="decks">Has decks</option><option value="public">Has public decks</option>
      </select>
      <label><input type="checkbox" checked={filters.online} onChange={e => change({online:e.target.checked})}/> Online only</label>
      <button type="button" className="secondary-button" onClick={() => change(initial)}>Reset</button>
    </div>
    <p>Select a player to open Accounts. Online means active within {seconds} seconds.
      First sign-in includes guest sessions. Unknown means no reliable first sign-in was recorded.
      Games exclude tutorials and practice. Times in {time.resolvedOptions().timeZone}.</p>
    {!selected.length ? <p>No matching players.</p> :
      <div className="monitor-scroll" ref={scroll} role="region" aria-label="Player presence" tabIndex={0}>
        <table><thead><tr>{keys.map(key => <th key={key} scope="col"
          aria-sort={order === key ? desc ? "descending" : "ascending" : undefined}>
          <button type="button" onClick={() => change({order:key, desc:order === key ? !desc : key !== "name"})}>
            {columns[key]} <span aria-hidden="true">{order === key ? desc ? "↓" : "↑" : "↕"}</span>
          </button>
        </th>)}</tr></thead><tbody>
          {selected.map((user,i) => <tr key={user.profile ?? i} onClick={event => {
            if (user.profile && !(event.target as Element).closest("a") && !window.getSelection()?.toString()) {
              event.currentTarget.querySelector("a")?.click();
            }
          }}>
            <td>{user.profile ? <a href={"#/admin/accounts/" + user.profile} data-profile={user.profile}
              onClick={() => remember(user.profile)}>{user.name}</a> : user.name}</td>
            <td className={user.online ? "monitor-online" : ""}>{user.online ? "● Online" : "Offline"}</td>
            <td>{user.stats?.decks ?? "—"}</td><td>{user.stats?.published ?? "—"}</td>
            <td>{user.stats?.games ?? "—"}</td><td>{user.stats?.completed ?? "—"}</td><td>{user.stats?.hosted ?? "—"}</td>
            <td>{timestamp(user.first_login)}</td><td>{timestamp(user.last_login)}</td><td>{timestamp(user.last_seen)}</td>
          </tr>)}
        </tbody></table>
      </div>}
  </section>;
}
