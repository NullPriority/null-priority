import { list, record } from "../../choices.ts";
import type { JsonValue } from "../../generated/protocol.ts";
import { changedFaces } from "./outcomeMotion/pileFaces.ts";
import { departureSet } from "./publicDepartures.ts";
import { consecutiveMotion, departedRef, recentPublicEvents, type BoardMotion } from "./planCues.ts";

type Change = { name: string; delta: number };
type Pile = "gy" | "ex" | "cmd";
type PileZone = Pile | "lib" | "hand";
type PileFlight = { kind: "pile"; seat: string; from: PileZone; to: PileZone; count: number };
type Tuck = { kind: "tuck"; seat: string; ref: string; from: "bf"; to: "lib"; count: 1 };
export type TransferEndpoint = { seat: string; zone: Pile | "bf" };
type TransferCue = { kind: "transfer"; ref: string; from: TransferEndpoint; to: TransferEndpoint };

export const bottomArrivalMs = 810;
export const publicTransferMs = 640;
export function exileStepMs(count: number) {
  return Math.max(36, Math.round(publicTransferMs / (1 + .29 * (count - 1))));
}
export type BottomMove = { kind: "bottom"; ref: string; seat: string; destination: "gy" | "bf" };

// Both moves can be committed in one observation. Use only the public
// journal and the newly visible face, never the library or a deck list.
export function publicBottomMove(previous: BoardMotion, current: BoardMotion): BottomMove | undefined {
  if (!consecutiveMotion(previous, current)) return;
  const events = recentPublicEvents(previous, current);
  const resolution = events.find(e => e.c === "stack.resolve" && typeof e.s === "string"
    && e.s.includes("Grenzo, Dungeon Warden") && e.s.includes("bottom card"));
  if (!resolution || typeof resolution.a !== "string") return;
  const seat = resolution.a;
  const old = record(record(previous.view.state.players)[seat]);
  const player = record(record(current.view.state.players)[seat]);
  if (typeof old.lib_n !== "number" || player.lib_n !== old.lib_n - 1) return;
  const receipts = events.filter(e => e.c === "zone.move" && record(e.motion).kind === "library_graveyard"
    && Number(e.id) < Number(resolution.id));
  if (receipts.length) {
    const { v, ref, seat: owner, to } = record(receipts[0].motion);
    if (receipts.length !== 1 || v !== 1 || typeof ref !== "string" || seat !== owner || (to !== "bf" && to !== "gy")
      || list(old.gy).concat(list(old.bf)).some(c => record(c).id === ref)
      || !zoneShowsTransferCard(current.view.state.players, {seat, zone: to}, ref)) return;
    return { kind: "bottom", seat, ref, destination: to };
  }
  // Compatibility for earlier sessions that used raw public movement lines.
  const moves = events.filter(e => e.c === "zone.move" && typeof e.s === "string"
    && e.s.endsWith("library → graveyard.") && Number(e.id) < Number(resolution.id));
  if (moves.length !== 1) return;
  const ref = String(moves[0].s).split(" ")[0];
  const landed = events.some(e => e.c === "zone.move" && typeof e.s === "string" && e.s.startsWith(ref + " ")
    && e.s.endsWith("graveyard → battlefield.") && Number(e.id) > Number(moves[0].id) && Number(e.id) < Number(resolution.id));
  const destination = landed ? "bf" : "gy";
  if (list(old.gy).concat(list(old.bf)).some(c => record(c).id === ref)
      || !zoneShowsTransferCard(current.view.state.players, {seat, zone: destination}, ref)) return;
  return { kind: "bottom", seat, ref, destination };
}

export type OutcomeCue =
  | PileFlight
  | Tuck
  | BottomMove
  | { kind: "return"; ref: string; seat: string; known: boolean; from?: Pile }
  | { kind: "values"; seat: string; ref?: string; commander?: string; damage?: number; changes: Change[] }
  | { kind: "leave" | "destroy"; ref: string; seat?: string; pile?: Pile; stateDeath?: boolean; sacrifice?: boolean }
  | { kind: "mill"; seat: string }
  | TransferCue;

