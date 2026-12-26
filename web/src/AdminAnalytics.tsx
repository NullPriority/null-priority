import { useEffect, useState } from "react";
import { useAdminSnapshot } from "./useAdminSnapshot";
import { readStorageJson, writeStorageJson } from "./storageUtils";
import "./adminAnalytics.css";

const metrics = {
  games: ["Games started", "One game per table, counted on its start date."],
  decks: ["Decks created", "First saves only. Revisions and table submissions are excluded."],
  players: ["Daily players", "Distinct people seated in games starting each day."],
  lobbies: ["Lobbies created", "Tables opened, including those that never started."],
  completed: ["Games completed", "Finished games by final update date."],
  abandoned: ["Games abandoned", "Abandoned games by final update date."],
  revisions: ["Deck revisions", "Edits saved after a deck’s first revision."],
  accounts: ["New accounts", "New guest and linked accounts still on file."],
};
type Metric = keyof typeof metrics;
const keys = Object.keys(metrics) as Metric[];
type Day = Record<Metric, number> & { date: string };
type Widget = { metric: Metric; mode: "bars" | "line" };
type Layout = { days: number; widgets: Widget[] };
const defaults: Layout = { days: 30, widgets: [{metric:"games", mode:"line"}, {metric:"decks", mode:"bars"}] };
const periods = [7, 30, 90];
const shortDate = new Intl.DateTimeFormat(undefined, { timeZone: "UTC", month: "short", day: "numeric" });
const label = (day: Day) => shortDate.format(new Date(day.date + "T00:00:00Z"));
const number = (n: number) => n.toLocaleString(undefined, {maximumFractionDigits: 1});

function readLayout(id: string): Layout {
  const value = readStorageJson<Partial<Layout> | null>(id, null);
  if (value && typeof value === "object" && periods.includes(value.days as number) && Array.isArray(value.widgets) && value.widgets.length <= keys.length
    && value.widgets.every((w: unknown) => Boolean(w) && typeof w === "object" && keys.includes((w as Widget).metric) && ((w as Widget).mode === "line" || (w as Widget).mode === "bars"))
    && new Set(value.widgets.map((w: Widget) => w.metric)).size === value.widgets.length) return value as Layout;
  return defaults;
}

function Trend({ days, widget }: { days: Day[]; widget: Widget }) {
  const [index, select] = useState<number>();
  const { metric, mode } = widget;
  const values = days.map(day => day[metric]);
  const ceiling = Math.max(1, ...values);
  const selected = Math.min(index ?? days.length - 1, days.length - 1);
  const sum = values.reduce((total, value) => total + value, 0);
  const x = (i: number) => (i + .5) * 600 / days.length;
  const y = (n: number) => 139 - 130 * n / ceiling;
  return <>
    <div className="trend-reading">
      <div><strong>{number(metric === "players" ? sum / values.length : sum)}</strong>
        {metric === "players" ? "daily average" : "in period"}</div>
      <output>{label(days[selected])} · {number(values[selected])}</output>
    </div>
    <div className="trend-plot">
      <span>{number(ceiling)}</span>
      <svg viewBox="0 0 600 145" preserveAspectRatio="none" aria-hidden="true">
        {[9,74,139].map(row => <path key={row} d={"M0 " + row + "h600"} stroke="currentColor" opacity=".24"/>)}
        {mode === "line" ? <polyline points={values.map((v,i) => x(i)+","+y(v)).join(" ")}
          fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinejoin="round" vectorEffect="non-scaling-stroke"/> :
          values.map((v,i) => <rect key={i} x={x(i)-218/values.length} y={y(v)}
            width={436/values.length} height={139-y(v)} fill="currentColor" rx="2"/>)}
        <line x1={x(selected)} x2={x(selected)} y1={0} y2={142} stroke="var(--ink)" strokeDasharray="4 5"/>
        <circle cx={x(selected)} cy={y(values[selected])} r={5} fill="var(--ink)"/>
      </svg>
      <input type="range" min={0} max={days.length-1} value={selected} aria-label={"Inspect " + metrics[metric][0]}
        aria-valuetext={label(days[selected]) + ", " + number(values[selected])}
        onChange={event => select(Number(event.target.value))}
        onPointerMove={event => {
          if (event.pointerType !== "mouse") return;
          const rect = event.currentTarget.getBoundingClientRect();
          select(Math.max(0, Math.floor((event.clientX - rect.left) / rect.width * days.length)));
        }} />
    </div>
    <div className="trend-dates"><span>{label(days[0])}</span><span>{label(days[days.length-1])}</span></div>
    <details><summary>Daily values</summary>
      <div tabIndex={0} className="trend-list"><table aria-label={metrics[metric][0] + " by day"}>
        <thead><tr><th scope="col">Date (UTC)</th><th scope="col">Count</th></tr></thead>
        <tbody>{[...days].reverse().map(day => <tr key={day.date}><th scope="row">{day.date}</th>
          <td>{day[metric]}</td></tr>)}</tbody>
      </table></div>
    </details>
  </>;
}

