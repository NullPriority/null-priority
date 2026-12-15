import { useEffect, useMemo, useState, type CSSProperties } from "react";
import { ApiError, request } from "./api";
import "./game-performance.css";

type Match = { id: string; status: string; created_at: string; recorded: number };
type Stack = { frames: string[]; samples: number };
type Span = { name: string; wall_ms: number; cpu_ms?: number; spans?: Span[] };
type Phase = Span & { mapped_samples?: number; unmapped_samples: number; stacks: Stack[] };
type Event = { id: number; turn: number; revision: number; kind: string; at_ms: number;
  wall_ms: number; queue_ms: number; phases: Phase[];
  response?: {
    automated: boolean;
    browser_ms: number;
    ready_to_receive_ms: number;
    browser_render_ms?: number;
    server_to_stream_ms?: number;
    stream_schedule_ms?: number;
    stream_observation_ms?: number;
    stream_preparation_ms?: number;
    request_intake_ms?: number;
  };
};
type Page = { events: Event[]; next_before: number | null };
type Node = { label: string; ms: number; cpu?: number; children: Map<string, Node> };
type GraphMode = "measured" | "sampled";
type Block = { node: Node; path: string[]; depth: number; start: number; width: number };
function streamStages(response?: Event["response"]): string | undefined {
  const { stream_schedule_ms: schedule, stream_observation_ms: observation, stream_preparation_ms: setup } = response ?? {};
  if (schedule === undefined || observation === undefined || setup === undefined) return;
  return `Before stream ${duration(schedule)} · Actor observation ${duration(observation)} · Stream setup ${duration(setup)}`;
}

function deliveryEstimate(response?: Event["response"]): number | undefined {
  if (!response) return undefined;
  const { server_to_stream_ms: stream, browser_render_ms: render, request_intake_ms: intake } = response;
  if (stream === undefined || render === undefined || intake === undefined) return undefined;
  const remaining = response.ready_to_receive_ms - stream - render - response.browser_ms - intake;
  return remaining >= 0 ? remaining : undefined;
}

const endpoint = "/api/v1/admin/game-performance";
const eventNames: Record<string, string> = {
  command: "Command", observe: "View update", poll: "Scheduled work",
  loop_shortcut: "Loop analysis", loop_discovery: "Background loop certification",
  loop_preparation: "Loop preparation", execute_loop_shortcut: "Loop execution",
};
const statusNames: Record<string, string> = { active: "In progress", complete: "Complete", paused: "Paused", aborted: "Ended" };
const millis = new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 });
const date = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });

function duration(ms: number) {
  return ms >= 1000 ? millis.format(ms / 1000) + " s" : millis.format(ms) + " ms";
}

function add(parent: Node, labels: string[], ms: number): Node {
  for (const label of labels) {
    const child = parent.children.get(label) ?? { label, ms: 0, children: new Map() };
    child.ms += ms;
    parent.children.set(label, child);
    parent = child;
  }
  return parent;
}

function addMeasurement(parent: Node, span: Span) {
  const node = add(parent, [span.name], span.wall_ms);
  if (span.cpu_ms !== undefined) node.cpu = (node.cpu ?? 0) + span.cpu_ms;
  for (const child of span.spans ?? []) addMeasurement(node, child);
}

function aggregate(events: Event[], mode: GraphMode): Node {
  const root: Node = { label: "Server work", ms: 0, children: new Map() };
  for (const event of events) {
    root.ms += event.queue_ms + event.wall_ms;
    if (event.queue_ms > 0) add(root, ["Queue wait"], event.queue_ms);
    for (const phase of event.phases) {
      if (!phase.wall_ms) continue;
      if (mode === "measured") {
        addMeasurement(root, phase);
        continue;
      }
      const kept = phase.stacks.reduce((count, stack) => count + stack.samples, 0);
      const mapped = phase.mapped_samples ?? kept; // Original profiles kept every mapped observation.
      const total = mapped + phase.unmapped_samples;
      if (!total) {
        add(root, [phase.name], phase.wall_ms);
        continue;
      }
      for (const stack of phase.stacks) {
        add(root, [phase.name, ...stack.frames], phase.wall_ms * (mapped / total) * (stack.samples / kept));
      }
      if (phase.unmapped_samples) {
        add(root, [phase.name, "Unmapped samples"], phase.wall_ms * phase.unmapped_samples / total);
      }
    }
  }
  return root;
}

