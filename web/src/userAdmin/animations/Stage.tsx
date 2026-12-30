import { useEffect, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { GameSessionHost } from "../../GameSessionHost";
import { record } from "../../choices";
import { useReducedMotionQuery } from "../../reducedMotion";
import { gameId, guest, lifecycleFor, useReviewPreferences } from "../../tabletop/dev/reviewSession";
import { playerMotionCue } from "../../tabletop/dev/playerMotionCases";
import { presets, type Preset } from "../../tabletop/motion/figureCatalog";
import type { SeatEmote } from "../../tabletop/motion/seatAvatarMotion";
import { observePreview, type PreviewSound } from "../../tabletop/scene/animationPreview";
import type { World } from "../../tabletop/scene/worlds";
import { getMix, setMix, subscribeMix } from "../../tabletop/audio/mix";
import { describeSounds } from "./soundReview";
import type { Pair, Scene } from "./sceneCatalog";
import styles from "./animationLab.module.css";

type Mode = "loading" | "ready" | "playing" | "ended" | "unavailable";
const noCommand = async () => { throw Error("Animation previews are read-only."); };
const noEmotes: readonly SeatEmote[] = [];

export default function Stage({ scene, pair, map, previous, next }: {
  scene: Scene; pair: Pair; map: World; previous?: () => void; next?: () => void;
}) {
  const stage = useRef<HTMLDivElement>(null);
  const [mode, setMode] = useState<Mode>("loading");
  const [pass, setPass] = useState(0);
  const [loop, setLoop] = useState(false);
  const [expanded, expand] = useState(false);
  const [sounds, setSounds] = useState<PreviewSound[]>([]);
  const [emotes, setEmotes] = useState<readonly SeatEmote[]>(noEmotes);
  const [changed, setChanged] = useState(false);
  const settings = useReviewPreferences();
  const mix = useSyncExternalStore(subscribeMix, getMix);
  const reduced = useReducedMotionQuery(window).matches;
  const example = scene.example;
  const duration = example?.durationMs ?? 3700;
  const run = useRef<() => void>(() => {});
  const releaseFigure = useRef<(() => void) | undefined>(undefined);
  const identity = useMemo(() => ({ pair, map, scene }), [pair, map, scene]);
  const current = useRef(identity);
  const active = current.current === identity;
  const resetKey = [scene.id, map, pass, pair.before.principal, pair.before.viewHash].join(":");
  const projection = changed && active ? pair.after : pair.before;
  const view = useMemo(() => ({
    ...projection, timeline: resetKey, decision: null,
    state: { ...projection.state, game: { ...record(projection.state.game), id: gameId } },
  }), [projection, resetKey]);
  const lifecycle = useMemo(() => lifecycleFor(view), [view]);
  const auto = useRef(false);

  useLayoutEffect(() => observePreview(stage.current!, cues => {
    if (cues.length) setSounds(old => [...old, ...cues]);
  }), []);

  function reset(replay: boolean) {
    releaseFigure.current?.();
    releaseFigure.current = undefined;
    auto.current = replay;
    setEmotes(noEmotes);
    setChanged(false);
    setMode("loading");
    setSounds([]);
    setPass(value => value + 1);
  }
  useLayoutEffect(() => {
    if (active) return;
    current.current = identity;
    reset(!reduced);
  }, [identity, active, reduced]);

  run.current = () => {
    if (mode === "playing" || mode === "ended") return reset(true);
    const canvas = stage.current?.querySelector<HTMLCanvasElement>("[data-field-paint] canvas:not([data-terrain-bridge])");
    if (!canvas) return setMode("unavailable");
    if (example?.figure) {
      releaseFigure.current = playerMotionCue(example.id, "A", canvas);
      if (presets.includes(example.gesture as Preset)) setEmotes([{
        id: resetKey, seat: "A", preset: example.gesture as Preset, captionUntil: performance.now() + duration,
      }]);
    } else setChanged(true);
    setMode("playing");
  };

  useEffect(() => {
    const start = performance.now();
    let timer: number;
    function ready() {
      const field = stage.current?.querySelector<HTMLElement>("[data-field-renderer=webgl]");
      const canvas = field?.querySelector<HTMLCanvasElement>("[data-field-paint] canvas:not([data-terrain-bridge])");
      const elapsed = performance.now() - start;
      if (canvas && !field?.querySelector("[data-scene-loading=true]") &&
        (["ready", "fallback"].includes(canvas.dataset.motionPrograms ?? "") || elapsed > 3200)) {
        setMode("ready");
        if (auto.current) timer = window.setTimeout(() => run.current(), 280);
      } else if (elapsed > 30000) setMode("unavailable");
      else timer = window.setTimeout(ready, 125);
    }
    timer = window.setTimeout(ready, 240);
    return () => {
      window.clearTimeout(timer);
      releaseFigure.current?.();
    };
  }, [resetKey]);

  useEffect(() => {
    if (mode !== "playing" && !(mode === "ended" && loop && !reduced)) return;
    const timer = window.setTimeout(() => {
      if (mode === "playing") setMode("ended");
      else reset(true);
    }, mode === "playing" ? duration : 650);
    return () => window.clearTimeout(timer);
  }, [mode, loop, reduced, duration]);

  useEffect(() => {
    if (!expanded) return;
    function close(e: KeyboardEvent) { if (e.key === "Escape") expand(false); }
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
  }, [expanded]);

  return <div className={styles.player} data-expanded={expanded || undefined} data-animation-audio="">
    <div className={styles.viewport} ref={stage} data-animation-stage="" data-public-capture={scene.capture ? "" : undefined} inert>
      <GameSessionHost gameId={gameId} guest={guest} system={null} accountTable={settings}
        onExit={() => {}} onRoom={() => {}} renderer="tabletop" review={{
          view, lifecycle, command: noCommand, resetKey, motion: true, scene: true, world: map,
          effects: example?.effects, arrival: example?.arrival ?? "neutral", figure: example?.figure,
          emotes: active ? emotes : noEmotes,
        }} />
    </div>
    {mode === "playing" && !reduced && <div className={styles.progress} style={{animationDuration: duration + "ms"}} />}
    <div className={styles.controls}>
      <button className={styles.primary} disabled={mode === "loading"}
        onClick={() => mode === "unavailable" ? reset(false) : run.current()}>
        {mode === "unavailable" ? "Retry" : mode === "loading" ? "Loading…" : mode === "ready" ? "Play" : "Replay"}
      </button>
      <button onClick={() => reset(false)}>Reset</button>
      <label><input type="checkbox" checked={loop && !reduced} disabled={reduced}
        onChange={e => setLoop(e.target.checked)} /> Loop</label>
      <button aria-label="Previous scene" disabled={!previous} onClick={previous}>←</button>
      <button aria-label="Next scene" disabled={!next} onClick={next}>→</button>
      <button onClick={() => expand(!expanded)}>{expanded ? "Exit focus" : "Focus board"}</button>
      <button title="Uses your table audio preferences" onClick={() => setMix({ muted: !mix.muted })}>
        {mix.muted ? "Unmute table" : "Mute table"}
      </button>
    </div>
    <div className={styles.sounds} role="status" data-mode={mode}>
      {mode === "unavailable" ? "The board could not start. Check WebGL and try again." :
        <><strong>Sound cues</strong>
        {mix.muted || mix.master === 0 ? " · Table muted" : ""}
        {sounds.length ? describeSounds(sounds, mix).map(text => <span key={text}>{text}</span>) :
          mode === "ended" ? "No effect cues" : mode === "playing" ? "Listening…" : "Play to inspect this scene"}
        {reduced && <span>Reduced motion is on</span>}</>}
    </div>
  </div>;
}
