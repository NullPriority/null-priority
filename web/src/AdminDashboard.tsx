import { useState, type ReactNode } from "react";
import { ApiError, errorMessage, request } from "./api";
import "./adminDashboard.css";
import { difficultyName } from "./LocalAiDifficulty";
import type { LocalAiLevel } from "./api/types/rooms";
import { useAdminSnapshot } from "./useAdminSnapshot";
import { AdminPlayers, type PlayerView, type Player } from "./AdminPlayers";
import { mediumDateTimeFormat as date } from "./formatLabel";

type Usage = {
  estimated_tokens: number; tokens_per_turn: number; measured_tokens: number | null;
  cached_input_tokens: number | null; output_tokens: number | null; measured_calls: number | null; uncached_tokens: number | null;
};
type Settings = { model: string; reasoning_effort: string; ultrafast: boolean | null };
const kinds = { game: "Game pilot", primer: "Deck primer", review: "Deck review" };
type Activity = Omit<Usage, "tokens_per_turn"> & Settings & {
  kind: keyof typeof kinds; game_id: string | null; seat: string | null;
  label: string; at: string; matched: boolean;
};
type Controls = {
  closed: boolean; frozen: boolean; match_limit: number; slots_used: number; can_edit_match_limit: boolean;
  can_pause_matches: boolean; can_resume_matches: boolean;
  match_limit_upgrade_required?: boolean;
};
type Dashboard = {
  controls?: Controls;
  ai_activity: Activity[];
  as_of: string;
  online_window_seconds: number;
  totals: Record<"accounts"|"online"|"active"|"paused"|"lobbies"|"completed_24h"|"aborted_24h", number>;
  users: Player[];
  games: { id: string; status: string; format: string; seats: number; updated_at: string; revision: number; ai_seats: number;
    personal_seats?: number; local_ai_seats?: Record<string, LocalAiLevel> }[];
  lobbies: { id: string; host: string; format: string; visibility: string; occupied: number; seats: number; created_at: string }[];
  usage: (Usage & { game_id: string; ended_at: string; turns: number;
    seats: (Usage & Settings & { seat: string; calls: number; threads: number })[] })[];
  benchmark: string;
};

const number = new Intl.NumberFormat(undefined, { maximumFractionDigits: 1 }).format;
function time(value: string | null) {
  return value ? <time dateTime={value} title={value}>{date.format(new Date(value))}</time> : "Unknown";
}

function Rows({ title, headers, rows }: { title: string; headers: string[]; rows: ReactNode[][] }) {
  return <div className="monitor-scroll" role="region" aria-label={title} tabIndex={0}>
    <table><thead><tr>{headers.map(name => <th scope="col" key={name}>{name}</th>)}</tr></thead>
      <tbody>{rows.map((cells, i) => <tr key={i}>{cells.map((cell, j) =>
        <td key={headers[j]}>{cell}</td>)}</tr>)}</tbody></table>
  </div>;
}

function reported(n: number | null) {
  return n == null ? "Unknown" : number(n);
}

function pilots(game: Dashboard["games"][number]) {
  const local = Object.entries(game.local_ai_seats ?? {}).sort(([left], [right]) => left.localeCompare(right));
  const personal = game.personal_seats ?? 0;
  const codex = game.ai_seats - local.length - personal;
  return [
    ...local.map(([seat, level]) => `${seat} · Local AI (${difficultyName(level)})`),
    ...(personal ? [`Personal ×${personal}`] : []),
    ...(codex ? [game.local_ai_seats ? `Codex ×${codex}` : `AI ×${codex}`] : []),
  ].join(" / ") || "—";
}

function settings(row: Settings) {
  return [row.model || "Unknown", row.reasoning_effort || "Unknown",
    row.ultrafast == null ? "Unknown" : row.ultrafast ? "On" : "Off"];
}

const sectionTitles = {game:"Game pilots", primer:"Primers", review:"Deck reviews"};
const day = new Intl.DateTimeFormat(undefined, {dateStyle:"medium"});

