import { list, record } from "../../choices.ts";
import type { JsonValue } from "../../generated/protocol.ts";
import type { BoardLayout, CardPlacement } from "../scene/boardLayout.ts";
import { consecutiveMotion, recentPublicEvents, type BoardMotion } from "./planCues.ts";
import { landingFor, type Landing } from "./landingWeight.ts";
import { bottomArrivalMs, publicBottomMove, publicTransferMs } from "./planOutcomeMotion.ts";
import { landContact, spellContact } from "./cardTravel.ts";

export const arrivalDuration = 420;
export const arrivalContact = 90;
export const tokenContact = 540;
export const arrivalLifetime=(cue:{landing?:Landing;still?:boolean})=>
  cue.still || !cue.landing || cue.landing.kind==="land" ? arrivalDuration :
  cue.landing.commander?1560:cue.landing.mana.includes("G")?1480:1030;

// The first contact frame must already have a narrow rim and the first
// particles. A longer green or commander tail should not slow the launch.
export function splashProgress(age: number, lifetime: number) {
  if (age < 0) return -1;
  const span = lifetime - arrivalContact;
  const t = Math.min(1, age / span);
  const burst = Math.max(0, 1 - age / 335);
  return Math.min(1, .028 + .972 * t + (.32 - .32 * 940 / span) * t * 3 * burst * burst);
}

export type PermanentArrival = Readonly<{
  key: string;
  ref: string;
  row: CardPlacement;
  count: number;
  token?: boolean;
  // Separate visible slabs in one lane share an announcement and sound.
  companions?: readonly PermanentArrival[];
  landing?: Landing;
  delay: number;
  seed: number;
}>;

export type ArrivalClock = { age?: number; last?: number; hit?: boolean };

// Drive the opening with painted frames. A stalled shader upload must not
// advance from the impact pose straight to fully extended streamers.
export function advanceArrival(clock: ArrivalClock, now: number, started: number, waiting: boolean) {
  if (waiting && !clock.hit) return -1;
  const elapsed = now - started;
  if (!clock.hit && elapsed < arrivalContact) return elapsed;
  const step = Math.max(0, now - (clock.last ?? now));
  clock.last = now;
  clock.age = (clock.age ?? arrivalContact) + Math.min(step, (clock.age ?? 0) < 360 ? 32 : 70);
  return clock.age;
}

function unit(value: number) { return Math.max(0, Math.min(1, value)); }

export function sampleArrivalPose(age: number) {
  const fall = 1 - unit(age / arrivalContact);
  const burst = unit((age - arrivalContact) / 90);
  const settle = unit((age - 180) / (arrivalDuration - 180));
  const glow = age < arrivalContact ? unit(age / arrivalContact) * .65 : 1 - settle;
  return {
    lift: .12 * fall * fall,
    reveal: .17 + .83 * burst,
    glow,
    spread: burst * .7 + settle * .3,
    arc: Math.sin(Math.PI * unit((age - arrivalContact) / 210)),
    fragments: age < arrivalContact ? 0 : (1 - settle) * Math.min(1, burst * 5),
  };
}

function battlefield(view: BoardMotion["view"]) {
  return new Map(Object.entries(record(view.state.players)).flatMap(([seat, value]) => {
    const player = record(value);
    if (player.in === false || player.in === 0) return [];
    return list(player.bf).flatMap(value => {
      const card = record(value);
      return typeof card.id === "string" ? [[card.id, { seat, card }]] as const : [];
    });
  }));
}

function markTransferDelay(motion: Record<string, JsonValue>, delays: Map<string, number>) {
  const landing = record(motion.arrival);
  if (motion.v !== 1 || typeof motion.ref !== "string") return;
  if (motion.kind === "land") delays.set(motion.ref, landContact - arrivalContact);
  if (motion.kind === "transfer" && record(motion.to).zone === "bf") delays.set(motion.ref, publicTransferMs - arrivalContact);
  if (motion.kind === "stack" && landing.zone === "bf" && typeof landing.ref === "string") delays.set(landing.ref, spellContact - arrivalContact);
}

// Search choices can resolve without a cast or a land-play event. Never
// infer library order from a count change, a preview or an empty stack.
export function libraryArrivals(previous: BoardMotion, current: BoardMotion) {
  const results = new Map<string, { ref: string; seat: string; land: boolean }>();
  if (!consecutiveMotion(previous, current)) return [];
  const before = battlefield(previous.view), after = battlefield(current.view);
  for (const event of recentPublicEvents(previous, current)) {
    const receipt = record(event.entry_cues), cards = list(receipt.cards);
    if (receipt.v !== 1 || cards.length > 64) continue;
    for (const item of cards.map(record)) {
      const { ref, seat } = item;
      if (item.from !== "lib" || typeof ref !== "string" || typeof seat !== "string" || before.has(ref)) continue;
      const entry = after.get(ref), card = entry?.card;
      if (!card || entry.seat !== seat || card.tok || card.fd || card.phased_out || !card.n || card.n === "?") continue;
      const def = typeof card.cid === "string" ? current.view.definitions?.[card.cid] : undefined;
      results.set(ref, { ref, seat, land: /\bLand\b/.test(String(card.t ?? def?.t ?? "")) });
    }
  }
  return [...results.values()].slice(0, 2);
}

