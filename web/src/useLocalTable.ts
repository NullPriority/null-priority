import { useEffect, useLayoutEffect, useRef, useState, type RefObject } from "react";
import type { Seat, Selection } from "./duelDecks";
import type { LobbyNavigationGuard } from "./lobbyRoutes";
import { api, beginGuestSession, errorMessage, type Guest, type Room, type RoomDeckSource } from "./api";
import type { LocalAiLevel, MatchRules } from "./api/types/rooms";
import { matchRulesOptions } from "./RoomGameSetup";
import { useDuelArrival } from "./tabletop/useTableArrival";

// Owned by this signed-in lobby only. Private imports never enter browser
// storage, another player's lobby or a URL.
export type LauncherDrafts = {
  duel?: { seat: Seat; mine: Selection; theirs: Selection; difficulty: LocalAiLevel; life: number; map: string; rules?: MatchRules };
  demo?: { initial: LocalAiLevel; mode: "duel" | "pod" | "watch"; difficulty: LocalAiLevel; life: number; order: number[]; rules?: MatchRules };
};

export type TableLauncherProps = {
  drafts?: RefObject<LauncherDrafts>;
  launcherDrafts?: RefObject<LauncherDrafts>;
  nativeMatches?: boolean;
  nativePriority?: boolean;
  navigationGuard?: RefObject<LobbyNavigationGuard | null>;
  onBusy?: (busy: boolean) => void;
  initialDifficulty?: LocalAiLevel;
  meridian?: boolean;
  guest: Guest | null;
  onGuest?: (player: Guest) => void;
  onRoom: (room: Room, code: string, player: Guest, rules?: MatchRules) => void;
  onExit: () => void;
};

export type TableDeck = { name: string; commander: string } & (
  { list: string; url?: never; source?: never } |
  { url: string; list?: never; source?: never } |
  { source: RoomDeckSource; list?: never; url?: never }
);
type Setup = { lineup: TableDeck[]; watch: boolean; difficulty: LocalAiLevel; life: number; name: string; map?: string; rules: MatchRules };
type Table = { room: Room; invite_code: string; rules: MatchRules };
type Phase = "opening" | "checking" | "starting" | "cancelling";

async function submitDecks(room: string, { lineup, watch, difficulty }: Setup, stopped: () => boolean, checked: () => void) {
  async function submit(deck: TableDeck, index: number) {
    try {
      if (index === 0 && !watch) {
        // Imported lists are session-only. Saved and shared decks keep the original immutable source ID.
        await api.deck(room, deck.name, deck.source ? "" : deck.commander, deck.list ?? "", deck.url,
          undefined, deck.source ?? {}, undefined, false, deck.source ? undefined : "session");
      } else {
        await api.addLocalAiSeat(room, "ABCD"[index], {
          name: deck.name, difficulty,
          ...(deck.source ?? { commander: deck.commander, decklist: deck.list, source_url: deck.url }),
          ...(index === 0 ? { replace_own_seat: true } : {}),
        });
      }
      if (!stopped()) checked();
    } catch (error) {
      const who = index === 0 && !watch ? "Your deck" : "Bot " + "ABCD"[index];
      throw new Error(who + " · " + (deck.commander || deck.name) + " · " + errorMessage(error, "Deck check failed."));
    }
  }
  const results = await Promise.allSettled(lineup.map((deck, i) => watch && i === 0 ? undefined : submit(deck, i)));
  for (const result of results) if (result.status === "rejected") throw result.reason;
  // Converting the host to a spectator must be the last successful seat write.
  if (watch && !stopped()) await submit(lineup[0], 0);
}

function reviewIssue(room: Room, { lineup, watch, difficulty }: Setup) {
  for (let i = 0; i < lineup.length; i++) {
    const seat = room.seats.find(row => row.seat === "ABCD"[i]);
    if (seat?.deck && seat.ready && (i === 0 && !watch ? seat.mine
      : seat.local_ai && seat.local_ai_difficulty === difficulty)) continue;
    const report = seat?.deck?.preflight;
    const cards = report?.problem_card_names ?? report?.affected_cards?.map(card => card.name) ?? [];
    const examples = cards.length ? " Check " + cards.slice(0, 3).join(", ") + (cards.length > 3 ? " and more." : ".") : "";
    return (i === 0 && !watch ? "Your deck" : "The bot’s deck") +
      " needs review." + examples + " Open the prepared table for details.";
  }
  return "";
}

