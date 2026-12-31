import { list, record } from "../../choices.ts";
import type { JsonValue } from "../../generated/protocol";
import type { BoardLayout, Rect } from "../scene/boardLayout";
import { publicClashes } from "../motion/combatClash.ts";
import { contactArrival, strikeTiming } from "../motion/contactPose.ts";
import { defaultFigure, gestures, isFigure } from "../motion/figureCatalog.ts";
import type { SeatAvatarObservation } from "../motion/seatAvatarMotion";
import { contactSpacing, pacing, styleFor, type Family, type Loadout } from "../motion/effectLibrary.ts";
import { landContact } from "../motion/cardTravel.ts";
import { combatCueEntities, consecutiveMotion, planCombatCues, recentPublicEvents, type BoardMotion } from "../motion/planCues.ts";
import { planOutcomeCues } from "../motion/planOutcomeMotion.ts";
import { planPermanentArrivals, arrivalContact, tokenContact } from "../motion/planPermanentArrivals.ts";
import { planStackCues } from "../motion/planStackMotion.ts";
import { changedBattlefieldTaps } from "../motion/planTapMotion.ts";
import { resolutionPlan } from "../motion/resolutionPlan.ts";
import { libraryShuffles, riffleStart } from "../motion/libraryShuffle.ts";
import type { Cue } from "./effects";

export type Hearing = {
  board: BoardMotion;
  observation: SeatAvatarObservation;
  layout: BoardLayout;
  width: number;
  animated: boolean;
  motionEnabled?: boolean;
  contacts: boolean;
  effects?: Loadout;
};

function publicTargets(view: BoardMotion["view"]) {
  const refs = new Set<string>();
  const add = (value: JsonValue) => {
    const row = record(value);
    if (typeof row.id === "string" && typeof row.n === "string" && row.n && row.n !== "?" && !row.fd && !row.phased_out) {
      refs.add(row.id);
    }
  };
  for (const [seat, player] of Object.entries(record(view.state.players))) {
    if (record(player).in === 0 || record(player).in === false) continue;
    refs.add(seat);
    list(record(player).bf).forEach(add);
  }
  list(view.state.stack).forEach(add);
  return refs;
}

const isWave = (family: Family) => family === "blast" || family === "sweep" || family === "banish";

