import { createContext, useContext, useLayoutEffect, useMemo, useState } from "react";
import type { GameLifecycle, Room } from "../api";
import { arrivalStyles, type ArrivalStyle } from "./arrivalAppearance";
import { availableFigures, isFigure, type Figure } from "./motion/figureCatalog";
import { readEffects, type Loadout } from "./motion/effectLibrary";
import { evolves, localPrint, sleeveStyles, stockSleeve, type Sleeve, type SleeveStyle } from "./sleeveArt";
import { worldSetting, type Setting } from "./scene/worlds";
import { readStorageJson, removeStorageKey, writeStorageJson } from "../storageUtils.ts";

// Session-only. Never derive permission from saved preferences or display names.
export const KeeperOwner = createContext<string | undefined>(undefined);
export function useKeeperAccess(guest: string) {
  const owner = useContext(KeeperOwner);
  return Boolean(owner) && owner === guest;
}

export type DeckLook = {
  figure?: Figure;
  sleeve?: SleeveStyle;
  entry?: ArrivalStyle;
  environment?: Setting;
  effects?: Loadout;
};

const key = (guest: string, type: string, id: string) =>
  "np:meridian:looks:1:" + JSON.stringify([guest, type, id]);

function read(guest: string, type: string, id: string) {
  return readStorageJson<any>(key(guest, type, id), null);
}

function write(guest: string, type: string, id: string, value: unknown) {
  if (value) return writeStorageJson(key(guest, type, id), value);
  return removeStorageKey(key(guest, type, id));
}

// Deck and profile values are deliberately stored separately. A revision copies
// only its own overrides, so later profile changes still reach inherited fields.
export function readLook(guest: string, deck?: string, canUseKeeper = false): DeckLook {
  const data = deck ? read(guest, "look", deck) : read(guest, "defaults", "");
  if (!data || typeof data !== "object") return {};
  const result: DeckLook = {
    figure: isFigure(data.figure) && availableFigures(canUseKeeper).includes(data.figure) ? data.figure : undefined,
    sleeve: sleeveStyles.find(name => data.sleeve === name),
    entry: arrivalStyles.find(name => data.entry === name),
    environment: data.environment && worldSetting(data.environment) === data.environment ? data.environment : undefined,
    effects: data.effects && typeof data.effects === "object" && Object.keys(data.effects).length
      ? readEffects(data.effects) : undefined,
  };
  return Object.fromEntries(Object.entries(result).filter(([, value]) => value !== undefined));
}

export function resolveLook(guest: string, deck?: string, canUseKeeper = false): DeckLook {
  return { ...readLook(guest, undefined, canUseKeeper), ...(deck ? readLook(guest, deck, canUseKeeper) : {}) };
}

export function saveLook(guest: string, deck: string | undefined, look: DeckLook, canUseKeeper = false) {
  if (look.figure && !availableFigures(canUseKeeper).includes(look.figure)) {
    look = { ...look, figure: undefined };
  }
  return write(guest, deck ? "look" : "defaults", deck ?? "", Object.values(look).some(Boolean) ? look : null);
}

// A submitted revision can have a different ID than the saved deck. Remember
// only explicit local selections. Never match by name, card list or commander.
export function rememberSource(guest: string, type: "submitted" | "practice", id: string, source?: string) {
  if (source && source !== id) write(guest, type, id, source);
}

export function sourceDeck(guest: string, type: "submitted" | "practice", id: string) {
  const source = read(guest, type, id);
  return typeof source === "string" && source ? source : type === "submitted" ? id : undefined;
}

export function dressGame(guest: string, game: string, deck?: string, seat = "A") {
  pinSleeve(guest, game, seat, resolveLook(guest, deck).sleeve);
  if (!deck) return;
  const previous = read(guest, "matches", "");
  const entries: unknown[] = Array.isArray(previous) ? previous : [];
  write(guest, "matches", "", [[game, deck], ...entries.filter(v => Array.isArray(v) && v[0] !== game).slice(0, 99)]);
}