/** One ordinary private room per explicit click. No background seat assignment or external pilot. */
export function useLocalTable({ guest, meridian, onGuest, onRoom, navigationGuard, onBusy, nativeMatches, nativePriority }: TableLauncherProps, previewMap?: string) {
  const [phase, setPhase] = useState<Phase>();
  const [count, setCount] = useState(0);
  const [seconds, setSeconds] = useState(0);
  const [problem, setProblem] = useState("");
  const [leaving, setLeaving] = useState(false);
  const [prepared, setPrepared] = useState<Table>();
  const [arrival, setArrival] = useState<{ roomId?: string; guestId?: string; map?: string }>();
  const alive = useRef(true);
  const pending = useRef(false);
  const cancelled = useRef(false);
  const busy = Boolean(phase);
  useDuelArrival(Boolean(arrival || (meridian && previewMap)), arrival?.guestId ?? guest?.guest_id,
    arrival?.roomId, arrival?.map ?? previewMap, count, Boolean(meridian));

  // The same guard handles header links, browser history and account exits.
  // Once Start is submitted, stay here until we know which table to open.
  useLayoutEffect(() => {
    if (!busy || !navigationGuard) return;
    const hold = () => setLeaving(true);
    navigationGuard.current = hold;
    return () => { if (navigationGuard.current === hold) navigationGuard.current = null; };
  }, [busy, navigationGuard]);
  useLayoutEffect(() => {
    if (!busy || !onBusy) return;
    onBusy(true);
    return () => onBusy(false);
  }, [busy, onBusy]);

  useEffect(() => {
    alive.current = true;
    return () => { alive.current = false; cancelled.current = true; };
  }, []);
  useEffect(() => {
    if (!busy) return;
    const begin = Date.now();
    const timer = window.setInterval(() => setSeconds(Math.floor((Date.now() - begin) / 1000)), 1000);
    return () => window.clearInterval(timer);
  }, [busy]);

  function cancel() {
    if (phase !== "checking" && phase !== "opening") return;
    cancelled.current = true;
    setLeaving(false);
    setArrival(undefined);
    setPhase("cancelling");
  }

  async function launch(setup: Setup, custom = false) {
    const { lineup, life, name, map, rules } = setup;
    if (pending.current || prepared || (!guest && !name.trim())) return;
    if (rules !== "reference" && (!nativeMatches || rules === "native-priority" && !nativePriority)) {
      setProblem("The selected native rules profile is unavailable.");
      return;
    }
    const size = lineup.length;
    if (size !== 2 && size !== 4) return;
    pending.current = true;
    cancelled.current = false;
    const stopped = () => !alive.current || cancelled.current;
    setProblem("");
    setLeaving(false);
    setCount(0);
    setSeconds(0);
    setPhase("opening");
    if (!custom) setArrival({ guestId: guest?.guest_id, map });
    let temporary: string | undefined;
    let heartbeat: number | undefined;
    try {
      let player = guest;
      if (!player) {
        beginGuestSession();
        player = (await api.guest(name.trim())).guest;
        if (!alive.current) return;
        onGuest?.(player);
      }
      if (stopped()) return;
      const table = await api.createRoom(size, "invite");
      const id = table.room.room_id;
      temporary = id;
      if (stopped()) return;
      if (custom) {
        temporary = undefined;
        onRoom(table.room, table.invite_code, player, rules);
        return;
      }
      setArrival({ guestId: player.guest_id, roomId: id, map: map || table.room.table_map });
      if (map) {
        await api.setTableMap(id, map);
        if (stopped()) return;
      }
      setPhase("checking");
      heartbeat = window.setInterval(() => {
        if (!stopped()) void api.room(id).catch(() => {});
      }, 15000);
      await submitDecks(id, setup, stopped, () => setCount(n => n + 1));
      if (stopped()) return;
      const { room } = await api.room(id);
      if (stopped()) return;
      const issue = reviewIssue(room, setup);
      // A reviewed deck is recoverable. A Start without a response may also have succeeded.
      temporary = undefined;
      if (issue) {
        setPrepared({ ...table, room, rules });
        setProblem(issue);
        return;
      }
      setPhase("starting");
      try {
        const { game_id } = await api.start(id, {
          first_player: "random", starting_life: size === 2 ? life : 40, ...matchRulesOptions(rules),
        });
        if (alive.current) onRoom({ ...room, game_id }, table.invite_code, player, rules);
      } catch (cause) {
        if (alive.current) setPrepared({ ...table, room, rules });
        throw cause;
      }
    } catch (cause) {
      if (!stopped()) setProblem(errorMessage(cause, "Couldn’t prepare the table. Please try again."));
    } finally {
      window.clearInterval(heartbeat);
      if (temporary) await api.leaveRoom(temporary).catch(() => {});
      pending.current = false;
      if (alive.current) { setPhase(undefined); setArrival(undefined); }
    }
  }

  const leaveHint = leaving && busy && phase !== "cancelling"
    ? phase === "starting" ? "Wait for the table to open." : "Cancel setup before leaving this page."
    : "";
  return { phase, busy, problem: problem || leaveHint, prepared, count, seconds, cancel, launch };
}