// Count confirmed public departures before sampling visible geometry.
// Do not name the cause of a state-based death or infer a hidden card.
export function departureNotice(cues: readonly OutcomeCue[]): string {
  const counts = { destroyed:0, exiled:0, died:0 };
  for (const cue of cues) {
    if (cue.kind !== "destroy" && cue.kind !== "leave") continue;
    if (cue.pile === "ex") counts.exiled++;
    else if (cue.kind === "destroy") counts.destroyed++;
    else if (cue.stateDeath) counts.died++;
  }
  if (counts.destroyed + counts.exiled + counts.died < 2) return "";
  return Object.entries(counts).filter(([, total]) => total > 0).map(([verb,total]) => {
    const noun = verb === "died" ? "creature" : "permanent";
    return total + " " + noun + (total === 1 ? "" : "s") + " " + verb + ".";
  }).join(" ");
}

function numberOf(value: JsonValue | undefined) {
  return typeof value === "number" && Number.isSafeInteger(value) ? value : undefined;
}

function stat(value: JsonValue | undefined) {
  return numberOf(value) ?? (typeof value === "string" && /^-?[0-9]{1,9}$/.test(value) ? Number(value) : undefined);
}

function change(name: string, prior: JsonValue | undefined, after: JsonValue | undefined, defaultsToZero = false): Change[] {
  const from = stat(prior) ?? (defaultsToZero && prior === undefined ? 0 : undefined);
  const to = stat(after) ?? (defaultsToZero && after === undefined ? 0 : undefined);
  return from !== undefined && to !== undefined && from !== to ? [{ name, delta: to - from }] : [];
}

function counters(prior: JsonValue | undefined, after: JsonValue | undefined) {
  const old = record(prior), next = record(after);
  return [...new Set([...Object.keys(old), ...Object.keys(next)])].flatMap(key =>
    key.length <= 28 ? change(key.replaceAll("_", " "), old[key], next[key], true) : []);
}

function permanentRows(players: Record<string, JsonValue>) {
  const rows = new Map<string, { seat: string; card: Record<string, JsonValue> }>();
  for (const [seat, player] of Object.entries(players)) {
    const state = record(player);
    if (state.in === 0 || state.in === false) continue;
    for (const item of list(state.bf)) {
      const card = record(item);
      if (typeof card.id === "string" && !card.fd && card.n !== "?" && !card.phased_out) rows.set(card.id, { seat, card });
    }
  }
  return rows;
}

function commanders(value: JsonValue | undefined) {
  return new Map(list(value).flatMap(entry => {
    const row = record(entry);
    return typeof row.cid === "string" && typeof row.amount === "number" ? [[row.cid, row.amount]] as const : [];
  }));
}

function effectDamage(events: ReadonlyArray<Record<string, JsonValue>>) {
  const totals = new Map<string, number>();
  for (const event of events) {
    const motion = record(event.motion);
    const hits = list(motion.hits);
    if ((event.c !== "effect.damage" && event.c !== "effect.damage.fixed_set") || motion.v !== 1 || motion.kind !== "effect_damage" || hits.length > 32) continue;
    for (const entry of hits) {
      const hit = record(entry), recipient = record(hit.recipient);
      const amount = numberOf(hit.amount);
      if (!amount || amount < 0 || typeof recipient.ref !== "string"
        || (recipient.kind !== "seat" && recipient.kind !== "card")) continue;
      const key = recipient.kind + ":" + recipient.ref;
      totals.set(key, (totals.get(key) ?? 0) + amount);
    }
  }
  return (kind: "seat" | "card", ref: string) => numberOf(totals.get(kind + ":" + ref));
}

export function transferEndpoint(value: JsonValue | undefined): TransferEndpoint | undefined {
  const row = record(value);
  if (typeof row.seat === "string" && (row.zone === "bf" || row.zone === "gy" || row.zone === "ex" || row.zone === "cmd")) {
    return { seat: row.seat, zone: row.zone };
  }
}

export function zoneShowsTransferCard(players: JsonValue | undefined, endpoint: TransferEndpoint, ref: string) {
  const player = record(record(players)[endpoint.seat]);
  return player.in !== 0 && player.in !== false && list(player[endpoint.zone]).some(value => {
    const card = record(value);
    return card.id === ref && typeof card.n === "string" && card.n !== "?" && !card.fd && !card.phased_out;
  });
}

