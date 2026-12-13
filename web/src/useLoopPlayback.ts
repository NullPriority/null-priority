import { useEffect, useMemo, useState } from "react";
import type { DetectedLoop, LoopResult } from "./api";

export type Volley = {
  id: string; source: string; feeder: string; start: number;
  hits: { seat: string; at: number; end: boolean; first: boolean }[];
};

// The server has already applied the entire approved prefix. This clock
// only reveals its public result. It cannot make or repeat a game command.
export function planVolley(result: LoopResult, start: number): Volley | undefined {
  const src = result.damage_motion;
  const segments = result.playback;
  if (!src || !segments?.length || result.completed < 1 || result.completed > 512 ||
    segments.some(s => !Number.isSafeInteger(s.repeats) || s.repeats < 1 || s.repeats > s.starting_life)
    || segments.reduce((n, s) => n + s.repeats, 0) !== result.completed) return;
  const hits: Volley["hits"] = [];
  let time = 0;
  for (const segment of segments) {
    time += 760;
    for (let i = 0; i < segment.repeats; i++) {
      if (i) time += i === 1 ? 208 : i === 2 ? 148 : i === segment.repeats - 1 ? 161 : result.completed < 25 ? 148 : 82;
      hits.push({ seat: segment.seat, at: time, first: !i, end: i === segment.repeats - 1 });
    }
  }
  // Keep the launch readable and compress the long tail of unusually
  // large plans. The scene and the life readouts share these deadlines.
  if (time > 13000) {
    const scale = (13000 - 760) / (time - 760);
    for (const hit of hits) hit.at = 760 + (hit.at - 760) * scale;
  }
  return { id: result.id, start, hits, source: src.source, feeder: src.feeder };
}