function tokenTotals(rows: Activity[]) {
  let measured = 0, estimated = 0, missing = 0;
  for (const row of rows) {
    if (row.measured_tokens != null) measured += row.measured_tokens;
    else if (row.estimated_tokens > 0) estimated += row.estimated_tokens;
    else missing++;
  }
  const parts = [];
  if (measured || rows.some(r => r.measured_tokens === 0)) parts.push(number(measured) + " measured");
  if (estimated) parts.push(number(estimated) + " estimated");
  if (missing) parts.push(number(missing) + " unknown");
  return { measured, estimated, total: measured + estimated, label: parts.join(" · ") };
}

function groupActivity(entries: Activity[], key: (entry: Activity) => string) {
  const rows = new Map<string, Activity[]>();
  for (const entry of entries) {
    const name = key(entry);
    if (!rows.has(name)) rows.set(name, []);
    rows.get(name)!.push(entry);
  }
  return Array.from(rows, ([name, items]) => ({name, items, ...tokenTotals(items)}));
}

function ActivityChart({title, rows, daily = false}: {
  title: string; rows: ReturnType<typeof groupActivity>; daily?: boolean;
}) {
  const peak = rows.reduce((max, item) => Math.max(max, item.total), 1);
  return <figure className="usage-chart" aria-label={title}>
    <figcaption>{title}</figcaption>
    <div tabIndex={0} className={daily ? "usage-days" : "usage-ranking"}>
      {rows.map(({name, label, measured, estimated}, index) =>
        <div key={index} className="usage-item" title={name + " · " + label}>
          <span>{name}</span>
          <div className="usage-track" aria-hidden="true">
            <i style={{flexBasis: (measured / peak * 100) + "%"}}/>
            <i style={{flexBasis: (estimated / peak * 100) + "%"}}/>
          </div>
          <strong>{label}</strong>
        </div>)}
    </div>
  </figure>;
}

function ActivitySection({kind, rows}: {kind: Activity["kind"]; rows: Activity[]}) {
  const title = sectionTitles[kind];
  const days = groupActivity(rows, row => day.format(new Date(row.at)));
  const models = groupActivity(rows, row => settings(row).slice(0,2).join(" · ")).sort((a,b) => b.total - a.total);
  return <section className="admin-panel" aria-label={title}>
    <h3>{title} <small>{rows.length} {kind === "game" ? "threads" : "tasks"}</small></h3>
    {!rows.length ? <p>No matching activity.</p> : <>
      <p>{tokenTotals(rows).label}</p>
      <div className="usage-pair">
        <ActivityChart title={title + " by active day"} daily rows={days.slice().reverse()}/>
        <ActivityChart title="Model and reasoning effort" rows={models}/>
      </div>
      {kind !== "game" && <ActivityChart title={"Tokens per " + (kind === "review" ? "review" : "primer")}
        rows={rows.map(row => ({name:row.label + " · " + date.format(new Date(row.at)), items:[row], ...tokenTotals([row])}))}/>}
      <p>Expand a day for individual {kind === "game" ? "pilot threads, including unmatched chats" : "tasks"}.</p>
      {days.map(({name, items, label}) => <details key={name} className="monitor-activity">
        <summary><span>{name}</span><span>{items.length} {items.length === 1 ? "entry" : "entries"}</span>
          <strong>{label}</strong></summary>
        <Rows title={title + " · " + name} headers={["Activity", "Time", "Link", "Game", "Seat", "Model", "Reasoning", "Ultrafast", "Reports", "Raw", "Uncached", "Cached input", "Output", "Estimated"]}
          rows={items.map(row => [row.label, time(row.at), row.matched ? "Matched" : "Unmatched",
            row.game_id ? <span title={row.game_id}>{row.game_id.slice(0,8)}</span> : "—",
            row.seat || "—", ...settings(row), reported(row.measured_calls), ...breakdown(row)])}/>
      </details>)}
    </>}
  </section>;
}

