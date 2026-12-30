import { useEffect, useMemo, useRef, useState } from "react";
import { ApiError, request } from "../../api";
import { worldIds, worlds, type World } from "../../tabletop/scene/worlds";
import { admin } from "../types";
import { cameraView, publicSummary, resolveScene, sceneId, scenesFor, variants, type Catalog, type Scene } from "./sceneCatalog";
import Stage from "./Stage";
import Notes from "./Notes";
import styles from "./animationLab.module.css";

type Props = {refreshAccess: () => void};

export default function AnimationLab({ refreshAccess }: Props) {
  const [catalog, setCatalog] = useState<Catalog>();
  const [reload, setReload] = useState(0);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    setFailed(false);
    void request<Catalog>(admin + "/animations/scenes", { signal: controller.signal, cache: "no-store" }).then(data => {
      if (controller.signal.aborted) return;
      if (data.version !== 1 || !Array.isArray(data.cases)) throw Error();
      setCatalog(data);
    }).catch(error => {
      if (controller.signal.aborted) return;
      setFailed(true);
      if (error instanceof ApiError && [401, 403].includes(error.status)) refreshAccess();
    });
    return () => controller.abort();
  }, [refreshAccess, reload]);
  if (failed) return <p role="alert">Animations unavailable. <button onClick={() => setReload(n => n + 1)}>Retry</button></p>;
  return catalog ? <Studio catalog={catalog} refreshAccess={refreshAccess} /> : <p role="status">Loading scenes…</p>;
}

function Studio({catalog, refreshAccess}: Props & {catalog: Catalog}) {
  const scenes = useMemo(() => scenesFor(catalog), [catalog]);
  const [scene, setScene] = useState(scenes[0]);
  const [variant, setVariant] = useState("observed");
  const [camera, setCamera] = useState("");
  const [map, setMap] = useState<World>("forge");
  const [group, setGroup] = useState("");
  const [query, setQuery] = useState("");
  const [savedIds, setSavedIds] = useState<ReadonlySet<string>>(() => new Set());
  const annotated = useMemo(() => {
    const result = new Map<string, string[]>();
    for (const item of scenes) {
      const modes = item.capture ? Object.keys(variants) : ["observed"];
      const matches = modes.filter(key => savedIds.has(sceneId(item, key)));
      if (matches.length) result.set(item.id, matches);
    }
    return result;
  }, [savedIds, scenes]);
  const reviewing = group === "notes";
  const selected = useRef<HTMLButtonElement>(null);
  const terms = query.trim().toLowerCase().split(/\s+/);
  const matches = scenes.filter(item => (reviewing ? annotated.has(item.id) : !group || item.category === group) &&
    terms.every(term => [item.title, item.group, item.id, item.category, (item.example as {card?: string})?.card]
      .join(" ").replaceAll("_", " ").toLowerCase().includes(term)));
  const index = matches.indexOf(scene);
  const id = sceneId(scene, variant);
  const frame = useMemo(() => {
    try {
      const pair = resolveScene(catalog, scene, variant);
      return { pair: scene.capture ? cameraView(pair, camera) : pair };
    }
    catch (error) { return { error: error instanceof Error ? error.message : "Scene unavailable." }; }
  }, [catalog, scene, variant, camera]);
  const category = scene.capture ? "Engine capture · Public table" : "Staged example · Seat A";
  const view = scene.capture ? camera ? "pilot:" + camera : "spectator" : "pilot:A";
  function select(item: Scene) {
    setScene(item);
    setVariant(reviewing ? annotated.get(item.id)?.[0] ?? "observed" : "observed");
  }
  function step(by: number) {
    if (!matches.length) return undefined;
    return () => select(matches[index < 0 ? 0 : (index + by + matches.length) % matches.length]);
  }
  useEffect(() => {
    const button = selected.current;
    const pane = button?.parentElement;
    if (!button || !pane) return;
    if (button.offsetTop < pane.scrollTop || button.offsetTop + button.offsetHeight > pane.scrollTop + pane.clientHeight) {
      pane.scrollTop = button.offsetTop;
    }
  }, [scene, group, query, annotated]);
  return <section className={styles.lab} data-animation-audio="" aria-label="Animations">
    <aside className={styles.library}>
      <h2>Animations</h2>
      <input aria-label="Search animations" placeholder="Search scenes or cards" type="search"
        value={query} onChange={e => setQuery(e.target.value)} />
      <select aria-label="Animation type" value={group} onChange={e => setGroup(e.target.value)}>
        <option value="">All types</option>
        <option value="notes">With notes ({annotated.size})</option>
        {[...new Set(scenes.map(item => item.category))].map(value => <option key={value}>{value}</option>)}
      </select>
      <small>{matches.length} of {scenes.length} scenes</small>
      <div className={styles.list} aria-label="Scenes">
        {!matches.length && <p>No matches. <button onClick={() => { setGroup(""); setQuery(""); }}>Clear filters</button></p>}
        {matches.map(item => <button key={item.id} ref={item === scene ? selected : undefined}
          data-animation-case={item.id} aria-current={item === scene ? "true" : undefined} onClick={() => select(item)}>
          <small>{item.group}{annotated.has(item.id) && <span className={styles.annotated}> · Noted</span>}</small>{item.title}
        </button>)}
      </div>
    </aside>
    <div className={styles.workspace} data-animation-id={id}>
      <header>
        <div><small>{category}</small><h3>{scene.title}</h3></div>
        <div className={styles.pickers}>
          {scene.capture && <label>Playback
            <select value={variant} onChange={e => setVariant(e.target.value)}>
              {Object.entries(variants).filter(([key]) => scene.capture?.variants[key]).map(([key, label]) =>
                <option value={key} key={key}>{label}{savedIds.has(sceneId(scene, key)) ? " · Noted" : ""}</option>)}
            </select>
          </label>}
          {scene.capture && <label>Perspective
            <select value={camera} onChange={e => setCamera(e.target.value)}>
              <option value="">Spectator</option>
              {Object.keys(scene.capture.variants.observed.before.state.players ?? {}).filter(id => /^[A-D]$/.test(id))
                .map(id => <option key={id} value={id}>Seat {id}</option>)}
            </select>
          </label>}
          <label>Map
            <select value={map} onChange={e => setMap(e.target.value as World)}>
              {worldIds.map(key => <option key={key} value={key}>{worlds[key].name}</option>)}
            </select>
          </label>
        </div>
      </header>
      {frame.pair ? <>
        {scene.capture && <p className={styles.summary}>{publicSummary(frame.pair).join(" ")}</p>}
        <Stage scene={scene} pair={frame.pair} map={map} previous={step(-1)} next={step(1)} />
      </> : <p role="alert">{frame.error} Choose another scene or check the installed card data.</p>}
      <Notes id={id} title={scene.title + (scene.capture ? " · " + variants[variant] : "")}
        map={map} view={view} refreshAccess={refreshAccess} onSavedIds={setSavedIds} />
    </div>
  </section>;
}