export default function AdminAnalytics({ operator }: { operator: string }) {
  const storageKey = "np:analytics:v1:" + operator;
  const [layout, setLayout] = useState(() => readLayout(storageKey));
  const [saved, setSaved] = useState(true);
  const { data, error, refresh, busy } = useAdminSnapshot<{as_of: string; days: Day[]}>("/api/v1/admin/analytics");
  useEffect(() => {
    setSaved(writeStorageJson(storageKey, layout));
  }, [storageKey, layout]);
  const { widgets } = layout;
  const days = data?.days.slice(-layout.days);
  function change(next: Widget[]) { setLayout({...layout, widgets:next}); }
  function move(i: number, delta: number) {
    const next = widgets.slice();
    next.splice(i+delta, 0, ...next.splice(i, 1));
    change(next);
  }
  return <section className="admin-analytics" aria-label="Site analytics">
    <header>
      <div><h2>Site analytics</h2><p role="status">{busy ? "Refreshing…" : data &&
        <>Updated {new Date(data.as_of).toLocaleTimeString()} · Every 30 seconds</>}</p></div>
      <button type="button" className="secondary-button" onClick={refresh} disabled={busy}>Refresh</button>
    </header>
    <div className="analytics-tools">
      <label>Period<select value={layout.days} onChange={event => setLayout({...layout, days:Number(event.target.value)})}>
        {periods.map(period => <option key={period} value={period}>Last {period} days</option>)}
      </select></label>
      <label>Add chart<select value="" disabled={widgets.length === keys.length}
        onChange={event => change([...widgets, { metric:event.target.value as Metric, mode:"bars" }])}>
        <option value="" disabled>{widgets.length === keys.length ? "All charts shown" : "Choose a metric…"}</option>
        {keys.filter(key => !widgets.some(w => w.metric === key)).map(key =>
          <option key={key} value={key}>{metrics[key][0]}</option>)}
      </select></label>
      <button className="secondary-button" type="button" onClick={() => setLayout(defaults)}>Reset layout</button>
    </div>
    <p>UTC days, including today so far. Excludes practice, tutorials and automated players.
      {saved ? " Layout saved on this device." : " Layout changes are temporary on this device."}</p>
    {error && <p role="alert">Couldn’t load analytics. Check your access and refresh.</p>}
    {!widgets.length && <p>Choose a metric above to add a chart.</p>}
    <div className="analytics-grid">{widgets.map((widget, i) => {
      const [name, description] = metrics[widget.metric];
      return <article key={widget.metric} aria-label={name} className="admin-panel">
        <header><h3>{name}</h3>
          <div className="analytics-actions">
            <button type="button" aria-label={"Move " + name + " earlier"} disabled={!i} onClick={() => move(i, -1)}>←</button>
            <button type="button" aria-label={"Move " + name + " later"} disabled={i === widgets.length-1} onClick={() => move(i, 1)}>→</button>
            <button type="button" aria-label={"Remove " + name} onClick={() => change(widgets.filter(w => w !== widget))}>×</button>
          </div>
        </header>
        <p>{description}</p>
        <div className="chart-mode" role="group" aria-label={name + " chart type"}>
          {(["line","bars"] as const).map(mode => <button key={mode} type="button" aria-pressed={mode === widget.mode}
            onClick={() => change(widgets.map(w => w === widget ? {...widget, mode} : w))}>
            {mode === "line" ? "Line" : "Bars"}</button>)}
        </div>
        {days?.length ? <Trend key={layout.days} days={days} widget={widget} /> : null}
      </article>;
    })}</div>
  </section>;
}