function TokenUsage({data}: {data: Dashboard}) {
  const [kind, setKind] = useState("");
  const [days, setDays] = useState("");
  const cutoff = days ? Date.parse(data.as_of) - Number(days) * 86400000 : -Infinity;
  const activities = (data.ai_activity ?? []).filter(row => Date.parse(row.at) >= cutoff)
    .sort((a,b) => Date.parse(b.at) - Date.parse(a.at));
  return <>
    <div className="monitor-heading">
      <span className="usage-key">Measured</span><span className="usage-key estimate">Estimated</span>
      <select aria-label="Activity type" value={kind} onChange={e => setKind(e.target.value)}>
        <option value="">All activities</option>
        {Object.entries(sectionTitles).map(([id,label]) => <option key={id} value={id}>{label}</option>)}
      </select>
      <select aria-label="Activity period" value={days} onChange={e => setDays(e.target.value)}>
        <option value="">All available dates</option>
        <option value="1">Last 24 hours</option><option value="7">Last 7 days</option><option value="30">Last 30 days</option>
      </select>
    </div>
    <p>Dates use {date.resolvedOptions().timeZone}. Each chart uses its own scale. Totals exclude unknown usage.
      Unmatched threads have no confirmed game link and only count in thread charts.</p>
    {(!kind || kind === "game") && <>
      <TurnTrend games={data.usage.filter(game => Date.parse(game.ended_at) >= cutoff)}/>
      <ActivitySection kind="game" rows={activities.filter(row => row.kind === "game")}/>
      <TokenHistory data={{...data,usage:data.usage.filter(game => Date.parse(game.ended_at) >= cutoff)}}/>
    </>}
    {(["primer","review"] as const).map(id => (!kind || kind === id) &&
      <ActivitySection key={id} kind={id} rows={activities.filter(row => row.kind === id)}/>)}
  </>;
}

function breakdown(row: Omit<Usage, "tokens_per_turn">) {
  return row.measured_tokens == null
    ? ["—", "—", "—", "—", row.estimated_tokens ? number(row.estimated_tokens) : "Unknown"]
    : [number(row.measured_tokens), reported(row.uncached_tokens), reported(row.cached_input_tokens),
       reported(row.output_tokens), "—"];
}

function perTurn(row: Usage) {
  return row.measured_tokens == null && !row.estimated_tokens ? "Unknown" : reported(row.tokens_per_turn);
}

function TurnTrend({ games }: {games: Dashboard["usage"]}) {
  const [metric, select] = useState("raw");
  const [pilotCount, filter] = useState("");
  const rows = games.filter(g => !pilotCount || g.seats.length === Number(pilotCount))
    .sort((a,b) => Date.parse(a.ended_at)-Date.parse(b.ended_at)).map(g => {
      const calls = g.measured_calls;
      const quantity = metric === "fresh" ? g.uncached_tokens : metric === "calls" ? calls || null : g.measured_tokens;
      const divisor = metric === "size" ? calls : metric === "pilot" ? g.turns * g.seats.length : g.turns;
      return {g, value: quantity == null || !divisor ? null : quantity/divisor};
    });
  const peak = rows.reduce((v, r) => Math.max(v, r.value ?? 0), 1);
  const latest = rows.at(-1)?.value, previous = rows.at(-2)?.value;
  const delta = previous && latest != null ? (latest / previous - 1) * 100 : null;
  return <section className="admin-panel">
    <div className="monitor-heading"><h3>Turn trends</h3>
      <select aria-label="Turn metric" value={metric} onChange={e=>select(e.target.value)}>
        <option value="raw">Total tokens / turn</option><option value="fresh">Uncached tokens / turn</option>
        <option value="calls">Reports / turn</option><option value="size">Tokens / report</option>
        <option value="pilot">Tokens / pilot / turn</option>
      </select>
      <select aria-label="Pilot count" value={pilotCount} onChange={e=>filter(e.target.value)}>
        <option value="">All pilot counts</option>
        {Array.from(new Set(games.map(g=>g.seats.length))).sort().map(n=>
          <option key={n} value={n}>{n} AI {n===1?"seat":"seats"}</option>)}
      </select>
    </div>
    <p>One bar per completed game, oldest first. A turn is one player’s turn. Missing measurements are marked —.</p>
    {latest != null && <strong>Latest {number(latest)}{delta != null &&
      " · " + number(Math.abs(delta)) + "% " + (delta < 0 ? "lower" : delta > 0 ? "higher" : "change") + " vs previous game"}</strong>}
    <figure className="usage-chart" aria-label="Measured turn trends">
      <div className="usage-days" tabIndex={0}>
        {rows.map(({g,value})=><div key={g.game_id} className="usage-item" title={g.game_id}>
          <span>{new Date(g.ended_at).toLocaleDateString(undefined,{month:"short",day:"numeric"})}</span>
          <div className="usage-track" aria-hidden="true"><i style={{flexBasis:((value ?? 0)/peak*100)+"%"}}/></div>
          <strong>{value==null?"—":number(value)}</strong>
          <span>{g.turns} turns · {g.seats.length} AI</span>
        </div>)}
      </div>
    </figure>
  </section>;
}

