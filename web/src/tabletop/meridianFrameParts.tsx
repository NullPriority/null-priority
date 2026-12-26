import { Component, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { interfaceSound } from "./audio/interfaceSound";
import { captions } from "./motion/figureCatalog";
import type { SeatAvatarObservation, SeatEmote } from "./motion/seatAvatarMotion";
import type { BoardMotion } from "./motion/planCues";
import type { BattlefieldGroupSelection } from "./battlefieldGroup.ts";
import type { useLoopPlayback } from "../useLoopPlayback";
import type { Rect, SceneSeat } from "./scene/boardLayout";
import feedback from "./seatFeedback.module.css";

export type RectSize = Pick<Rect, "width" | "height">;
export type OpenGallery = { key: string; group?: BattlefieldGroupSelection; origin: Rect; anchor?: DOMRect; scope?: string };
export type CapturedBoard = {
  pointerId: number; motion: BoardMotion; size: RectSize; compact: boolean; pair: boolean; ultrawide: boolean;
  opponent?: string; handClearance: number; pages: Readonly<Record<string, number>>;
};

export class SceneBoundary extends Component<{ failure: () => void; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  componentDidCatch() { this.props.failure(); }
  render() { return this.state.failed ? null : this.props.children; }
}

export function position(rect: Rect, origin: { x: number; y: number } = { x: 0, y: 0 }) {
  return { left: rect.x - origin.x, top: rect.y - origin.y, width: rect.width, height: rect.height };
}

// Expiring a text bubble must not re-render the 3D table.
export function SeatName({ seat, emote }: { seat: SceneSeat; emote?: SeatEmote }) {
  const [visible, setVisible] = useState<string>();
  useLayoutEffect(() => {
    const remaining = (emote?.captionUntil ?? 0) - performance.now();
    if (!emote?.preset || remaining <= 0 || document.hidden) { setVisible(undefined); return; }
    setVisible(emote.id);
    const clear = () => setVisible(undefined);
    const timer = window.setTimeout(clear, remaining);
    document.addEventListener("visibilitychange", clear);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", clear);
    };
  }, [emote]);
  const speech = emote?.preset && visible === emote.id ? captions[emote.preset] : undefined;
  return <strong data-default-name={!speech && seat.name === "Seat " + seat.id || undefined} data-emote-seat={speech ? seat.id : undefined}>{speech ?? seat.name}</strong>;
}

// Listen to the turn boundary independently of the audio renderer. A full
// snapshot after reconnect establishes the baseline, never a second chime.
export function YourTurn({ observation, active, motion }: {
  observation?: SeatAvatarObservation; active: boolean; motion: boolean;
}) {
  const scope = observation?.online ? observation.scope : undefined;
  const turn = observation?.turn;
  const previous = useRef<{ scope?: string; turn?: number }>({});
  const [visible, setVisible] = useState(false);
  useLayoutEffect(() => {
    const last = previous.current;
    previous.current = { scope, turn };
    if (!scope || last.scope !== scope || !active || !turn || last.turn === undefined || turn <= last.turn) {
      setVisible(false);
      return;
    }
    interfaceSound("turn");
    setVisible(true);
    const timer = window.setTimeout(() => setVisible(false), 1800);
    return () => window.clearTimeout(timer);
  }, [scope, turn, active]);
  return visible ? <div className={feedback.yourTurn} data-motion={motion || undefined}
    role="status" data-testid="your-turn-banner">Your turn</div> : null;
}

export function applyVolleySeatPreview(
  currentSeats: readonly SceneSeat[],
  prior: { scope: string; rows: readonly SceneSeat[] } | null,
  boardMotion: BoardMotion | undefined,
  playback: ReturnType<typeof useLoopPlayback> | undefined,
): readonly SceneSeat[] {
  const volley = playback?.volley;
  if (!volley || !prior || prior.scope !== boardMotion?.scope) return currentSeats;
  return currentSeats.map(seat => {
    const previous = prior.rows.find(item => item.id === seat.id);
    if (!previous || !playback) return seat;
    if (playback.lives.has(seat.id)) return {
      ...seat, lanes: previous.lanes, hand: previous.hand,
      zones: { ...previous.zones, lib: { count: previous.zones.lib.count } },
    };
    const original = previous.lanes.creatures.find(card => card.id === volley.feeder);
    if (!original || original.faceDown) return seat;
    const count = (card: typeof original) => card.counters?.find(([kind]) => kind === "+1/+1")?.[1] ?? 0;
    // Only interpolate a confirmed one-per-repeat change, never guess a buff.
    const creatures = seat.lanes.creatures.map(card => {
      if (card.id !== original.id || card.faceDown || count(card) - count(original) !== playback.total) return card;
      const start = original.stats?.split("/").map(Number);
      const end = card.stats?.split("/").map(Number);
      const linear = start?.length === 2 && end?.length === 2 && start.every((n, i) => end[i] - n === playback.total);
      return {
        ...card, stats: linear ? start.map(n => n + playback.played).join("/") : card.stats,
        counters: card.counters?.map(([name, n]) => [name, name === "+1/+1" ? count(original) + playback.played : n] as const),
      };
    });
    return { ...seat, lanes: { ...seat.lanes, creatures } };
  });
}
