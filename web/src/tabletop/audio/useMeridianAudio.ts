import { previewListener, type PreviewSound } from "../scene/animationPreview";
import { acquireAudio, releaseAudio } from "./output";
import { reducedMotionQuery } from "../../reducedMotion";
import { useEffect, useRef, type RefObject } from "react";
import type { World } from "../scene/worlds";
import type { BoardMotion } from "../motion/planCues";
import type { SeatAvatarObservation } from "../motion/seatAvatarMotion";
import { combatContactEnabled, combatHitCuesEnabled } from "../renderingOptions";
import { audible, channels, getMix, onPreview, subscribeMix } from "./mix";
import { defaultFigure, isFigure } from "../motion/figureCatalog";
import { styleFor } from "../motion/effectLibrary";
import { mapRecording } from "./scorePreload";
import { RecordedScore, validRecording } from "./recordedScore";
import { Instruments } from "./instruments";
import { warmTakes } from "./takeBank";
import { warmMaterials } from "./foley";
import { MapFoley } from "./mapFoley";
import { musicalSignal } from "./score";
import { consecutiveMotion, recentPublicEvents } from "../motion/planCues";
import { record } from "../../choices";
import { sound, type Cue } from "./effects";
import { contactQueue } from "./syncFX";
import type { Volley } from "../../useLoopPlayback";
import { startVolley } from "./volleyAudio";
import { budget, planAudio, type Hearing } from "./planAudio";


type Input = Omit<Hearing, "board" | "observation"> & {
  field: RefObject<HTMLElement | null>;
  volley?: Volley;
  world?: World;
  board?: BoardMotion;
  observation?: SeatAvatarObservation;
};

function oneShots(before: BoardMotion, after: BoardMotion, now: number) {
  const sounds: Extract<PreviewSound, {sample: string}>[] = [];
  if (consecutiveMotion(before, after) &&
    (after.view.receivedAt === undefined || now - after.view.receivedAt <= 400)) {
    const events = recentPublicEvents(before, after);
    if (events.some(e => e.c === "mana.produce" || e.c === "mana.ability")) {
      sounds.push({ bus: "cards", sample: "mana" });
    }
    const declared = events.find(e => (e.c === "combat.attack" || e.c === "combat.block") &&
      Array.isArray(e.cards) && e.cards.length > 0);
    if (declared) sounds.push({ bus: "combat", sample: declared.c === "combat.block" ? "block" : "ability" });
  }
  return sounds;
}