export function dressRoom(guest: string, room: Room, game = room.game_id) {
  if (game && room.seats.length) {
    write(guest, "table-map", game, room.table_map);
    write(guest, "map-seed", game, room.room_id);
    write(guest, "codex", game, room.seats.filter(row => row.codex).map(row => row.seat));
    const localSeats = room.seats.filter(row => row.local_ai).map(row => row.seat);
    write(guest, "local-ai", game, localSeats.length ? localSeats : undefined);
  }
  const mine = room.seats.find(seat => seat.mine && !seat.codex);
  if (game && mine && !room.spectator) dressGame(guest, game,
    mine.deck && !mine.deck.followed ? sourceDeck(guest,"submitted",mine.deck.deck_id) : undefined, mine.seat);
}

export function useCosmeticRoster(guest: string, game: string, kind: "codex" | "local-ai" = "codex") {
  return useMemo(() => {
    const stored = read(guest, kind, game);
    return Array.isArray(stored) ? stored.filter((v): v is string => typeof v === "string") : [];
  }, [guest, game, kind]);
}

export const milestones = [0, 1, 4, 10] as const;
export const ranks = {
  Eclipse: ["First light", "Waxing moon", "Corona", "Totality"],
  Nightbloom: ["Seed", "Unfurling", "Rosefire", "Golden eye"],
};
export type Evolving = keyof typeof ranks;
export const rankOf = (count: number) => milestones.filter(bound => bound <= count).length - 1;

// Keep legacy stamps. Each win is a second, independently idempotent point.
function stamps(guest: string, style: Evolving, wins = false) {
  const rows = read(guest, style.toLowerCase(), wins ? "wins" : "");
  return Array.isArray(rows) ? [...new Set(rows.filter((v): v is string => typeof v === "string" && !!v))].slice(0, 10) : [];
}

export function progress(guest: string, style: Evolving) {
  const played = stamps(guest, style);
  const wins = stamps(guest, style, true).filter(id => played.includes(id)).length;
  const points = Math.min(10, played.length + wins);
  return { points, wins, games: played.length, rank: rankOf(points) };
}

export function useLobbyMap(guest: string, game: string) {
  return useMemo(() => worldSetting(read(guest, "table-map", game)), [guest, game]);
}

export function useBoardSeed(guest: string, game: string): string {
  return useMemo(() => {
    const seed = read(guest, "map-seed", game);
    return typeof seed === "string" && seed ? seed : game;
  }, [guest, game]);
}

export function matchLook(guest: string, game: string, canUseKeeper = false) {
  const rows = read(guest, "matches", "");
  const deck = Array.isArray(rows) && rows.find(v => Array.isArray(v) && v[0] === game)?.[1];
  return resolveLook(guest, typeof deck === "string" ? deck : undefined, canUseKeeper);
}

export function useDeckLook(guest: string, game: string) {
  const canUseKeeper = useKeeperAccess(guest);
  return useMemo(() => matchLook(guest, game, canUseKeeper), [game, guest, canUseKeeper]);
}

export const tableSleeveKey = (guest: string) => "np:meridian:sleeve:1:" + guest;
type Pin = { seat: string; style: SleeveStyle | "Custom"; rank: number; art?: string };

// Independent of the revision alias cache. Never re-resolve a deck on rejoin.
function pinSleeve(guest: string, game: string, seat: string, preset?: SleeveStyle): Pin {
  const previous: Pin = read(guest, "locked", game);
  if (previous?.seat === seat && (previous.style === "Custom" || sleeveStyles.includes(previous.style))
      && Number.isInteger(previous.rank) && previous.rank >= 0 && previous.rank <= 3) return previous;
  const saved = readStorageJson<{ style?: string; print?: string } | null>(tableSleeveKey(guest), null) ?? undefined;
  const style = preset ?? sleeveStyles.find(id => id === saved?.style) ?? sleeveStyles["ABCD".indexOf(seat)] ?? "Meridian";
  const pin: Pin = { seat, style, rank: evolves(style) ? progress(guest, style).rank : 0 };
  if (!preset && saved?.style === "Custom" && typeof saved.print === "string") {
    // A single local raster may back many ongoing games. Never put pixels on the wire.
    const last = read(guest, "lastPrint", "");
    const art = typeof last === "string" && read(guest, "print", last) === saved.print
      ? last : crypto.getRandomValues(new Uint32Array(4)).join("-");
    if (art === last || write(guest, "print", art, saved.print)) {
      write(guest, "lastPrint", "", art);
      pin.style = "Custom";
      pin.art = art;
    }
  }
  write(guest, "locked", game, pin);
  return pin;
}