// Older replay packets can carry a public journal card without a transfer
// hint. Require a single visible location at both ends and the exact same
// printed identity. Never use prose, zone counts or a private hand.
function journalTransfer(event: Record<string, JsonValue>, before: Record<string, JsonValue>,
  after: Record<string, JsonValue>): TransferCue | undefined {
  if (event.c !== "zone.move" || event.motion !== undefined || list(event.cards).length !== 1) return;
  const { id, cid, n } = record(list(event.cards)[0]);
  if (typeof id !== "string" || !id || typeof cid !== "string" || !cid || typeof n !== "string" || !n || n === "?") return;
  function locate(players: Record<string, JsonValue>): TransferEndpoint | undefined {
    let found: TransferEndpoint | undefined;
    for (const [seat, player] of Object.entries(players)) {
      for (const zone of ["bf", "gy", "ex", "cmd"] as const) {
        for (const value of list(record(player)[zone])) {
          const card = record(value);
          if (card.id !== id) continue;
          if (found || card.n !== n || card.cid !== cid || card.fd || card.phased_out || card.tok
            || record(player).in === 0 || record(player).in === false) return;
          found = { seat, zone };
        }
      }
    }
    return found;
  }
  const from = locate(before), to = locate(after);
  if (from && to && from.zone !== "bf" && from.zone !== to.zone) return { kind: "transfer", ref: id, from, to };
}

function planPublicTransfers(events: ReadonlyArray<Record<string, JsonValue>>,
  before: Record<string, JsonValue>, after: Record<string, JsonValue>): TransferCue[] {
  const candidates = new Map<string, TransferCue | null>();
  for (const event of events) {
    const motion = record(event.motion);
    const legacy = journalTransfer(event, before, after);
    if (legacy) {
      candidates.set(legacy.ref, candidates.has(legacy.ref) ? null : legacy);
      continue;
    }
    if (event.c === "effect.public_zone_move_set" && motion.v === 1 && motion.kind === "transfer_set"
        && motion.from === "gy" && motion.to === "ex") {
      const cards = list(motion.cards);
      if (cards.length > 128) continue;
      for (const { ref, seat } of cards.map(record)) {
        if (typeof ref !== "string" || typeof seat !== "string") continue;
        const from = { seat, zone: "gy" } as const, to = { seat, zone: "ex" } as const;
        if (!zoneShowsTransferCard(before, from, ref) || !zoneShowsTransferCard(after, to, ref)
            || zoneShowsTransferCard(before, to, ref) || zoneShowsTransferCard(after, from, ref)) continue;
        candidates.set(ref, candidates.has(ref) ? null : { kind: "transfer", ref, from, to });
      }
      continue;
    }
    if (motion.v !== 1 || motion.kind !== "transfer" || typeof motion.ref !== "string"
      || (event.c !== "zone.move" && event.c !== "state.commander_zone" && event.c !== "control.change")) continue;
    const { ref } = motion;
    if (candidates.has(ref)) {
      candidates.set(ref, null);
      continue;
    }
    const from = transferEndpoint(motion.from), to = transferEndpoint(motion.to);
    const commanderMove = event.c === "state.commander_zone";
    if (!from || !to || (event.c === "control.change"
      ? from.zone !== "bf" || to.zone !== "bf" || from.seat === to.seat
      : from.zone === "bf" || from.zone === to.zone)
      || (commanderMove && (from.zone === "cmd" || to.zone !== "cmd" || from.seat !== to.seat || event.a !== to.seat))
      || !zoneShowsTransferCard(before, from, ref) || !zoneShowsTransferCard(after, to, ref)
      || zoneShowsTransferCard(before, to, ref) || zoneShowsTransferCard(after, from, ref)) continue;
    candidates.set(ref, { kind: "transfer", ref, from, to });
  }
  return [...candidates.values()].filter((cue): cue is TransferCue => cue !== null);
}

