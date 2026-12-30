import type { Figure, Preset } from "./figureCatalog";
export type { Figure, Preset } from "./figureCatalog";
export type SeatEmote = { id: string; seat: string; preset?: Preset; captionUntil?: number };

export type SeatAvatarObservation = {
  scope: string;
  revision: number;
  full: boolean;
  turn: number;
  online: boolean;
  receivedAt?: number;
  emotes?: readonly SeatEmote[];
  figures?: Record<string, Figure>;
  // Local end-of-game gestures never send an emote to other players.
  pose?: { defeated: readonly string[]; winner?: string };
};

type SeatAppearance = { id: string; active: boolean; priority: boolean; emote?: SeatEmote };

export type SeatAvatarVisit = SeatAvatarObservation & SeatAppearance;

export const nodLength = 220;
export const glintLength = 200;
export const emoteLength = 790;

export function planSeatAvatar(previous: SeatAvatarVisit | undefined, next: SeatAvatarVisit, now: number) {
  const live = Boolean(previous && previous.scope === next.scope && previous.online && next.online
    && next.revision >= previous.revision && !(next.full && next.revision !== previous.revision));
  if (!previous || !live) return { reset: true, nod: false, glint: false, emote: false };
  const fresh = next.receivedAt === undefined || now - next.receivedAt <= 400;
  return {
    reset: false,
    nod: fresh && next.active && next.turn > previous.turn,
    glint: fresh && next.priority && !previous.priority,
    emote: Boolean(next.emote && next.emote.seat === next.id && previous.emote?.id !== next.emote.id),
  };
}

export function avatarCueProgress(now: number, start: number | undefined, duration: number): number {
  if (start === undefined || now >= start + duration) return 0;
  return Math.sin(Math.PI * Math.max(0, (now - start) / duration));
}