// With no response window the cast and resolution can share one packet.
// A public entry receipt can still animate the actual slab. Never synthesize
// a spell, an action, or an opponent's hand position to fill the gap.
export function directPermanentDrops(previous: BoardMotion, current: BoardMotion) {
  if (!consecutiveMotion(previous, current)) return [];
  const events = recentPublicEvents(previous, current);
  if (!events.some(e => e.c === "stack.resolve")) return [];
  const bottom = publicBottomMove(previous, current);
  const transfers = new Set(events.flatMap(event => {
    const motion = record(event.motion);
    return event.c === "zone.move" && motion.v === 1 && motion.kind === "transfer" && record(motion.to).zone === "bf"
      ? [motion.ref] : [];
  }));
  const occupied = new Set([previous, current].flatMap(m => list(m.view.state.stack).map(s => record(s).id)));
  const before = battlefield(previous.view), after = battlefield(current.view);
  const drops: { ref: string; stack: string; seat: string; card: Record<string, JsonValue>; fromHand: boolean; fromCommand?: boolean }[] = [];
  const seen = new Set<string>();
  for (const event of events) {
    const facts = record(event.entry_cues), motion = record(event.motion);
    const cards = list(facts.cards);
    if (record(cards[0]).from === "lib" || event.c !== "stack.resolve" || facts.v !== 1 || cards.length !== 1
        || motion.v !== 1 || motion.kind !== "stack" || typeof motion.ref !== "string"
        || !/^S[0-9]{1,23}$/.test(motion.ref) || occupied.has(motion.ref)
        || motion.did_not_resolve || seen.has(motion.ref)) continue;
    const { ref, seat } = record(cards[0]);
    if (typeof ref !== "string" || typeof seat !== "string" || before.has(ref) || bottom?.ref === ref || transfers.has(ref)) continue;
    const arrived = after.get(ref), card = arrived?.card;
    if (!card || arrived?.seat !== seat || card.fd || card.phased_out || card.tok
        || typeof card.n !== "string" || card.n === "?" || !card.n) continue;
    const endpoint = record(motion.arrival);
    if (motion.arrival && (endpoint.seat !== seat || endpoint.ref !== ref || endpoint.zone !== "bf")) continue;
    const def = typeof card.cid === "string" ? current.view.definitions?.[card.cid] : undefined;
    if (/\bLand\b/.test(String(card.t ?? def?.t ?? ""))) continue;
    const departed = (zone: "hand" | "cmd") => {
      const rows = (m: BoardMotion) => list(record(record(m.view.state.players)[seat])[zone]).map(record);
      return typeof card.cid === "string" && rows(previous).some(row => row.id === ref && row.cid === card.cid
        && row.n === card.n && Number(row.face ?? 0) === Number(card.face ?? 0) && !row.fd && !row.phased_out)
        && !rows(current).some(row => row.id === ref);
    };
    const fromHand = current.view.principal === "pilot:" + seat && departed("hand");
    // A same-packet cast loses its stack row before projection and can lack
    // cast motion. Require the public cast and exact command-to-board identity.
    const fromCommand = !fromHand && event.a === seat && (card.cmd === true || card.cmd === 1)
      && departed("cmd") && events.some(e => {
        const cast = record(e.motion);
        return e.c === "stack.cast" && e.a === seat && Number(e.id) < Number(event.id)
          && (e.motion === undefined || cast.v === 1 && cast.kind === "stack" && cast.ref === motion.ref);
      });
    seen.add(motion.ref);
    drops.push({ ref, stack: motion.ref, seat, card, fromHand, ...(fromCommand ? { fromCommand } : {}) });
  }
  return drops.filter(d => drops.filter(other => other.ref === d.ref).length === 1).slice(0, 2);
}

export function placementContainsArrival(row: CardPlacement, ref: string) {
  return !row.zone && !row.relation && (row.card?.id === ref || Boolean(row.stack?.some(card => card.id === ref)));
}