// Display the steps this viewer saw in the proposal, never a reconstruction
// from the final board. Only a completed repeat advances the public counts.
export function useLoopPlayback(result: LoopResult | null | undefined, meridian = false, motion = true,
  proposal?: DetectedLoop | null, scope = "", terminal = false) {
  const [plan, setPlan] = useState<{ scope: string; id: string; steps: string[] }>();
  useEffect(() => {
    if (meridian && proposal?.steps?.length) {
      setPlan({ scope, id: proposal.id, steps: proposal.steps.map(step => step.description) });
    }
  }, [meridian, proposal, scope]);
  const total = result?.completed ?? 0;
  const detailed = result?.playback?.length || result?.life_playback?.length || result?.mana_playback
    || result?.token_playback?.refs.length || result?.mill_playback || result?.turn_playback || result?.counter_playback;
  const id = result && (meridian || detailed) && Number.isSafeInteger(total) && total > 0 ? result.id : undefined;
  const [cursor, setCursor] = useState<{ id: string; played: number; step?: number }>();
  const played = cursor && cursor.id === id ? cursor.played : 0;
  const steps = plan && plan.scope === scope && plan.id === id ? plan.steps : undefined;
  // A repeated lifecycle packet for the same result must not restart the clock.
  const start = useMemo(() => performance.now(), [id]);
  const volley = useMemo(() => id && result && meridian && motion && !window.matchMedia("(prefers-reduced-motion: reduce)").matches
    ? planVolley(result, start) : undefined, [id, start, meridian, motion]);
  const count = volley ? 1 : steps?.length || 1;
  const done = played > total;
  useEffect(() => {
    if (!id || done) return;
    // Readable first pass, then accelerate. Use absolute deadlines so a
    // blocked frame or a large prefix cannot add a timer delay per ability.
    const first = meridian ? Math.min(1050, count * 240) : 100;
    const interval = meridian ? Math.min(count * 105, 400, (8000 - first) / Math.max(1, total - 1)) : 100;
    const last = volley ? volley.hits[total - 1].at : first + (total - 1) * interval;
    // Let the last hit, defeated figure and table settle before replacing
    // the board. A live game must never wait through a victory hold.
    const finish = last + (volley && terminal ? 1900 : volley ? 640 : meridian ? 380 : 100);
    let timer: number;
    let hits = 0;
    const tick = () => {
      const elapsed = performance.now() - start;
      if (elapsed >= finish) {
        setCursor({ id, played: total + 1 });
        return;
      }
      let next = finish;
      let step = 0;
      if (volley) {
        while (hits < total && volley.hits[hits].at <= elapsed) hits++;
        if (hits < total) next = volley.hits[hits].at;
      } else if (elapsed >= last) {
        hits = total;
      } else {
        hits = elapsed < first ? 0 : Math.min(total - 1, 1 + Math.floor((elapsed - first) / interval));
        const base = hits ? first + (hits - 1) * interval : 0;
        const duration = (hits ? interval : first) / count;
        step = Math.min(count - 1, Math.max(0, Math.floor((elapsed - base) / duration)));
        next = base + (step + 1) * duration;
      }
      setCursor({ id, played: hits, step });
      timer = window.setTimeout(tick, Math.max(1, Math.ceil(next - elapsed)));
    };
    tick();
    return () => window.clearTimeout(timer);
  }, [id, done, start, total, volley, count, meridian, terminal]);
  useEffect(() => {
    if (!id || !meridian) return;
    const media = window.matchMedia("(prefers-reduced-motion: reduce)");
    const stop = () => { if (!motion || media.matches || document.hidden) setCursor({id, played: total + 1}); };
    stop();
    media.addEventListener("change", stop);
    document.addEventListener("visibilitychange", stop);
    return () => {
      media.removeEventListener("change", stop);
      document.removeEventListener("visibilitychange", stop);
    };
  }, [id, total, meridian, motion]);

  const [retired, setRetired] = useState<string>();
  const lastHit = volley?.hits[played - 1];
  const departure = lastHit?.end ? id + ":" + lastHit.seat : undefined;
  useEffect(() => {
    if (!departure) return;
    const timer = window.setTimeout(() => setRetired(departure), terminal && played === total ? 760 : 470);
    return () => window.clearTimeout(timer);
  }, [departure, played, total, terminal]);
  const leaving = departure && departure !== retired ? lastHit?.seat : undefined;
  if (!id || !result || done || (meridian && (!motion || document.hidden
    || window.matchMedia("(prefers-reduced-motion: reduce)").matches))) return null;
  const lives = new Map<string, number>();
  let remaining = played;
  for (const segment of result.playback ?? []) {
    const repeats = Math.min(segment.repeats, remaining);
    lives.set(segment.seat, segment.starting_life - repeats);
    remaining -= repeats;
  }
  for (const change of result.life_playback ?? []) {
    lives.set(change.seat, change.starting_life + played * change.delta);
  }
  const tokens = result.token_playback;
  const hiddenTokens = new Set(tokens?.refs.slice(played * tokens.per_repeat) ?? []);
  const mana = result.mana_playback;
  const manaGain = mana && played > 0 ? {
    seat: mana.seat,
    text: Object.entries(mana.gain).map(([color, amount]) =>
      amount * played === 1 ? `{${color}}` : `${amount * played} × {${color}}`).join(" "),
  } : null;
  const mill = result.mill_playback;
  const milled = mill ? played * mill.per_repeat : 0;
  const millProgress = mill ? {
    seat: mill.seat, library: mill.starting_library - milled, graveyard: mill.starting_graveyard + milled,
    hidden: new Set(mill.refs.slice(milled)),
  } : null;
  const turnGain = result.turn_playback && played > 0 ? {
    seat: result.turn_playback.seat, count: played * result.turn_playback.per_repeat, advances: result.turn_playback.advances,
  } : null;
  const step = played < total ? (cursor?.id === id ? cursor.step ?? 0 : 0) : undefined;
  return { volley, leaving, played, total, lives, hiddenTokens, manaGain, turnGain, counterGain: result.counter_playback, millProgress,
    meridian, steps, step, tokenCount: tokens && played * tokens.per_repeat,
    skip: () => setCursor({ id, played: total + 1 }) };
}