// The audio layer consumes the same public presentation evidence as the
// board. No action inspection, text matching, private hand or deck lookup.
export function planAudio(before: Hearing, next: Hearing, now: number): Cue[] {
  const previous = before.board, current = next.board;
  const { observation, layout, width, animated, contacts, effects } = next;
  const same = previous.scope === current.scope && previous.view === current.view;
  if (!same && !consecutiveMotion(previous, current)) return [];
  if (!before.observation.online || !observation.online || observation.scope !== before.observation.scope) return [];
  const out: Cue[] = [];
  const pan = (ref: string) => {
    const locate = (map: BoardLayout): Rect | undefined =>
      map.seats.find(s => s.seat.id === ref)?.avatar ??
      map.cards.find(c => !c.zone && (c.card?.id === ref || c.stack?.some(k => k.id === ref)));
    const point = locate(layout) ?? locate(before.layout);
    return point && width ? Math.max(-.78, Math.min(.78, ((point.x + point.width / 2) / width - .5) * 1.55)) : 0;
  };
  const figure = (seat: string) => {
    const model = observation.figures?.[seat];
    return isFigure(model) ? model : defaultFigure(seat);
  };
  const participants = record(current.view.state.players);
  for (const event of observation.emotes ?? []) {
    if (!event.preset || !Object.hasOwn(gestures, event.preset) || !Object.hasOwn(participants, event.seat)
      || (event.captionUntil ?? 0) <= now || before.observation.emotes?.some(e => e.id === event.id)) continue;
    out.push({ bus: "voices", word: event.preset, figure: figure(event.seat), pan: pan(event.seat), delay: 0 });
    break;
  }
  if (same || (current.view.receivedAt !== undefined && now - current.view.receivedAt > 400)) return out;
  const events = recentPublicEvents(previous, current);
  const react = (seat: string, amount: number, delay: number, contact?: string) => {
    if (out.some(c => c.bus === "voices")) return;
    out.push({ bus: "voices", word: amount >= 5 ? "heavy" : "hurt", figure: figure(seat), pan: pan(seat), delay: delay + 49, ...(contact ? { contact } : {}) });
  };
  const spell = (family: Family, delay: number, ref: string, weight = 1, target?: string, contact?: string) => {
    out.push({ bus: "spells", family, delay: animated ? delay : 0, skin: styleFor(family, effects), weight, pan: pan(ref),
      ...(contact ? { contact } : {}), ...(target ? { targetPan: pan(target) } : {}) });
  };
  if (events.some(e => e.c === "combat.damage")) {
    const clashes = animated && contacts ? publicClashes(previous, current) : [];
    const entities = combatCueEntities(current.view);
    const { cues } = planCombatCues(0, { ...current.view, events }, entities);
    const sources = new Set(cues.flatMap(c => c.source?.kind === "card" ? [c.source.ref] : []));
    const limit = sources.size === cues.length || cues.every(c => c.recipient.kind === "seat") ? 6 : 3;
    for (const [i, hit] of cues.slice(0, 3).entries()) {
      const timing = strikeTiming(i, Math.min(limit, sources.size));
      const travel = animated && contacts && hit.source?.kind === "card";
      const delay = travel ? timing.stagger + contactArrival / timing.speed : i * 47;
      const clash = !hit.source && clashes.find(c => c.event === hit.event &&
        (hit.recipient.ref === c.blocker || hit.recipient.ref === c.attacker));
      const contact = clash ? "effect:clash-" + clash.event : travel ? "strike:" + hit.key : undefined;
      out.push({ bus: "combat", contact, amount: hit.amount, firstStrike: hit.firstStrike, pan: pan(hit.recipient.ref),
        from: travel ? pan(hit.source!.ref) : undefined, delay: clash ? contactArrival : delay,
        ...(hit.recipient.kind === "card" ? { blocked: true } : {}) });
      if (hit.recipient.kind === "seat") react(hit.recipient.ref, hit.amount, delay, contact);
    }
  }

  if (events.length) {
    const sequences = resolutionPlan(previous, current);
    const outcomes = planOutcomeCues(previous, current);
    const stack = list(current.view.state.stack).map(record);
    const covered = new Set<string>();
    for (const s of sequences) {
      const target = s.targets.find(t => t.kind === "seat" && t.amount) ?? s.targets[0];
      const wide = isWave(s.family);
      const nominal = s.family === "pulse" ? pacing.pulse :
        s.family === "restore" || s.family === "drain" ? s.source ? pacing.impact : s.lifeSource ? pacing.drain : 142 :
        s.source || s.emitter ? (wide ? pacing.sweepStart : s.source ? pacing.impact : pacing.abilityImpact) : (wide ? 82 : 142);
      const delay = s.copy ? nominal / pacing.copySpeed : nominal;
      const contact = animated ? "effect:" + s.key : undefined;
      // A dead recipient is absent from motion.hits. Use the physical
      // departure sound at clash contact without inventing a damage value.
      if (s.combat && !out.some(cue => cue.bus === "combat")) {
        const pair = publicClashes(previous, current).find(p =>
          s.targets.some(t => t.ref === p.attacker || t.ref === p.blocker));
        if (pair) out.push({ bus: "cards", action: "leave", pan: pan(pair.blocker),
          delay: animated && contacts ? contactArrival : 0,
          ...(animated && contacts ? { contact: "effect:clash-" + pair.event } : {}) });
      }
      if (s.emitter && s.family === "damage" && s.targets.length > 1) {
        // Each independently resolved trigger has a physical contact, even
        // when several are delivered together. The mixer still limits voices.
        for (const [index, mark] of s.targets.entries()) {
          const at = delay + index * contactSpacing(s.targets.length);
          const landed = contact && index ? contact + "/" + index : contact;
          spell("damage", at, mark.ref, mark.amount, undefined, landed);
          if (mark.kind === "seat" && mark.amount) react(mark.seat, mark.amount, animated ? at : 0, landed);
          covered.add(mark.ref);
        }
        continue;
      }
      if (s.family === "drain") spell("drain", delay, target.ref, target.loss, s.seat, contact);
      else if (s.family === "pulse") spell("pulse", delay, s.seat, target.amount, target.ref, contact);
      else if (s.family !== "leave") spell(s.family, delay, target?.ref ?? s.seat, target?.amount ?? s.total, undefined, contact);
      const recovery = s.targets.find(t => t.gain);
      if (recovery && s.family !== "restore") spell("restore", delay, recovery.seat, recovery.gain, undefined, contact);
      for (const mark of s.targets) {
        covered.add(mark.ref);
        if (mark.kind === "seat" && mark.amount) react(mark.seat, mark.amount, animated ? delay : 0, contact);
      }
    }
    let targets: Set<string> | undefined;
    for (const item of planStackCues(previous, current)) {
      if (item.kind === "enter") {
        const card = stack.find(c => c.id === item.ref);
        if (!card || typeof card.ctl !== "string" || !Object.hasOwn(participants, card.ctl)) continue;
        const target = list(card.targets).find((ref): ref is string =>
          typeof ref === "string" && ref !== card.id && (targets ??= publicTargets(current.view)).has(ref));
        spell(card.kind === "spell" || card.kind === "spell_copy" ? "cast" : "ability", 0, card.ctl, 1, target);
      } else if (item.kind !== "resolve" && !covered.has(item.ref) && !sequences.some(s => s.sourceRef === item.ref)) {
        spell(item.kind === "counter" ? "counter" : "fizzle", 0, item.ref);
      }
    }
    let sacrifice: string | undefined;
    const arrivals = planPermanentArrivals(previous, current, layout);
    const damage: { ref: string; amount: number; seat: boolean }[] = [];
    const crushed: string[] = [], left: string[] = [];
    let exileCount = 0, exileOrigin = "";
    for (const item of outcomes) {
      if (item.kind === "values" && item.damage && !covered.has(item.ref ?? item.seat)) {
        damage.push({ ref: item.ref ?? item.seat, amount: item.damage, seat: !item.ref });
      } else if (item.kind === "destroy" && !covered.has(item.ref)) {
        crushed.push(item.ref);
      } else if (item.kind === "leave" && item.pile === "gy") {
        if (sequences.some(s => s.combat && s.targets.some(t => t.ref === item.ref))) continue;
        if (item.sacrifice) sacrifice ??= item.ref;
        left.push(item.ref);
      } else if (item.kind === "leave" && item.pile === "ex" && !covered.has(item.ref)) {
        exileOrigin ||= item.ref;
        exileCount++;
      } else if (item.kind === "pile" && item.to === "ex") {
        exileOrigin ||= item.seat;
        exileCount += item.count;
      } else if (item.kind === "bottom" || item.kind === "return" || item.kind === "pile" || item.kind === "tuck"
          || (item.kind === "leave" && (item.pile === "cmd" || item.stateDeath))) {
        out.push({ bus: "cards", action: "transfer", pan: pan(item.seat ?? ""), delay: 0 });
      } else if (item.kind === "transfer" && item.to.zone === "ex") {
        exileOrigin ||= item.ref;
        exileCount++;
      } else if (item.kind === "mill" || (item.kind === "transfer" && !arrivals.some(a => a.ref === item.ref))) {
        out.push({ bus: "cards", action: item.kind, pan: pan(item.kind === "mill" ? item.seat : item.to.seat), delay: 0 });
      }
    }
    if (sacrifice || left.length) out.push({ bus: "cards", action: sacrifice ? "sacrifice" : "leave", pan: pan(sacrifice ?? left[0]), delay: 0 });
    // Collapse unattributed contacts and any unsampled tail of a large
    // wave. Never infer a spell source from an adjacent event.
    const wide = sequences.some(s => isWave(s.family));
    if (!wide) {
      if (damage.length) {
        const hit = damage.find(h => h.seat) ?? damage[0];
        spell(damage.length > 1 ? "blast" : "damage", 74, hit.ref, hit.amount);
        if (hit.seat) react(hit.ref, hit.amount, animated ? 74 : 0);
      }
      if (crushed.length) spell(crushed.length > 1 ? "sweep" : "destroy", 142, crushed[0], crushed.length);
      if (exileCount) spell(exileCount > 1 ? "banish" : "exile", 142, exileOrigin, exileCount);
    }
    for (const item of arrivals) {
      out.push({ bus: "cards", action: item.landing?.kind === "land" ? "land" : "enter", pan: pan(item.ref),
        contact: animated ? "drop:" + item.ref : undefined,
        delay: animated ? (item.token ? tokenContact : item.delay + arrivalContact) : 0, weight: item.landing?.power,
        mana: item.landing?.mana[0], commander: item.landing?.commander });
    }
    for (const e of events) {
      const motion = record(e.motion);
      if (motion.v !== 1 || typeof e.a !== "string" || !Object.hasOwn(participants, e.a)) continue;
      if (e.c === "card.draw" && motion.kind === "draw" && typeof motion.count === "number"
        && Number.isSafeInteger(motion.count) && motion.count > 0 && motion.count <= 64) {
        out.push({ bus: "cards", action: "draw", pan: pan(e.a), delay: 0, weight: motion.count });
      }
      if (e.c === "land.play" && motion.kind === "land" && typeof motion.ref === "string"
        && !arrivals.some(a => a.ref === motion.ref)
        && layout.cards.some(c => c.seat === e.a && !c.zone && c.card?.id === motion.ref && !c.card.faceDown)) {
        out.push({ bus: "cards", action: "land", pan: pan(motion.ref),
          contact: animated ? "drop:" + motion.ref : undefined, delay: animated ? landContact : 0 });
      }
    }
    for (const { seat, delay } of libraryShuffles(previous, current, outcomes)) {
      out.push({ bus: "cards", action: "shuffle", pan: pan(seat), delay: (next.motionEnabled ?? animated) ? delay + riffleStart : 0 });
    }
  }
  if (!out.some(c => c.bus === "cards")) {
    const old = new Map(before.layout.cards.filter(c => c.card && !c.zone && !c.card.faceDown)
      .map(c => [c.card!.id, c.relation?.placement === "side" ? c.relation.host : undefined]));
    const moved = layout.cards.find(c => c.card && !c.zone && !c.card.faceDown && old.has(c.card.id) &&
      old.get(c.card.id) !== (c.relation?.placement === "side" ? c.relation.host : undefined));
    if (moved) out.push({ bus: "cards", action: "transfer", pan: pan(moved.seat), delay: 0 });
  }
  if (!out.some(c => c.bus === "cards")) {
    for (const [ref, tap] of changedBattlefieldTaps(previous, current)) {
      out.push({ bus: "cards", action: tap ? "tap" : "untap", pan: pan(ref), delay: 0 });
      break;
    }
  }
  // A generic resolution must not consume the spell budget ahead of
  // an actual outcome in the same packet. Keep one sound for a wipe.
  const wave = out.find(c => c.bus === "spells" && isWave(c.family));
  if (wave) return out.filter(c => c.bus !== "spells" || c === wave);
  if (out.some(c => (c.bus === "spells" && c.family !== "resolve") || (c.bus === "cards" && c.action === "sacrifice"))) {
    return out.filter(c => c.bus !== "spells" || c.family !== "resolve");
  }
  return out;
}

const spacing = { cards: 112, voices: 880, spells: 134, combat: 42 };
// Rate-limit on both the request and playback clocks. A wave of thirty hits
// can still read as a chord of three contacts, but never queue a long barrage.
export function budget() {
  const recent = new Map<Cue["bus"], number>();
  let tokens = 7, previous = 0;
  return (cues: Cue[], now: number) => {
    tokens = Math.min(7, tokens + Math.max(0, now - previous) / 108);
    previous = now;
    const selected: Cue[] = [];
    for (const cue of cues) {
      if (tokens < 1 || selected.length >= 5) break;
      const due = now + cue.delay;
      // Distinct strikes can overlap a spell tail. The shared event budget
      // still limits simultaneous contacts and a wipe has one wave cue.
      const gap = cue.bus === "spells" && cue.family === "damage" ? 32 : spacing[cue.bus];
      if ((recent.get(cue.bus) ?? -Infinity) + gap > due) continue;
      selected.push(cue);
      tokens--;
      recent.set(cue.bus, due);
    }
    return selected;
  };
}