function layout(tree: Node, rootPath: string[]): Block[] {
  if (!tree.ms) return [];
  const result: Block[] = [];
  function addBlock(node: Node, path: string[], depth: number, start: number) {
    const width = node.ms / tree.ms * 100;
    if (width < 0.22 || depth >= 25) return;
    result.push({ node, path, depth, start, width });
    let offset = start;
    for (const child of [...node.children.values()].sort((one, two) => two.ms - one.ms)) {
      addBlock(child, [...path, child.label], depth + 1, offset);
      offset += child.ms / tree.ms * 100;
    }
  }
  addBlock(tree, rootPath, 0, 0);
  return result;
}

function hue(label: string) {
  let sum = 0;
  for (const value of label) sum = (sum * 31 + value.charCodeAt(0)) % 360;
  return sum;
}

function Flamegraph({ events }: { events: Event[] }) {
  const [focus, setFocus] = useState<string[]>([]);
  const [query, setQuery] = useState("");
  const [mode, setMode] = useState<GraphMode>("measured");
  const tree = useMemo(() => aggregate(events, mode), [events, mode]);
  const focused = focus.reduce<Node | undefined>((current, label) => current?.children.get(label), tree) ?? tree;
  const activePath = focused === tree ? [] : focus;
  const blocks = useMemo(() => layout(focused, activePath), [focused, activePath]);
  const levels = Math.max(0, ...blocks.map(block => block.depth));
  const coverage = useMemo(() => {
    let mapped = 0, kept = 0, missing = 0;
    for (const event of events) for (const phase of event.phases) {
      const count = phase.stacks.reduce((sum, row) => sum + row.samples, 0);
      mapped += phase.mapped_samples ?? count;
      kept += count;
      missing += phase.unmapped_samples;
    }
    return { mapped, kept, missing };
  }, [events]);
  const search = query.trim().toLowerCase();
  if (!blocks.length) return <p>No measurable server work in this selection.</p>;

  return <section className="game-flamegraph" aria-labelledby="game-flamegraph-heading">
    <h3 id="game-flamegraph-heading">Flamegraph</h3>
    <div className="game-performance-tools">
      <label>Breakdown<select value={mode} onChange={event => {
        setMode(event.target.value === "sampled" ? "sampled" : "measured"); setFocus([]);
      }}>
        <option value="measured">Measured calls</option>
        <option value="sampled">Sampled Python stacks</option>
      </select></label>
      <label>Highlight a function<input type="search" value={query} onChange={event => setQuery(event.target.value)}
        placeholder="Module or function" /></label>
      <button type="button" className="secondary-button" disabled={!activePath.length} onClick={() => setFocus([])}>Reset zoom</button>
    </div>
    <p className="game-performance-path" aria-live="polite">
      {activePath.length ? activePath.join(" › ") : "All selected work"} · {duration(focused.ms)} elapsed
      {focused.cpu !== undefined && <> · {millis.format(focused.cpu)} ms running on its thread
        · {millis.format(Math.max(0, focused.ms - focused.cpu))} ms off-thread or waiting</>}
    </p>
    {mode === "sampled" && <p>Selected work · {coverage.kept} retained of {coverage.mapped} mapped observations
      {" · "}{coverage.missing} unmapped. Widths estimate elapsed time within each phase.</p>}
    <div className="game-flamegraph-plot" role="group" aria-label="Interactive server performance flamegraph"
      style={{ "--stack-rows": levels + 1 } as CSSProperties}>
      {blocks.map(({ node, path, depth, start, width }) => {
        const text = node.label + " · " + millis.format(node.ms) + " ms";
        const detail = node.cpu === undefined ? text : text + " elapsed · " + millis.format(node.cpu) + " ms thread CPU";
        return <button key={JSON.stringify(path)} type="button" className="game-flame-frame" title={detail}
          aria-label={text} data-dim={search && !node.label.toLowerCase().includes(search) ? true : undefined}
          style={{ "--frame-left": start + "%", "--frame-width": width + "%",
            "--frame-row": levels - depth, "--frame-hue": hue(path[0] ?? node.label) } as CSSProperties}
          onClick={() => setFocus(path)}>{text}</button>;
      })}
    </div>
    <details className="game-performance-help">
      <summary>Reading the flamegraph</summary>
      <p>Width shows elapsed time. Select a block to zoom. Time outside the current thread includes I/O, locks,
        scheduler delays and work on other threads. Sampled stacks estimate where Python spent each phase.
        Time inside native calls remains part of its measured phase.</p>
    </details>
  </section>;
}