// A sleeve has no identity, even for the pilot. Counts corroborate public
// receipts, never infer a path (or a hidden deck order) from deltas alone.
function pileFlights(events: BoardMotion["view"]["events"], before: Record<string, JsonValue>,
  after: Record<string, JsonValue>, bottom?: BottomMove): PileFlight[] {
  const moves = new Map<string, PileFlight>();
  const add = (seat: string, from: PileZone, to: PileZone, amount: number) => {
    const key = [seat, from, to].join(":");
    moves.set(key, { kind: "pile", seat, from, to, count: (moves.get(key)?.count ?? 0) + amount });
  };
  for (const event of events) {
    const m = record(event.motion);
    if (m.v === 1 && m.kind === "library_exile" && (event.c === "library.opponents_exile_top" || event.c === "library.search")) {
      for (const [seat, amount] of Object.entries(record(m.counts))) {
        if (typeof amount === "number" && Number.isSafeInteger(amount) && amount > 0 && amount <= 128) add(seat, "lib", "ex", amount);
      }
      continue;
    }
    if (m.v !== 1 || typeof m.seat !== "string") continue;
    const seat = m.seat;
    let pair: [PileZone, PileZone];
    let amount = 1;
    if (event.c === "library.search" && m.kind === "pile_move" && m.from === "lib" && m.to === "hand"
      && event.a === seat && typeof m.count === "number" && Number.isSafeInteger(m.count) && m.count > 0 && m.count <= 128) {
      pair = ["lib", "hand"];
      amount = m.count;
    } else if (event.c !== "zone.move" && event.c !== "card.discard") continue;
    else if (m.kind === "library_graveyard" && m.to === "gy" && typeof m.ref === "string" && m.ref !== bottom?.ref
      && zoneShowsTransferCard(after, { seat, zone: "gy" }, m.ref)
      && !zoneShowsTransferCard(before, { seat, zone: "gy" }, m.ref)
      && !events.some(e => e.c === "card.mill" && record(e.motion).seat === seat)) pair = ["lib", "gy"];
    else if (m.kind !== "pile_move") continue;
    else if (m.from === "hand" && m.to === "lib") pair = ["hand", "lib"];
    else if ((m.from === "lib" || m.from === "hand") && (m.to === "gy" || m.to === "ex")) pair = [m.from, m.to];
    else if ((m.from === "gy" || m.from === "ex" || m.from === "cmd") && (m.to === "hand" || m.to === "lib")) pair = [m.from, m.to];
    else continue;
    add(seat, ...pair, amount);
  }
  const size = (row: Record<string, JsonValue>, zone: PileZone) =>
    numberOf(row[zone + "_n"]) ?? (zone === "lib" || zone === "hand" ? NaN : list(row[zone]).length);
  return [...moves.values()].filter(({ seat, from, to, count }) => {
    const a = record(before[seat]), b = record(after[seat]);
    return before[seat] && after[seat] && a.in !== 0 && a.in !== false && b.in !== 0 && b.in !== false
      && size(a, from) - size(b, from) === count && size(b, to) - size(a, to) === count;
  });
}

// The pile receipt deliberately lacks a card id. Only animate the old
// public face when exactly one card left an otherwise unchanged pile.
// The recipient alone may match it to a fully projected hand.
function pileReturn(move: PileFlight, previous: BoardMotion, current: BoardMotion): OutcomeCue | undefined {
  const { seat, from } = move;
  if (move.to !== "hand" || move.count !== 1 || from === "hand" || from === "lib") return;
  const [card] = changedFaces(previous, current, seat, from, 1, false);
  if (!card || card.tok || (card.owner && card.owner !== seat)) return;
  const own = current.view.principal === "pilot:" + seat;
  if (own && changedFaces(previous, current, seat, "hand", 1, true)[0]?.id !== card.id) return;
  return { kind: "return", seat, from, ref: card.id, known: own };
}

function handShows(player: Record<string, JsonValue>, ref: string) {
  const cards = list(player.hand).map(record);
  return cards.length === player.hand_n && cards.every(c => c.id && !c.fd && c.n && c.n !== "?")
    && cards.some(c => c.id === ref);
}

