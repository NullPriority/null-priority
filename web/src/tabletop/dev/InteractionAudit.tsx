import { Component, type ReactNode, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { InteractionFeedback } from "./InteractionFeedback";
import { statuses, useReview } from "./interactionReview";
import AuditGame from "./AuditGame";
import { Sample } from "./InteractionSample";
import { adjustable, fixtures, phases, sizes, type Phase } from "./interactionFixtures";
import { entries, familyNames, operationCount, projection, shapes, type Entry } from "./interactionAuditData";
import labStyles from "./interactionLab.module.css";
import styles from "./interactionAudit.module.css";

type Screenshots = Partial<Record<"desktop" | "phone" | "short", string>>;
declare const __AUDIT_SCREENSHOTS__: Record<string, Screenshots>;
const screenshots = typeof __AUDIT_SCREENSHOTS__ === "undefined" ? {} : __AUDIT_SCREENSHOTS__;
const sceneCount = entries.filter(row => row.kind === "Test scene").length;
const lookup = new Map(entries.map(r => [r.id, r]));
const searchable = entries.map(row => ({
  row, text: [row.title, row.id, row.note, ...row.families, ...row.families.map(id => familyNames.get(id)),
    ...(shapes[row.id] ?? []).map(s => s.control + " " + s.name + " " + s.model)].join(" ").toLowerCase().replaceAll("_", " "),
}));
const defaults = {
  id: "scene/dungeon", action: "", flat: false, crowded: false, capture: "", phase: "Normal" as Phase, viewport: "Desktop",
  lab: false, spectator: false, variant: 0, size: 65 as typeof sizes[number],
};
function readHash(reference = location.hash) {
  const params = new URLSearchParams(reference.slice(1));
  const id = params.get("id") || defaults.id;
  const variant = Number(params.get("variant"));
  return { id, action: params.get("action") ?? "", flat: params.has("flat"), crowded: params.has("crowded"), capture: params.get("capture") ?? "", variant: Object.hasOwn(shapes, id) && shapes[id][variant] ? variant : 0,
    phase: phases.find(p => p === params.get("phase")) ?? defaults.phase,
    size: sizes.find(n => String(n) === params.get("size")) ?? defaults.size,
    viewport: ["Desktop", "Laptop", "Phone", "Fit"].find(v => v === params.get("viewport")) ?? "Desktop", lab: params.has("lab"), spectator: params.has("spectator") };
}
function hash(state: typeof defaults) {
  const params = new URLSearchParams({ id: state.id });
  for (const key of ["phase", "action", "flat", "crowded", "capture", "viewport", "lab", "spectator", "variant", "size"] as const) {
    if (state[key] !== defaults[key]) params.set(key, String(state[key]));
  }
  return "#" + params.toString();
}

// Run the game in its own browsing context so portals, viewport units and
// window-based measurements see the selected device. The standalone page
// reuses the inline bundle without loading scripts, assets or a server.
function GameFrame({ state, nonce, actual, report }: {
  state: typeof defaults; nonce: number; actual: boolean; report: (renderer:string) => void;
}) {
  const frame = useRef<HTMLIFrameElement>(null);
  const [room, measure] = useState([960, 600]);
  const bundle = useMemo(() => {
    const script = document.getElementById("audit-bundle");
    if (!script) return undefined;
    return "<!doctype html><html lang=en><head>" + Array.from(document.querySelectorAll("style"), s => s.outerHTML).join("") +
      '</head><body><div id="root"></div>' + script.outerHTML + "</body></html>";
  }, []);
  useLayoutEffect(() => {
    const host = frame.current!.parentElement!.parentElement!.parentElement!;
    const resize = new ResizeObserver(([entry]) => measure([entry.contentRect.width, entry.contentRect.height]));
    resize.observe(host);
    return () => resize.disconnect();
  }, []);
  const [width, height] = state.viewport === "Phone" ? [390,844] : state.viewport === "Laptop" ? [1280,720]
    : state.viewport === "Desktop" ? [1440,900] : room;
  const scale = actual ? 1 : Math.min(1, room[0]/width, room[1]/height);
  const reference = hash(state);
  const update = () => frame.current?.contentWindow?.postMessage({ type: "audit-preview", reference, nonce }, "*");
  useEffect(update, [reference, nonce]);
  useEffect(() => {
    function ready(e: MessageEvent) {
      if (e.source !== frame.current?.contentWindow) return;
      if (e.data === "audit-ready") update();
      if (e.data?.type === "audit-renderer" && e.data.reference === reference) report(e.data.renderer ?? "");
    }
    window.addEventListener("message", ready);
    return () => window.removeEventListener("message", ready);
  }, [reference, nonce, report]);
  return <div style={{width: Math.floor(width*scale), height: Math.floor(height*scale), margin: "auto", overflow: "hidden"}}>
    <iframe title="Game preview" data-audit-frame="" ref={frame} srcDoc={bundle}
      src={bundle ? undefined : "?showcase=1&lab=1&audit=1&frame=1"} onLoad={update}
      style={{width, height, transform: "scale(" + scale + ")"}} />
  </div>;
}
// Contain individual fixture failures so a bad snapshot cannot stop a review.
class SnapshotBoundary extends Component<{ children: ReactNode; reference: string }> {
  state = { failed: false, previous: "" };
  static getDerivedStateFromProps(props: { reference: string }, state: { previous: string }) {
    return props.reference !== state.previous ? { previous: props.reference, failed: false } : null;
  }
  static getDerivedStateFromError() { return { failed: true }; }
  render() {
    return this.state.failed ? <div className={styles.empty} role="alert">
      This snapshot could not render. Copy the issue reference, then try the next interaction.
    </div> : this.props.children;
  }
}

function EmbeddedGame() {
  const [packet, receive] = useState<{ reference: string; nonce: number }>();
  useEffect(() => {
    function update(e: MessageEvent) {
      if (e.source === window.parent && e.data?.type === "audit-preview" && typeof e.data.reference === "string") {
        receive(previous => previous?.reference === e.data.reference && previous?.nonce === e.data.nonce
          ? previous : e.data);
      }
    }
    window.addEventListener("message", update);
    window.parent.postMessage("audit-ready", "*");
    return () => window.removeEventListener("message", update);
  }, []);
  useLayoutEffect(() => {
    if (!packet) return;
    const game = document.querySelector<HTMLElement>('[data-testid="audit-game"]');
    if (!game) return;
    game.dataset.auditRef = packet.reference;
    game.dataset.auditNonce = String(packet.nonce);
    const notify = () => window.parent.postMessage({
      type: "audit-renderer", reference: packet.reference, renderer: game.dataset.auditReady,
    }, "*");
    const observer = new MutationObserver(notify);
    observer.observe(game, { attributes: true, attributeFilter: ["data-audit-ready"] });
    notify();
    return () => observer.disconnect();
  }, [packet]);
  if (!packet) return null;
  const state = readHash(packet.reference);
  const row = lookup.get(state.id);
  const resetKey = packet.reference + ":" + packet.nonce;
  return <SnapshotBoundary reference={resetKey}>
    <Preview resetKey={resetKey} row={row} state={state} />
  </SnapshotBoundary>;
}

function Preview({ row, state, resetKey }: { row?: Entry; state: typeof defaults; resetKey: string }) {
  const selected = row ?? entries[0];
  const { sample, project } = useMemo(() => projection(selected, state.variant), [selected, state.variant]);
  const available = !!(row && (sample || row.project));
  const projectGame = useMemo(() => (phase: Phase, spectator: boolean, size: typeof sizes[number]) =>
    project(sample ?? "options", phase, spectator, size), [project, sample]);
  // A hidden game remains laid out at the same size so the WebGL context
  // survives switching to the form lab, a screenshot, or a non-choice entry.
  return <>
    <div className={state.lab || !available ? styles.offstage : undefined} inert={state.lab || !available}>
      <AuditGame id={selected.id} resetKey={resetKey} scene={!state.flat} actionId={state.action || undefined} crowded={state.crowded}
        phase={available ? state.phase : "Empty"} spectator={state.spectator} size={state.size} project={projectGame} />
    </div>
    {!available ? <div className={styles.empty}>
      <h2>{!row ? "Unknown interaction" : row.kind === "Automatic" ? "No direct prompt observed" : "No playable example yet"}</h2>
      <p>{row?.note ?? "Choose an interaction to continue."}</p><small>{state.id}</small>
    </div> : state.lab && <div className={styles.scene + " " + labStyles.lab}>
      <Sample key={resetKey} id={sample ?? "options"} title={selected.title} project={project} phase={state.phase}
        spectator={state.spectator} reduced={false} size={state.size} formOnly />
    </div>}
  </>;
}
export function InteractionAudit() {
  return window.frameElement?.hasAttribute("data-audit-frame") ? <EmbeddedGame /> : <Explorer />;
}

function Explorer() {
  const [state, setState] = useState(readHash);
  const [actual, zoom] = useState(false);
  const [renderer, report] = useState("");
  const [status, narrow] = useState("");
  const [topic, select] = useState({id:"", category:""});
  const [query, search] = useState("");
  const [family, filter] = useState("");
  const [kind, classify] = useState(() => {
    const entry = lookup.get(state.id);
    return sceneCount && entry?.kind === "Test scene" ? "Test scene" : "";
  });
  const [nonce, reset] = useState(0);
  const [message, notify] = useState("");
  const [showNotes, edit] = useState(false);
  const [limit, more] = useState(Math.max(60, sceneCount));
  const list = useRef<HTMLDivElement>(null);
  const row = lookup.get(state.id);
  const offeredActions = useMemo(() => {
    if (!row?.project || state.spectator || state.lab || state.phase !== "Normal") return [];
    const decision = row.project("Normal", false, state.size).view.decision;
    return decision?.kind === "priority"
      ? decision.legal_actions.filter(a => a.form && a.action !== "pass" && a.action !== "concede") : [];
  }, [row, state.spectator, state.lab, state.phase, state.size]);
  const ref = hash(state);
  const categories = row?.families.length ? row.families : ["Other"];
  const chosen = topic.id === state.id ? topic.category : family;
  const category = categories.includes(chosen) ? chosen : categories[0];
  const review = useReview(ref, category, family);
  const { progress, current } = review;
  const reviewed = current.status === "Reviewed";
  const matches = useMemo(() => {
    const words = query.trim().toLowerCase().replaceAll("_", " ").split(/\s+/);
    return searchable.filter(({ row, text }) => (!status || (progress.get(row.id) ?? "Unseen") === status) && (!family || row.families.includes(family)) &&
      (!kind || row.kind === kind) && words.every(word => text.includes(word))).map(r => r.row);
  }, [query, family, kind, status, progress]);
  const index = matches.findIndex(r => r.id === state.id);
  const activeIndex = index === -1 && matches.length ? "Outside filter" : "";
  const pictures = screenshots[state.id] ?? screenshots[state.id.replace(/^scene\//, "")];
  const capture = pictures && Object.entries(pictures).find(([name]) => name === state.capture)?.[1];
  const shapeList = row && shapes[row.id];
  const sample = row && projection(row, state.variant).sample;
  const visible = !!(row?.project || sample);
  const url = location.href.split("#")[0] + ref;
  const note = current.note;
  useEffect(() => {
    function restore() { setState(readHash()); }
    window.addEventListener("hashchange", restore);
    return () => window.removeEventListener("hashchange", restore);
  }, []);
  useEffect(() => {
    notify("");
    if (index >= 0) more(n => Math.max(n, index + 1));
  }, [ref, index]);
  useEffect(() => {
    const box = list.current;
    const selected = box?.querySelector<HTMLElement>('[aria-current="true"]');
    if (!box || !selected) return;
    const bounds = box.getBoundingClientRect();
    const item = selected.getBoundingClientRect();
    if (item.top < bounds.top) box.scrollTop += item.top - bounds.top;
    else if (item.bottom > bounds.bottom) box.scrollTop += item.bottom - bounds.bottom;
    if (item.left < bounds.left) box.scrollLeft += item.left - bounds.left;
    else if (item.right > bounds.right) box.scrollLeft += item.right - bounds.right;
  }, [ref, limit, showNotes]);
  useEffect(() => {
    if (!message) return;
    const timer = setTimeout(() => notify(""), 2200);
    return () => clearTimeout(timer);
  }, [message]);
  function change(next: Partial<typeof defaults>) {
    const target = { ...state, ...next };
    if (hash(target) !== location.hash) location.hash = hash(target);
    setState(target);
  }
  function choose(item: Entry) { change({ id: item.id, variant: 0, action: "", capture: "" }); }
  function move(direction: number) {
    const pos = index < 0 ? (direction < 0 ? matches.length - 1 : 0) : (index + direction + matches.length) % matches.length;
    choose(matches[pos]);
  }
  useEffect(() => {
    function arrows(event: KeyboardEvent) {
      if (!matches.length || event.ctrlKey || event.altKey || event.metaKey || event.target instanceof HTMLInputElement ||
        event.target instanceof HTMLSelectElement || event.target instanceof HTMLTextAreaElement) return;
      if (event.key === "ArrowRight" || event.key === "ArrowLeft") {
        event.preventDefault();
        move(event.key === "ArrowRight" ? 1 : -1);
      }
    }
    window.addEventListener("keydown", arrows);
    return () => window.removeEventListener("keydown", arrows);
  });
  async function copy(issue = false) {
    const text = issue ? [row?.title, state.id, state.phase, state.spectator ? "Spectator" : "Actor",
      category, familyNames.get(category), current.status, current.issueType, state.viewport, state.flat ? "2D" : "3D", state.crowded ? "Crowded board" : "Standard board", url, note].join("\n") : url;
    try { await navigator.clipboard.writeText(text); notify(issue ? "Issue copied" : "Link copied"); }
    catch { window.prompt("Copy this reference", text); }
  }
  function clear() { narrow(""); search(""); filter(""); classify(sceneCount ? "Test scene" : ""); more(60); }
  return <main className={styles.audit}>
    <header><div><small>Null Priority</small><h1>Interaction explorer</h1></div>
      <p>{sceneCount > 0 && sceneCount + " review games · "}No game commands</p>
      <button onClick={() => edit(!showNotes)} aria-expanded={showNotes}>Issue notes{note ? " •" : ""}</button>
      <button className={styles.primary} onClick={() => copy()}>Copy link</button>
      <span role="status">{message}</span>
    </header>
    <aside>
      {showNotes ? <InteractionFeedback review={review} categories={categories}
        select={category => select({id: state.id, category})} copy={() => copy(true)} close={() => edit(false)}
        restore={(reference, category) => {
          select({id: state.id, category});
          change(readHash(reference));
        }} /> : <>
      <input type="search" placeholder="Find an interaction…" aria-label="Find an interaction" value={query}
        onChange={e => { search(e.target.value); more(60); }}
        onKeyDown={e => { if (e.key === "Enter" && matches.length) { choose(matches[0]); e.currentTarget.blur(); } }} />
      <select aria-label="Family" value={family} onChange={e => { filter(e.target.value); select({id:"", category:""}); more(60); }}>
        <option value="">All families</option>
        {[...familyNames].map(([key,name]) => <option key={key} value={key}>{key} · {name}</option>)}
      </select>
      <select aria-label="Preview type" value={kind} onChange={e => { classify(e.target.value); more(60); }}>
        {sceneCount > 0 && <option value="Test scene">Captured games</option>}
        <option value="">All entries incl. diagnostics</option>
        {[...new Set(entries.map(r => r.kind))].filter(k => k !== "Test scene").map(k => <option key={k}>{k}</option>)}
      </select>
      <select aria-label="Filter status" value={status} onChange={e => narrow(e.target.value)}>
        <option value="">All review statuses</option>
        {["Unseen", ...statuses].map(k => <option key={k}>{k}</option>)}
      </select>
      <div className={styles.count}><span>{matches.length} results</span><button onClick={clear}>Clear</button></div>
      <div ref={list} className={styles.list}>
        {matches.slice(0,limit).map(item => <button aria-current={item.id === state.id} key={item.id} onClick={() => choose(item)}>
          {item.title}<small>{item.kind} · {item.families.join(" / ")}
            {progress.has(item.id) && <b data-status={progress.get(item.id)}> · {progress.get(item.id)}</b>}</small>
        </button>)}
        {!matches.length && <p>Try a family ID, operation or control.</p>}
        {matches.length > limit && <button onClick={() => more(n => n + 80)}>Load more</button>}
      </div>
      <footer>{matches.filter(item => progress.get(item.id) === "Reviewed").length} / {matches.length} reviewed
        {kind === "" && " · " + operationCount + " operations"}</footer>
      </>}
    </aside>
    <section>
      <div className={styles.heading}>
        <div><small>{capture ? "Screenshot" : row?.kind === "Test scene" ? "Interactive game projection" : row?.kind ?? "Unknown ID"} · {row?.families.join(" / ")} {activeIndex && " · " + activeIndex}</small>
          <h2>{row?.title ?? "Interaction unavailable"}</h2></div>
        <button aria-pressed={reviewed} onClick={() => review.update({status: reviewed ? "Draft" : "Reviewed"})}>
          {reviewed ? "✓ Reviewed" : "Mark reviewed"}</button>
        <button disabled={!matches.length} onClick={() => move(-1)} aria-label="Previous interaction">←</button>
        <button disabled={!matches.length} onClick={() => move(1)} aria-label="Next interaction">→</button>
      </div>
      <div className={styles.bar}>
        {pictures && <select aria-label="Preview source" value={state.capture} onChange={e => change({capture:e.target.value})}>
          <option value="">Interactive game</option>
          {Object.keys(pictures).map(key => <option key={key} value={key}>Screenshot · {key}</option>)}</select>}
        {!capture && <>
        <select disabled={!visible} aria-label="Lifecycle" value={state.phase}
          onChange={e => change({phase:e.target.value as Phase})}>{phases.map(p => <option key={p}>{p}</option>)}</select>
        {state.phase === "Overflow" && sample && adjustable.has(sample) &&
          <select aria-label="Items" value={state.size} onChange={e => change({size:sizes[e.target.selectedIndex]})}>
            {sizes.map(n => <option key={n} value={n}>{n} items</option>)}</select>}
        {offeredActions.length > 0 && <select aria-label="Stage an action" value={state.action}
          onChange={e => change({action:e.target.value})}>
          <option value="">Priority window</option>
          {offeredActions.map(a => <option key={a.id} value={a.id}>{String(a.label ?? a.id)}</option>)}
        </select>}
        {shapeList && shapeList.length > 1 && <select aria-label="Choice variant" value={state.variant}
          onChange={e => change({variant:Number(e.target.value)})}>{shapeList.map((s,i) =>
            <option key={i} value={i}>{i+1} · {s.name} ({s.control})</option>)}</select>}
        <button disabled={!visible} aria-pressed={state.spectator} onClick={() => change({spectator:!state.spectator})}>
          {state.spectator ? "Spectator" : "Actor"}</button>
        <select aria-label="Viewport" value={state.viewport} onChange={e => change({viewport:e.target.value})}>
          <option value="Desktop">1440 × 900</option><option value="Laptop">1280 × 720</option>
          <option value="Phone">Phone · 390 × 844</option><option>Fit</option></select>
        {!state.lab && !state.flat && renderer === "dom" && <span className={styles.flat}>2D fallback</span>}
        <button disabled={!visible || state.lab} aria-pressed={!state.flat} onClick={() => change({flat:!state.flat})}>
          {state.flat ? "Use 3D" : "Use 2D"}</button>
        <button disabled={!visible || state.lab} aria-pressed={state.crowded}
          onClick={() => change({crowded:!state.crowded})}>Crowded</button>
        </>}
        <button aria-pressed={actual} onClick={() => zoom(!actual)}>{actual ? "Fit to window" : "100%"}</button>
        <button disabled={!!capture || !visible} aria-pressed={state.lab} onClick={() => change({lab:!state.lab})}>{state.lab ? "Show game" : "Form only"}</button>
        <button disabled={!visible || !!capture} onClick={() => reset(n => n+1)}>Reset</button>
      </div>
      <div className={styles.stage}>
        <div className={capture ? styles.offstage : styles.host} inert={!!capture}>
          <GameFrame state={state} nonce={nonce} actual={actual} report={report} />
        </div>
        {capture && <img className={styles.shot} data-actual={actual} alt={row?.title + " · " + state.capture} src={capture} />}
      </div>
      {row && <details className={styles.info}>
        <summary>{row.kind === "Representative" ? "Illustrative data · " + (sample && fixtures[sample]) :
          row.kind === "Test scene" ? "Captured test scene" : row.kind === "Mock" ? "Mock snapshot" : row.kind} · {row.id}</summary>
        <p>{row.note}</p>
        {row.kind === "Representative" && <p>This example illustrates a related form. Options, wording and board state are simulated.</p>}
        {shapeList?.[state.variant] && <code>{shapeList[state.variant].site}</code>}
      </details>}
    </section>
  </main>;
}