export default function GamePerformancePanel() {
  const [matches, setMatches] = useState<Match[]>();
  const [unavailable, setUnavailable] = useState(false);
  const [game, setGame] = useState("");
  const [reload, setReload] = useState(0);
  const [before, setBefore] = useState<number | null>(null);
  const [page, setPage] = useState<Page>();
  const [selected, setSelected] = useState<number>();
  const [kind, setKind] = useState("");
  const [turn, setTurn] = useState<number>();
  const [problem, setProblem] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    void request<{ games: Match[] }>(endpoint, { signal: controller.signal, cache: "no-store" }).then(result => {
      if (controller.signal.aborted) return;
      setMatches(result.games);
      setGame(current => current || (result.games.find(row => row.recorded > 0) ?? result.games[0])?.id || "");
    }).catch(error => {
      if (controller.signal.aborted) return;
      if (error instanceof ApiError && (error.status === 401 || error.status === 403)) setUnavailable(true);
      else setProblem("Couldn’t load game performance profiles.");
    });
    return () => controller.abort();
  }, [reload]);

  useEffect(() => {
    if (!game || unavailable) return;
    const controller = new AbortController();
    const url = endpoint + "/" + encodeURIComponent(game) + (before === null ? "" : "?before=" + before);
    void request<Page>(url, { signal: controller.signal, cache: "no-store" }).then(result => {
      if (!controller.signal.aborted) setPage(result);
    }).catch(error => {
      if (controller.signal.aborted) return;
      if (error instanceof ApiError && (error.status === 401 || error.status === 403)) setUnavailable(true);
      else setProblem("Couldn’t load performance for this game.");
    });
    return () => controller.abort();
  }, [game, before, reload, unavailable]);

  const turns = [...new Set(page?.events.map(event => event.turn))].sort((one, two) => two - one);
  const visible = useMemo(() => (page?.events ?? []).filter(event =>
    (!kind || event.kind === kind) && (turn === undefined || event.turn === turn)), [page, kind, turn]);
  const current = useMemo(() => selected === undefined ? visible : visible.filter(event => event.id === selected),
    [visible, selected]);
  const totals = current.reduce((total, event) => ({
    work: total.work + event.wall_ms, queue: total.queue + event.queue_ms,
  }), { work: 0, queue: 0 });
  const slowest = visible.reduce<Event | undefined>((largest, event) => (
    !largest || event.wall_ms + event.queue_ms > largest.wall_ms + largest.queue_ms ? event : largest
  ), undefined);

  function go(next: number | null) {
    setBefore(next);
    setTurn(undefined);
    setPage(undefined);
    setSelected(undefined);
    setProblem("");
  }

  return <section className="game-performance" aria-labelledby="game-performance-heading">
    <h2 id="game-performance-heading">Game performance</h2>
    {unavailable ? <p role="status">You don’t have access to game performance.</p> : <>
    {problem && <p role="alert">{problem}</p>}
    {!matches && !problem && <p role="status">Loading game performance…</p>}
    {matches?.length ? <div className="game-performance-tools game-performance-filters">
      <label>Game<select value={game} onChange={event => { go(null); setGame(event.target.value); setKind(""); }}>
        {matches.map(row => <option key={row.id} value={row.id}>
          {date.format(new Date(row.created_at))} · {statusNames[row.status] ?? "Saved"} · {row.recorded} captured
        </option>)}
      </select></label>
      <label>Activity<select value={kind} onChange={event => { setKind(event.target.value); setSelected(undefined); }}>
        <option value="">All activity</option>
        {Object.entries(eventNames).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </select></label>
      {turns.length > 0 && <label>Turn<select value={turn ?? ""} onChange={event => {
        setTurn(event.target.value ? Number(event.target.value) : undefined); setSelected(undefined);
      }}>
        <option value="">All turns shown</option>
        {turns.map(value => <option key={value} value={value}>{value === 0 ? "Opening hands" : "Turn " + value}</option>)}
      </select></label>}
      <button type="button" className="secondary-button" onClick={() => { go(null); setReload(value => value + 1); }}>Refresh</button>
    </div> : matches && <p>Game profiles appear after server work is captured.</p>}
    {game && !page && !problem && <p role="status">Loading captured activity…</p>}
    {page?.events.length === 0 && <p>This game has no captured performance data.</p>}
    {!!page?.events.length && <>
      <div className="game-performance-selection">
        <label>Flamegraph selection<select value={selected === undefined ? "" : String(selected)}
          onChange={event => setSelected(event.target.value ? Number(event.target.value) : undefined)}>
          <option value="">All captured activity ({visible.length})</option>
          {visible.map(event => <option key={event.id} value={event.id}>
            Turn {event.turn} · {eventNames[event.kind] ?? event.kind} · {duration(event.wall_ms + event.queue_ms)}
          </option>)}
        </select></label>
        {slowest && <button type="button" className="secondary-button" onClick={() => setSelected(slowest.id)}>
          Select slowest capture
        </button>}
      </div>
      <dl className="game-performance-totals">
        <div><dt>Captures selected</dt><dd>{current.length}</dd></div>
        <div><dt>Server work</dt><dd>{duration(totals.work)}</dd></div>
        <div><dt>Queue wait</dt><dd>{duration(totals.queue)}</dd></div>
      </dl>
      <Flamegraph key={game + "/" + (before ?? "latest") + "/" + kind + "/" + (turn ?? "all") + "/" + (selected ?? "all") + "/" + reload} events={current} />
      <details>
        <summary>Recorded activity</summary>
        <div className="game-performance-activity">
          <table><thead><tr><th>Time</th><th>Turn</th><th>Activity</th><th>Queue</th><th>Server work</th><th>Decision wait</th><th>Server to stream</th><th>Browser render</th><th>Browser to submit</th><th>HTTP intake</th><th>Delivery estimate</th></tr></thead>
            <tbody>{visible.map(event => {
              const delivery = deliveryEstimate(event.response);
              return <tr key={event.id}>
                <td><time dateTime={new Date(event.at_ms).toISOString()}>{new Date(event.at_ms).toLocaleTimeString()}</time></td>
                <td>{event.turn}</td>
                <td><button type="button" className="link-button" onClick={() => setSelected(event.id)}>
                  {eventNames[event.kind] ?? event.kind}
                </button></td>
                <td>{millis.format(event.queue_ms)} ms</td>
                <td>{millis.format(event.wall_ms)} ms</td>
                <td>{event.response ? duration(event.response.ready_to_receive_ms) : "—"}</td>
                <td title={streamStages(event.response)}>{event.response?.server_to_stream_ms === undefined ? "—" : duration(event.response.server_to_stream_ms)}</td>
                <td>{event.response?.browser_render_ms === undefined ? "—" : duration(event.response.browser_render_ms)}</td>
                <td>{event.response ? `${duration(event.response.browser_ms)} · ${event.response.automated ? "Automatic" : "Player"}` : "—"}</td>
                <td>{event.response?.request_intake_ms === undefined ? "—" : duration(event.response.request_intake_ms)}</td>
                <td title="Approximate time for stream serialization and delivery, browser scheduling before receipt, and command transport">
                  {delivery === undefined ? "—" : duration(delivery)}
                </td>
              </tr>;
            })}</tbody>
          </table>
        </div>
      </details>
      <div className="game-performance-tools">
        {before !== null && <button type="button" className="secondary-button" onClick={() => go(null)}>Latest activity</button>}
        {page.next_before !== null && <button type="button" className="secondary-button"
          onClick={() => go(page.next_before)}>Earlier activity</button>}
      </div>
    </>}
    </>}
  </section>;
}