// Only newly reported public permanents can materialise. A token joining
// an existing group must never hide the already visible stack beneath it.
export function newEntrySlots(previous: BoardMotion, current: BoardMotion, layout: BoardLayout) {
  const slots = new Set<string>();
  if (!consecutiveMotion(previous, current)) return slots;
  const events = recentPublicEvents(previous, current);
  if (!events.some(event => event.entry_cues)) return slots;
  const prior = battlefield(previous.view), live = battlefield(current.view);
  const entrants = new Set<string>();
  const traveling = new Set<string>();
  for (const event of events) {
    const motion = record(event.motion), endpoint = record(motion.arrival);
    if (motion.v === 1) {
      if (typeof endpoint.ref === "string") traveling.add(endpoint.ref);
      if (typeof motion.ref === "string" && ["land", "transfer", "library_graveyard"].includes(String(motion.kind))) {
        traveling.add(motion.ref);
      }
    }
    const receipt = record(event.entry_cues), cards = list(receipt.cards);
    if (receipt.v !== 1 || cards.length > 64) continue;
    for (const { ref, seat, from } of cards.map(record)) {
      if (typeof ref !== "string" || typeof seat !== "string" || prior.has(ref) || from === "lib") continue;
      const entry = live.get(ref);
      if (!entry || entry.seat !== seat || entry.card.fd || entry.card.phased_out || !entry.card.n || entry.card.n === "?") continue;
      if (entry.card.tok || cards.length > 1) entrants.add(ref);
    }
  }
  for (const row of layout.cards) {
    if (row.zone || row.relation || !row.card) continue;
    const members = row.stack ?? [row.card];
    if (members.length && members.every(card => entrants.has(card.id) && !traveling.has(card.id))) slots.add(row.key);
  }
  return slots;
}

export function planPermanentArrivals(previous: BoardMotion, current: BoardMotion, layout: BoardLayout): PermanentArrival[] {
  if (!consecutiveMotion(previous, current)) return [];
  const prior = battlefield(previous.view), live = battlefield(current.view);
  const placements = new Map<string, CardPlacement>();
  for (const row of layout.cards) if (!row.zone && !row.relation) {
    for (const card of row.stack ?? (row.card ? [row.card] : [])) {
      if (!card.faceDown) placements.set(card.id, row);
    }
  }
  const lanes = new Map<string, string>();
  for (const { seat } of layout.seats) for (const [lane, cards] of Object.entries(seat.lanes)) {
    for (const card of cards) lanes.set(card.id, seat.id + ":" + lane);
  }
  const delays = new Map<string, number>();
  const received = new Map<string, number>();
  for (const drop of directPermanentDrops(previous, current)) delays.set(drop.ref, spellContact - arrivalContact);
  for (const event of recentPublicEvents(previous, current)) {
    markTransferDelay(record(event.motion), delays);
    const facts = record(event.entry_cues), cards = list(facts.cards);
    if (facts.v !== 1 || cards.length > 64) continue;
    for (const value of cards) {
      const { ref, seat } = record(value);
      if (typeof ref !== "string" || typeof seat !== "string" || typeof event.id !== "number") continue;
      const old = prior.get(ref), entry = live.get(ref);
      if (!entry || entry.seat !== seat || entry.card.fd || entry.card.phased_out || typeof entry.card.n !== "string" || entry.card.n === "?"
        || (old && (old.seat !== seat || old.card.fd || old.card.phased_out))) continue;
      if (!received.has(ref)) received.set(ref, event.id);
    }
  }
  for (const { ref, land } of libraryArrivals(previous, current)) delays.set(ref, (land ? landContact : spellContact) - arrivalContact);
  const bottom = publicBottomMove(previous, current);
  if (bottom?.destination === "bf") delays.set(bottom.ref, bottomArrivalMs - arrivalContact);
  const groups = new Map<string, { count: number; visible: PermanentArrival[] }>();
  for (const [ref, id] of received) {
    const entry = live.get(ref)!;
    const lane = lanes.get(ref);
    const groupKey = entry.card.tok && lane ? lane : ref;
    const group = groups.get(groupKey) ?? { count: 0, visible: [] as PermanentArrival[] };
    group.count++;
    const row = placements.get(ref);
    if (row && group.visible.length < 6 && !group.visible.some(item => item.row.key === row.key)) {
      const seed = [...ref].reduce((value, char) => Math.imul(value, 31) + char.charCodeAt(0), id | 0) >>> 0;
      const definition=typeof entry.card.cid==="string"?current.view.definitions?.[entry.card.cid]:undefined;
      const land=/\bLand\b/.test(String(entry.card.t??definition?.t??""));
      const landing=landingFor(current.view,entry.card,land);
      group.visible.push({ ref, row, landing, key: id + ":" + ref, seed, delay: delays.get(ref) ?? 0, count: 1,
        ...(entry.card.tok ? { token: true } : {}) });
    }
    groups.set(groupKey, group);
  }
  return [...groups.values()].flatMap(({ count, visible: [first, ...companions] }) =>
    first ? [{ ...first, count, ...(companions.length ? { companions } : {}) }] : []).slice(0, 4);
}