function TokenHistory({ data }: { data: Dashboard }) {
  const peak = Math.max(1, ...data.usage.map(game => game.tokens_per_turn ?? 0));

  return <section className="admin-panel">
    <h3>Completed games <small>Tokens per turn</small></h3>
    <p>{data.benchmark}</p>
    <p>Raw includes cached input. Uncached excludes it. Reports count provider responses with usage, which can be fewer than reserved calls.</p>
    {!data.usage.length ? <p>No completed Codex games yet.</p> : <>
      <p>Newest first. Bars compare tokens per turn across these games. Green shows measured usage. Gold shows estimates. Expand a game for seat totals.</p>
      {data.usage.map(game => <details key={game.game_id}>
        <summary data-estimated={game.measured_tokens === null || undefined}>
          <span title={game.game_id}>{time(game.ended_at)} · {game.game_id.slice(0,8)}</span>
          <span>{number(game.turns)} turns · {game.measured_tokens == null ? (game.estimated_tokens ? "Estimated " + number(game.estimated_tokens) : "Usage unknown") : "Measured " + number(game.measured_tokens)}</span>
          <span className="monitor-bar"><i style={{width: (game.tokens_per_turn / peak * 100) + "%"}}/></span>
          <strong>{perTurn(game)} / turn</strong>
        </summary>
        <Rows title={"Seat estimates for " + game.game_id} headers={["Seat", "Model", "Reasoning", "Ultrafast", "Calls", "Reports", "Threads", "Raw", "Uncached", "Cached input", "Output", "Estimated", "Per turn"]}
          rows={[[<strong>Game</strong>, game.game_id.slice(0,8), "—", "—", number(game.seats.reduce((sum,s) => sum+s.calls,0)), reported(game.measured_calls),
            number(game.seats.reduce((sum,s) => sum+s.threads,0)), ...breakdown(game), perTurn(game)],
            ...game.seats.map(s => [s.seat, ...settings(s), number(s.calls), reported(s.measured_calls), number(s.threads), ...breakdown(s), perTurn(s)])]}/>
      </details>)}
    </>}
  </section>;
}

