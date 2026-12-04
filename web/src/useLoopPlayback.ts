import { useEffect, useState } from "react";
import type { LoopResult } from "./api";

export function useLoopPlayback(result: LoopResult | null | undefined) {
  const [cursor, setCursor] = useState<{ id: string; played: number }>();
  const id = result && (result.playback?.length || result.life_playback?.length || result.mana_playback
    || result.token_playback?.refs.length || result.mill_playback || result.turn_playback)
    ? result.id : undefined;
  const total = result?.completed ?? 0;
  const played = cursor && cursor.id === id ? cursor.played : 0;

  useEffect(() => {
    if (!id || played > total) return;
    const timer = window.setTimeout(() => setCursor({ id, played: played + 1 }), 100);
    return () => window.clearTimeout(timer);
  }, [id, played, total]);

  if (!id || !result || played > total) return null;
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
  return { played, total, lives, hiddenTokens, manaGain, turnGain, counterGain: result.counter_playback, millProgress,
    skip: () => setCursor({ id, played: total + 1 }) };
}