// Release local copies when their last game ends, even if a different print
// has since replaced the player's default. No artwork enters a match record.
function releasePrint(guest: string, game: string) {
  const pin: Pin = read(guest, "locked", game);
  if (!pin?.art || !write(guest, "locked", game, null)) return;
  const prefix = key(guest, "locked", "").slice(0, -2);
  try {
    for (let i = 0; i < localStorage.length; i++) {
      const slot = localStorage.key(i);
      if (slot?.startsWith(prefix) && JSON.parse(localStorage.getItem(slot) ?? "null")?.art === pin.art) return;
    }
    write(guest, "print", pin.art, null);
    if (read(guest, "lastPrint", "") === pin.art) write(guest, "lastPrint", "", null);
  } catch { /* If storage is unavailable, retain the shared print. */ }
}

export function useMatchSleeve(guest: string, game: string, seat: string, preset: SleeveStyle | undefined,
  lifecycle: GameLifecycle | null | undefined, turns: number, online: boolean) {
  const [lock, setLock] = useState<{ id: string; sleeve: Sleeve }>();
  const id = JSON.stringify([guest, game, seat]);
  const seated = Boolean(seat && game && lifecycle?.game_id === game && lifecycle.seat === seat
    && !lifecycle.spectator && lifecycle.role === "player");
  useLayoutEffect(() => {
    if (!seated) return;
    const pin = pinSleeve(guest, game, seat, preset);
    if (pin.style !== "Custom") {
      setLock({ id, sleeve: stockSleeve(pin.style, pin.rank) });
      return;
    }
    let cancelled = false;
    void localPrint(read(guest, "print", pin.art ?? "")).catch(() => stockSleeve("Meridian"))
      .then(sleeve => { if (!cancelled) setLock({ id, sleeve }); });
    return () => { cancelled = true; };
  }, [guest, game, seat, id, seated, preset]);
  const sleeve = lock?.id === id ? lock.sleeve : undefined;
  const style = sleeve?.style;
  const finished = seated && (lifecycle?.status === "complete" || lifecycle?.status === "aborted");
  useLayoutEffect(() => {
    if (finished && style === "Custom") releasePrint(guest, game);
  }, [guest, game, finished, style]);
  const [earned, setEarned] = useState<{ id: string; text: string }>();
  const played = online && seated && lifecycle?.status === "active" && turns > 0;
  const won = online && seated && lifecycle?.status === "complete" && lifecycle.game_over
    && !lifecycle.draw && lifecycle.winner === seat;
  useLayoutEffect(() => {
    if (!evolves(style) || (!played && !won)) return;
    const before = progress(guest, style);
    if (before.points >= 10) return;
    const games = stamps(guest, style);
    if (stamps(guest, style === "Nightbloom" ? "Eclipse" : "Nightbloom").includes(game)) return;
    const wins = stamps(guest, style, true);
    // A terminal replay alone cannot create participation. A prior live stamp
    // can still collect its win after a network interruption.
    if (played && !games.includes(game)) write(guest, style.toLowerCase(), "", [...games, game]);
    else if (won && games.includes(game) && !wins.includes(game)) write(guest, style.toLowerCase(), "wins", [...wins, game]);
    else return;
    const after = progress(guest, style);
    if (after.points > before.points) setEarned({ id, text: style + " · " + (won ? "First turn +1 · Win bonus +1" : "First turn +1") +
      " · " + after.points + "/10" +
      (after.rank > (sleeve?.rank ?? before.rank) ? " · " + ranks[style][after.rank] + " unlocked" : "") });
  }, [id, guest, game, played, won, style, sleeve]);
  return { sleeve, notice: earned?.id === id ? earned.text : undefined };
}