function SiteControls({state, refresh, invalidate}: {
  state: Controls; refresh: () => void; invalidate: () => void;
}) {
  const [pending, setPending] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const [message, setMessage] = useState("");
  const [draft, setDraft] = useState<string>();
  const [saved, setSaved] = useState<number>();
  const limit = Number(draft ?? state.match_limit);
  const valid = Number.isInteger(limit) && limit > 0 && limit <= 2147483647;
  // The server checks the direction of the change, including a retry of an existing hold.
  const allowed = (enabled: boolean) => (enabled ? state.can_pause_matches : state.can_resume_matches) === true;
  const canChangeStarts = allowed(!state.closed);
  const canChangeHold = allowed(!state.frozen);
  const canRetry = state.frozen && allowed(true);
  const canManage = canChangeStarts || canChangeHold || canRetry || state.can_edit_match_limit;
  async function saveLimit() {
    if (pending || !state.can_edit_match_limit || !valid || limit === state.match_limit) return;
    setPending(true);
    setMessage("");
    try {
      const result = await request<{match_limit: number}>("/api/v1/admin/match-limit", {
        method: "PUT", body: JSON.stringify({match_limit: limit}),
      });
      setSaved(result.match_limit);
      setDraft(undefined);
      refresh();
    } catch (e) {
      if (e instanceof ApiError && (e.status === 401 || e.status === 403)) return invalidate();
      setMessage(errorMessage(e, "Could not save the game limit."));
    } finally { setPending(false); }
  }
  async function change(control: "closed" | "frozen", enabled: boolean) {
    if (pending || !allowed(enabled)) return;
    if (control === "frozen" && enabled && !window.confirm("Pause all active matches and block starts and resumes?")) return;
    setPending(true);
    setMessage("");
    try {
      const result = await request<{failed: string[]}>("/api/v1/admin/site-controls", {
        method: "PUT", body: JSON.stringify({control, enabled}),
      });
      if (result.failed.length) setMessage(`Hold enabled. Could not pause ${result.failed.length} matches. Retry the pause.`);
      refresh();
    } catch (e) {
      if (e instanceof ApiError && (e.status === 401 || e.status === 403)) return invalidate();
      setMessage(errorMessage(e, "Could not update match controls."));
    } finally { setPending(false); }
  }
  const full = state.slots_used >= state.match_limit;
  return <section className="admin-panel admin-site-controls" aria-label="Match controls" data-restricted={state.closed || state.frozen || full}>
    <div className="monitor-heading">
      <h3>Match controls</h3>
      {canManage && <button type="button" className="secondary-button" aria-expanded={expanded} aria-controls="site-control-actions"
        onClick={() => setExpanded(value => !value)}>{expanded ? "Hide controls" : "Manage all matches"}</button>}
    </div>
    <p role="status">{state.frozen ? "Emergency hold. Starts and resumes are blocked. Releasing the hold lets players resume manually."
      : state.closed ? "New lobbies and starts are disabled. Existing matches can continue."
      : full ? "No slots available for new matches." : "Matches are open."}</p>
    <p>{state.slots_used > state.match_limit
      ? `${state.slots_used} games exceed the current limit of ${state.match_limit}.`
      : `${state.slots_used} of ${state.match_limit} game slots in use.`} Active and paused games count, including practice games.</p>
    {state.match_limit_upgrade_required && <p>Upgrade the server database to change the game limit.</p>}
    {canManage && <div hidden={!expanded} id="site-control-actions">
      {state.can_edit_match_limit && <form className="admin-match-limit" onSubmit={event => {
        event.preventDefault();
        void saveLimit();
      }}>
        <label htmlFor="match-limit">Maximum simultaneous games</label>
        <input id="match-limit" type="number" min={1} max={2147483647} step={1} required inputMode="numeric"
          aria-describedby="match-limit-help" aria-invalid={!valid} disabled={pending}
          value={draft ?? state.match_limit} onChange={event => {
            setDraft(event.target.value);
            setMessage("");
            setSaved(undefined);
          }}/>
        <button type="submit" className="secondary-button"
          disabled={pending || !valid || limit === state.match_limit}>Save limit</button>
        <p id="match-limit-help">{!valid ? "Enter a whole number from 1 to 2,147,483,647."
          : "Existing games continue. Hosts need an available slot to create a lobby or start a game."}</p>
        {saved === state.match_limit && <p role="status">Game limit saved.</p>}
      </form>}
      <p>These controls affect every table on this server.</p>
      <div className="admin-actions">
        {canChangeStarts && <button type="button" className="secondary-button" disabled={pending} onClick={() => void change("closed", !state.closed)}>
          {state.closed ? "Lift start restriction" : "Disable new matches"}</button>}
        {canChangeHold && <button type="button" className="admin-danger" disabled={pending} onClick={() => void change("frozen", !state.frozen)}>
          {state.frozen ? "Release pause" : "Pause all matches"}</button>}
        {canRetry && <button type="button" className="admin-danger" disabled={pending} onClick={() => void change("frozen", true)}>Retry pause</button>}
      </div>
    </div>}
    {canManage && message && <p role="alert">{message}</p>}
  </section>;
}