export function planOutcomeCues(previous: BoardMotion, current: BoardMotion): OutcomeCue[] {
  if (!consecutiveMotion(previous, current)) return [];
  const before = record(previous.view.state.players), after = record(current.view.state.players);
  const oldBoard = permanentRows(before), newBoard = permanentRows(after);
  const stillOnBoard = new Set(Object.values(after).flatMap(player =>
    list(record(player).bf).flatMap(entry => {
      const id = record(entry).id;
      return typeof id === "string" ? [id] : [];
    })));
  const events = recentPublicEvents(previous, current);
  const brokenContinuity = new Set(events.map(departedRef));
  const damageFor = effectDamage(events);
  const cues: OutcomeCue[] = [];
  for (const [seat, player] of Object.entries(after)) {
    const old = record(before[seat]), live = record(player);
    if (!before[seat] || old.in === 0 || old.in === false || live.in === 0 || live.in === false) continue;
    const values = [
      ...change("life", old.life, live.life),
      ...change("poison", old.poison, live.poison, true),
      ...change("energy", old.energy, live.energy, true),
      ...counters(old.counters, live.counters),
    ];
    const damage = damageFor("seat", seat);
    if (values.length || damage) cues.push({ kind: "values", seat, changes: values, ...(damage ? { damage } : {}) });
    const oldDamage = commanders(old.cmd_dmg);
    const liveDamage = commanders(live.cmd_dmg);
    for (const commander of new Set([...oldDamage.keys(), ...liveDamage.keys()])) {
      const changes = change("commander damage", oldDamage.get(commander), liveDamage.get(commander), true);
      if (changes.length) cues.push({ kind: "values", seat, commander, changes });
    }
  }
  for (const [ref, { seat, card }] of newBoard) {
    const old = oldBoard.get(ref);
    if (!old || brokenContinuity.has(ref) || old.seat !== seat || old.card.cid !== card.cid || old.card.face !== card.face) continue;
    const values = [
      ...counters(old.card.ctr, card.ctr),
      ...change("power", old.card.p, card.p),
      ...change("toughness", old.card.q, card.q),
      ...change("marked damage", old.card.dmg, card.dmg, true),
    ];
    const damage = damageFor("card", ref);
    if (values.length || damage) cues.push({ kind: "values", seat, ref, changes: values, ...(damage ? { damage } : {}) });
  }

  const departures = new Map<string, OutcomeCue>();
  const reversed = new Set<string>();
  for (const event of events) {
    const returns = record(event.return_cues), cards = list(returns.cards);
    if (returns.v !== 1 || cards.length > 64) continue;
    for (const { ref, seat } of cards.map(record)) {
      if (typeof ref !== "string" || typeof seat !== "string" || !Object.hasOwn(after, seat) || stillOnBoard.has(ref)) continue;
      const player = record(after[seat]), old = oldBoard.get(ref)?.card;
      if (!old || old.tok || player.in === 0 || player.in === false || (old.owner && old.owner !== seat)) continue;
      const known = current.view.principal === "pilot:" + seat && handShows(player, ref);
      if (departures.has(ref)) reversed.add(ref);
      departures.set(ref, { kind: "return", ref, seat, known });
    }
  }
  const milled = new Map<string, number>();
  for (const event of events) {
    const facts = record(event.motion);
    if (facts.v !== 1) continue;
    if (facts.kind === "tuck" && event.c === "zone.move" && typeof facts.ref === "string" && typeof facts.seat === "string") {
      const { seat, ref } = facts;
      const old = oldBoard.get(ref)?.card, owner = record(after[seat]);
      if (!old || old.tok || (old.owner && old.owner !== seat) || stillOnBoard.has(ref)
        || !after[seat] || owner.in === 0 || owner.in === false) continue;
      if (departures.has(ref)) reversed.add(ref);
      departures.set(ref, { kind: "tuck", ref, seat, from: "bf", to: "lib", count: 1 });
      continue;
    }
    if (facts.kind === "mill" && event.c === "card.mill" && typeof facts.seat === "string"
      && typeof facts.count === "number" && Number.isSafeInteger(facts.count) && facts.count > 0) {
      const total = (milled.get(facts.seat) ?? 0) + facts.count;
      milled.set(facts.seat, Number.isSafeInteger(total) ? total : Infinity);
      continue;
    }
    const ref = departedRef(event);
    if (!ref || !oldBoard.has(ref) || stillOnBoard.has(ref)) continue;
    const priorSeat = oldBoard.get(ref)!.seat;
    if (record(after[priorSeat]).in === 0 || record(after[priorSeat]).in === false) continue;
    const kind = event.c === "permanent.destroyed" ? "destroy" : "leave";
    const pile = facts.to === "gy" || facts.to === "ex" || facts.to === "cmd" ? facts.to : undefined;
    const seat = typeof facts.seat === "string" ? facts.seat : undefined;
    const visibleDestination = pile && seat && list(record(after[seat])[pile]).some(value => {
      const row = record(value);
      return row.id === ref && !row.fd && row.n !== "?";
    });
    if (kind === "leave" && !visibleDestination) continue;
    if (departures.has(ref)) reversed.add(ref);
    departures.set(ref, { ref, kind, ...(visibleDestination ? { seat, pile } : {}) });
  }
  // A single public set may cover more departures than the live event
  // tail can hold. Merge it with the individually reported deaths.
  for (const event of events) {
    if (!event.departure_cues) continue;
    for (const {ref, seat, to, card} of departureSet(event, current.view.state.players)) {
      const prior = oldBoard.get(ref);
      if (!prior || prior.card.n !== card.n || prior.card.cid !== card.cid ||
          Number(prior.card.face ?? 0) !== Number(card.face ?? 0) ||
          zoneShowsTransferCard(before, {seat, zone:to}, ref)) continue;
      const observed = departures.get(ref);
      if (observed && (observed.kind === "destroy" || observed.kind === "leave")
          && (observed.pile !== to || observed.seat !== seat)) reversed.add(ref);
      if (!observed) departures.set(ref, {ref, seat, pile:to, kind:to === "gy" ? "destroy" : "leave"});
    }
  }
  // A sacrifice can appear alone or alongside a neutral departure.
  // Never assign it from a graveyard delta or a resolution label.
  for (const event of events) {
    if (event.c !== "cost.sacrifice" && event.c !== "choice.sacrifice") continue;
    for (const fact of list(event.cards).map(record)) {
      const ref = fact.id;
      if (typeof ref !== "string" || stillOnBoard.has(ref) || !fact.n || fact.n === "?" || fact.fd) continue;
      const prior = oldBoard.get(ref)?.card, observed = departures.get(ref);
      if (!prior || prior.n !== fact.n || (fact.cid && prior.cid !== fact.cid)
        || (observed && (observed.kind !== "leave" || observed.pile !== "gy"))) continue;
      const seats = Object.keys(after).filter(seat => zoneShowsTransferCard(after, { seat, zone: "gy" }, ref)
        && !zoneShowsTransferCard(before, { seat, zone: "gy" }, ref));
      if (seats.length === 1 && (!prior.owner || prior.owner === seats[0])) {
        departures.set(ref, { kind: "leave", ref, seat: seats[0], pile: "gy", sacrifice: true });
      }
    }
  }
  // State-based actions batch deaths. Match public receipts to visible
  // destinations, including borrowed creatures returning to their owners.
  for (const event of events) {
    if (event.c !== "state.creatures_died") continue;
    for (const fact of list(event.cards).map(record)) {
      const ref = fact.id;
      if (typeof ref !== "string" || stillOnBoard.has(ref) || departures.has(ref)) continue;
      const prior = oldBoard.get(ref);
      if (!prior || !prior.card.n || prior.card.n !== fact.n || prior.card.cid !== fact.cid) continue;
      const controller = record(after[prior.seat]);
      if (!after[prior.seat] || controller.in === 0 || controller.in === false) continue;
      const places = Object.keys(after).flatMap(seat => (["gy", "ex", "cmd"] as const).flatMap(pile => {
        const zone = {seat, zone:pile};
        if (!zoneShowsTransferCard(after,zone,ref) || zoneShowsTransferCard(before,zone,ref)) return [];
        const card = list(record(after[seat])[pile]).map(record).find(c => c.id === ref);
        return card && card.cid === fact.cid && card.n === fact.n ? [{seat,pile}] : [];
      }));
      if (places.length === 1) {
        departures.set(ref, { kind: "leave", ref, ...places[0], stateDeath: places[0].pile === "gy" });
      } else if (places.length === 0 && prior.card.tok) {
        departures.set(ref, {kind:"leave", ref, stateDeath:true});
      }
    }
  }
  for (const [ref, cue] of departures) if (!reversed.has(ref)) cues.push(cue);
  const bottom = publicBottomMove(previous, current);
  if (bottom) cues.push(bottom);
  for (const move of pileFlights(events, before, after, bottom)) {
    cues.push(pileReturn(move, previous, current) ?? move);
  }
  cues.push(...planPublicTransfers(events, before, after));
  for (const [seat, count] of milled) {
    const old = record(before[seat]), live = record(after[seat]);
    const oldLib = numberOf(old.lib_n), newLib = numberOf(live.lib_n);
    if (oldLib !== undefined && newLib !== undefined && oldLib - newLib === count
        && list(live.gy).length > list(old.gy).length) cues.push({ kind: "mill", seat });
  }
  return cues;
}
