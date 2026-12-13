import { acquireAudio, releaseAudio } from "./output";
import { interfaceSound } from "./interfaceSound";
import { useEffect, useRef, type RefObject } from "react";
import type { World } from "../scene/worlds";
import type { BoardMotion } from "../motion/planCues";
import type { SeatAvatarObservation } from "../motion/seatAvatarMotion";
import { combatContactEnabled, combatHitCuesEnabled } from "../renderingOptions";
import { audible, channels, getMix, onPreview, subscribeMix } from "./mix";
import { defaultFigure, isFigure } from "../motion/figureCatalog";
import { styleFor } from "../motion/effectLibrary";
import { RecordedScore, validRecording } from "./recordedScore";
import { Instruments } from "./instruments";
import { warmTakes } from "./takeBank";
import { warmMaterials } from "./foley";
import { barLength, musicalSignal, Score } from "./score";
import { consecutiveMotion, recentPublicEvents } from "../motion/planCues";
import { record } from "../../choices";
import { sound, type Cue } from "./effects";
import { contactQueue } from "./syncFX";
import type { Volley } from "../../useLoopPlayback";
import { startVolley } from "./volleyAudio";
import { budget, planAudio, type Hearing } from "./planAudio";

const recordings = import.meta.glob<unknown>("./recordings/*.json", { eager:true, import:"default" });

type Input = Omit<Hearing, "board" | "observation"> & {
  field: RefObject<HTMLElement | null>;
  volley?: Volley;
  world?: World;
  board?: BoardMotion;
  observation?: SeatAvatarObservation;
};

function listen(field: HTMLElement | null) {
  let context: AudioContext | undefined, rack: Instruments | undefined;
  let prior: Hearing | undefined;
  let world: World | undefined;
  let timer: number | undefined;
  let score: Score | undefined;
  let recording: RecordedScore | undefined;
  let musicEnabled = false;
  let consent = false, online = false, serial = 0;
  // Losing focus or changing tabs keeps the mix and the musical clock alive.
  let pageActive = true;
  const choose = budget();
  let activeVolley: { plan: Volley; group: symbol; cancel: () => void } | undefined;
  function endVolley() {
    activeVolley?.cancel();
    activeVolley = undefined;
  }
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)");

  const contacts = contactQueue(field, cue => {
    if (!rack || !online || !pageActive || context?.state !== "running" || !getMix()[cue.bus]) return;
    sound(rack, cue, context.currentTime + .004, ++serial);
  });
  const cancelContacts = () => { contacts.clear(); endVolley(); };
  const visibility = () => { if (document.hidden) endVolley(); };
  document.addEventListener("visibilitychange", visibility);
  reduced.addEventListener("change", cancelContacts);

  function clearScore() {
    recording?.stop();
    recording = undefined;
    window.clearTimeout(timer);
    timer = undefined;
    score = undefined;
  }
  function startScore(downbeat?: number, fallback=false) {
    if (!rack || !world || timer !== undefined || recording) return;
    const track = recordings["./recordings/" + world + ".json"];
    if (!fallback && getMix().music && validRecording(track, world)) {
      const current = recording = new RecordedScore(rack, track);
      current.start(downbeat ?? rack.ctx.currentTime, () => {
        if (current !== recording) return;
        recording = undefined;
        startScore(undefined, true);
      });
      return;
    }
    let at = downbeat ?? rack.ctx.currentTime + .04, index = 0;
    score = new Score(rack, world, at);
    const tick = () => {
      timer = undefined;
      const mix = getMix();
      if (!rack || !world || !score || (!mix.music && !mix.ambience)) return;
      const now = rack.ctx.currentTime;
      // Do not replay bars missed during long main-thread stalls.
      if (at < now - .08) {
        at = now + .016;
        score = new Score(rack, world, at - index * barLength(world));
      }
      score.bar(index++, !!mix.music, !!mix.ambience);
      at += barLength(world);
      timer = window.setTimeout(tick, Math.max(150, (at - now - (document.hidden ? 1.2 : .49)) * 1000));
    };
    tick();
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
      if (!mix.music && recording) clearScore();
      if (mix.music && !musicEnabled && score) {
        const downbeat = score.transition(context.currentTime);
        clearScore();
        startScore(downbeat);
      }
      musicEnabled = !!mix.music;
      if (!mix.music && !mix.ambience) clearScore();
      else startScore();
    } catch {
      // Unsupported audio hardware and blocked autoplay must leave play intact.
      silence();
    }
  }
  function unlock(event: Event) {
    if (!event.isTrusted || !(event.target instanceof Element) || !event.target.closest(".game-shell")) return;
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
        const downbeat = rack && score?.transition(rack.ctx.currentTime);
        clearScore();
        world = input.world;
        startScore(downbeat);
      }
      if (online !== live) {
        online = live;
        refresh();
      }
      if (!board || !observation || !live) { endVolley(); prior = undefined; return; }
      const old = prior;
      prior = { ...input, board, observation, animated: input.animated && !reduced.matches,
        contacts: input.contacts && combatContactEnabled && combatHitCuesEnabled };
      if (!old || !rack || context?.state !== "running" || !pageActive) return;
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
      const cues = planAudio(old, document.hidden ? { ...prior, animated: false, contacts: false } : prior, now);
      const at = context.currentTime + .009;
      if (old.board.view !== board.view && consecutiveMotion(old.board, board) &&
        (board.view.receivedAt === undefined || now - board.view.receivedAt <= 400)) {
        const events = recentPublicEvents(old.board, board);
        const currentTurn = record(board.view.state.turn);
        if (record(old.board.view.state.turn).seq !== currentTurn.seq &&
            board.view.principal === "pilot:" + currentTurn.active) interfaceSound("turn");
        if (mix.cards && events.some(e => e.c === "mana.produce" || e.c === "mana.ability")) {
          rack.recorded("cards", at, "mana", .32, 0);
        }
        if (mix.combat) {
          const declaration = events.find(e => (e.c === "combat.attack" || e.c === "combat.block") &&
            Array.isArray(e.cards) && e.cards.length > 0);
          if (declaration) rack.recorded("combat", at, declaration.c === "combat.block" ? "block" : "ability", .32, 0);
        }
      }
      const playing = recording ?? score;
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