type DashboardProps = {tokens: boolean; playerView: {current: PlayerView | undefined}};

export default function AdminDashboard(props: DashboardProps) {
  const [generation, setGeneration] = useState(0);
  // A denied write invalidates the entire snapshot, including an in-flight poll.
  function invalidate() {
    props.playerView.current = undefined;
    setGeneration(value => value + 1);
  }
  return <DashboardSnapshot key={generation} {...props} invalidate={invalidate} rechecking={generation > 0}/>;
}

function DashboardSnapshot({tokens, playerView, invalidate, rechecking}: DashboardProps & {
  invalidate: () => void; rechecking: boolean;
}) {
  const { data, error, busy, refresh } = useAdminSnapshot<Dashboard>("/api/v1/admin/dashboard");
  const totals = data?.totals;
  return <section className="admin-monitor" aria-label={tokens ? "Token usage" : "Dashboard"}>
    <div className="monitor-heading">
      <h2>{tokens ? "Token usage" : "Site activity"}</h2>
      <span role="status">{busy ? "Refreshing…" : data && <>Updated {time(data.as_of)} · Every 30 seconds</>}</span>
      <button type="button" className="secondary-button" disabled={busy} onClick={refresh}>Refresh</button>
    </div>
    {rechecking && busy && !data && <p role="alert">The change was denied. Checking your access…</p>}
    {error && <p role="alert">Couldn’t load site activity. Check your access and try refreshing.</p>}
    {data && tokens && <TokenUsage data={data}/> }
    {data && !tokens && totals && <>
      <div className="monitor-totals">
        <div><span>Online</span><strong>{number(totals.online)}</strong>of {number(totals.accounts)} accounts</div>
        <div><span>Active games</span><strong>{number(totals.active)}</strong>{number(totals.paused)} paused</div>
        <div><span>Open lobbies</span><strong>{number(totals.lobbies)}</strong>Waiting for players</div>
        <div><span>Completed · 24h</span><strong>{number(totals.completed_24h)}</strong>{number(totals.aborted_24h)} abandoned</div>
      </div>
      {/* Discard drafts, messages and expansion state when a poll changes permissions. */}
      {data.controls && <SiteControls state={data.controls} refresh={refresh} invalidate={invalidate}
        key={[data.controls.can_pause_matches, data.controls.can_resume_matches, data.controls.can_edit_match_limit].join("/")}/>}
      <AdminPlayers players={data.users} view={playerView} seconds={data.online_window_seconds} />
      <section className="admin-panel">
        <h3>Games in progress</h3>
        {data.games.length ? <Rows title="Games in progress" headers={["Game","Format","Status","Seats","Automated seats","Revision","Updated"]}
          rows={data.games.map(g => [<span title={g.id}>{g.id.slice(0,8)}</span>, g.format, g.status, g.seats, pilots(g), g.revision, time(g.updated_at)])}/> : <p>No active or paused games.</p>}
      </section>
      <section className="admin-panel">
        <h3>Open lobbies</h3>
        {data.lobbies.length ? <Rows title="Open lobbies" headers={["Host","Format","Visibility","Occupied","Opened"]}
          rows={data.lobbies.map(l => [<span title={l.id}>{l.host}</span>,l.format,l.visibility,l.occupied+" / "+l.seats,time(l.created_at)])}/> : <p>No open lobbies.</p>}
      </section>
    </>}
  </section>;
}