function listen(field: HTMLElement | null) {
  let context: AudioContext | undefined, rack: Instruments | undefined;
  let prior: Hearing | undefined;
  let world: World | undefined;
  let timer: number | undefined;
  let retry=0;
  let recording: RecordedScore | undefined;

  let consent = false, online = false, serial = 0;
  // Losing focus or changing tabs keeps the mix and the musical clock alive.
  let pageActive = true;
  const choose = budget();
  let activeVolley: { plan: Volley; group: symbol; cancel: () => void } | undefined;
  function endVolley() {
    activeVolley?.cancel();
    activeVolley = undefined;
  }
  const reduced = reducedMotionQuery(window);

  const contacts = contactQueue(field, cue => {
    if (!rack || !online || !pageActive || context?.state !== "running" || !getMix()[cue.bus]) return;
    sound(rack, cue, context.currentTime + .004, ++serial);
  });
  const scenery=new MapFoley();
  function playScenery(){
    if(!rack || !online || !pageActive || document.hidden || reduced.matches ||
      context?.state!=="running" || !getMix().ambience)return;
    scenery.play(rack);
  }
  field?.addEventListener("meridian-map-foley",playScenery);
  const cancelContacts = () => { contacts.clear(); endVolley(); };
  const visibility = () => { if (document.hidden) endVolley(); };
  document.addEventListener("visibilitychange", visibility);
  reduced.addEventListener("change", cancelContacts);

  function clearScore() {
    recording?.stop();
    recording = undefined;
    window.clearTimeout(timer);
    timer = undefined;
    retry=0;
  }
  function startScore(){
    if(!rack || !world || !getMix().music || timer!==undefined || recording)return;
    const track=mapRecording(world);
    if(!validRecording(track,world))return;
    const current=recording=new RecordedScore(rack,track);
    current.start(rack.ctx.currentTime,()=>{
      if(current!==recording)return;
      recording=undefined;
      // A slow fetch must not change the music selected for this table.
      timer=window.setTimeout(()=>{
        timer=undefined;
        startScore();
      },Math.min(30000,1500*2**Math.min(retry++,5)));
    });
  }
  function silence() {
    cancelContacts();
    clearScore();
    rack?.stop();
    rack = undefined;
    if (context) releaseAudio(context);
    context = undefined;
  }
  function refresh() {
    const mix = getMix();
    if (!online || !pageActive || !consent || !audible(mix)) {
      if (rack) silence();
      return;
    }
    try {
      context ??= acquireAudio();
      scenery.select(world,context);
      if (!rack || context.state !== "running") void context.resume().catch(() => {});
      if (!rack) {
        rack = new Instruments(context, mix);
        void warmMaterials(context);
        void warmTakes(context);
      } else rack.update(mix);
      for (const c of channels) if (!mix[c]) {
        if (c !== "music" && c !== "ambience") contacts.clear(c);
        rack.stop(c);
      }
      if (!mix.spells) endVolley();
      if(!mix.music)clearScore();
      else startScore();
    } catch {
      // Unsupported audio hardware and blocked autoplay must leave play intact.
      silence();
    }
  }
  function unlock(event: Event) {
    if (!event.isTrusted || !(event.target instanceof Element) || !event.target.closest(".game-shell, [data-animation-audio]")) return;
    if (event instanceof KeyboardEvent && (event.repeat || event.metaKey || event.ctrlKey || event.altKey)) return;
    if (consent && context?.state === "running") return;
    consent = true;
    refresh();
  }
  const hide = () => { pageActive = false; refresh(); };
  const show = () => { pageActive = true; refresh(); };
  const unsubscribe = subscribeMix(refresh);
  const counts = { voices: 0, spells: 0, combat: 0, cards: 0 };
  let lastTest = -Infinity;
  const stopPreview = onPreview(bus => {
    const now = performance.now();
    if (!rack || !prior || !getMix()[bus] || !pageActive || now - lastTest < 305) return;
    lastTest = now;
    const n = counts[bus]++;
    let cue: Cue;
    if (bus === "voices") {
      const seat = prior.layout.seats.find(s => s.local)?.seat.id ?? "A";
      const id = prior.observation.figures?.[seat];
      cue = { bus, delay: 0, pan: 0, figure: isFigure(id) ? id : defaultFigure(seat),
        word: (["hello", "hurt", "laugh", "think", "celebrate"] as const)[n % 5] };
    } else if (bus === "spells") {
      const reel = ["damage", "cast", "exile", "destroy", "sweep", "fizzle", "restore", "counter", "banish", "blast"] as const;
      const family = reel[n % reel.length];
      cue = { bus, delay: 0, pan: .12, family, skin: styleFor(family, prior.effects),
        targetPan: family === "cast" ? -.38 : undefined };
    } else if (bus === "combat") {
      cue = { bus, delay: 155, pan: .29, from: -.29, firstStrike: !!(n % 2), amount: 3 + n % 5 };
    } else {
      const reel = ["draw", "tap", "land", "enter", "sacrifice", "enter", "mill"] as const;
      const commander = n % reel.length === 5;
      cue = { bus, pan: -.14, delay: 0, action: reel[n % reel.length], commander, weight: commander ? 1.55 : .87, mana: "G" };
    }
    sound(rack, cue, rack.ctx.currentTime + .01, ++serial);
  });
  window.addEventListener("pointerup", unlock, true);
  window.addEventListener("keydown", unlock, true);
  window.addEventListener("click", unlock, true);
  window.addEventListener("pagehide", hide);
  window.addEventListener("pageshow", show);

  return {
    update(input: Input) {
      const { board, observation } = input;
      const live = !!board && !!observation?.online;
      if (input.world !== world) {
        clearScore();
        world = input.world;
        scenery.select(world,context);
        startScore();
      }
      if (online !== live) {
        online = live;
        refresh();
      }
      if (!board || !observation || !live) { endVolley(); prior = undefined; return; }
      const old = prior;
      prior = { ...input, board, observation, animated: input.animated && !reduced.matches,
        motionEnabled: (input.motionEnabled ?? input.animated) && !reduced.matches,
        contacts: input.contacts && combatContactEnabled && combatHitCuesEnabled };
      if (!old) return;
      const preview = previewListener(field);
      const next = prior;
      const describe = (now: number) => planAudio(old, document.hidden
        ? { ...next, animated: false, motionEnabled: false, contacts: false } : next, now);
      if (!rack || context?.state !== "running" || !pageActive) {
        if (preview && old.board.scope === board.scope &&
          (old.board.view !== board.view || old.observation.emotes !== observation.emotes)) {
          const now = performance.now();
          preview([...describe(now), ...oneShots(old.board, board, now)]);
        }
        return;
      }
      const plan = input.volley;
      // An approved loop can advance hundreds of revisions, followed by
      // another packet at the same revision. Its public clock is explicit.
      // Only ordinary inferred effects require two consecutive projections.
      const sameScope = old.board.scope === board.scope;
      if (!sameScope || plan !== activeVolley?.plan) endVolley();
      if (sameScope && plan && !activeVolley && getMix().spells && !document.hidden && !reduced.matches) {
        const playing = startVolley(rack, plan, seat => {
          const target = prior?.layout.seats.find(row => row.seat.id === seat);
          return target && prior ? Math.max(-.8, Math.min(.8, (target.avatar.x / Math.max(1, prior.width) - .5) * 1.6)) : 0;
        });
        activeVolley = { plan, ...playing };
      }
      if (old.animated && !prior.animated) contacts.clear();
      if (sameScope && old.board.view === board.view && old.observation.emotes === observation.emotes) return;
      if (!sameScope || (old.board.view !== board.view && !consecutiveMotion(old.board, board))) {
        contacts.clear();
        for (const c of ["spells", "voices", "combat", "cards"] as const) rack.stop(c, activeVolley?.group);
        return;
      }
      const now = performance.now(), mix = getMix();
      // A hidden tab does not draw impacts. Use normal event timing there
      // rather than waiting for a WebGL contact that cannot be presented.
      const cues = describe(now);
      const samples = oneShots(old.board, board, now);
      if (preview) preview([...cues, ...samples]);
      const at = context.currentTime + .009;
      for (const sample of samples) {
        if (mix[sample.bus]) rack.recorded(sample.bus, at, sample.sample, .32, 0);
      }
      const playing = recording;
      if (playing && mix.music && consecutiveMotion(old.board, board)
        && (board.view.receivedAt === undefined || now - board.view.receivedAt <= 400)) {
        const from = record(old.board.view.state.turn).seq;
        const turn = record(board.view.state.turn);
        const newTurn = typeof from === "number" && turn.seq === from + 1 && typeof turn.active === "string"
          && Object.hasOwn(record(board.view.state.players), turn.active);
        const signal = musicalSignal(cues, newTurn);
        if (signal) playing.respond(signal, at);
      }
      for (const cue of choose(cues.filter(c => mix[c.bus] > 0), now)) contacts.send(cue);
    },
    dispose() {
      field?.removeEventListener("meridian-map-foley",playScenery);
      contacts.dispose();
      document.removeEventListener("visibilitychange", visibility);
      reduced.removeEventListener("change", cancelContacts);
      unsubscribe();
      stopPreview();
      window.removeEventListener("pointerup", unlock, true);
      window.removeEventListener("keydown", unlock, true);
      window.removeEventListener("click", unlock, true);
      window.removeEventListener("pagehide", hide);
      window.removeEventListener("pageshow", show);
      silence();
    },
  };
}

// One listener for the mounted board. Scene fallback and reduced motion affect
// the contact delay, never the player's independent audio preferences.
export function useMeridianAudio(input: Input) {
  const listener = useRef<ReturnType<typeof listen> | undefined>(undefined);
  useEffect(() => {
    listener.current = listen(input.field.current);
    return () => listener.current?.dispose();
  }, []);
  useEffect(() => listener.current?.update(input));
}
