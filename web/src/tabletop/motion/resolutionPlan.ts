import { list, record } from "../../choices.ts";
import type { JsonValue } from "../../generated/protocol.ts";
import { consecutiveMotion, departedRef, recentPublicEvents, type BoardMotion } from "./planCues.ts";
import { resolutionCredits } from "./resolutionCredits.ts";
import { planOutcomeCues, zoneShowsTransferCard, type TransferEndpoint } from "./planOutcomeMotion.ts";
import { departureSet } from "./publicDepartures.ts";
import { planStackCues } from "./planStackMotion.ts";
import { attachLife, lifeSequence, type LifeSource } from "./lifeMotion.ts";
import { type Family, pacing } from "./effectLibrary.ts";

export type PublicCard = Record<string, JsonValue>;
export type Destination = TransferEndpoint & { ref: string };
export type Target = {
  ref: string;
  seat: string;
  kind: "seat" | "card" | "stack";
  effect: Family;
  amount?: number;
  loss?: number;
  gain?: number;
  to?: Destination;
  card?: PublicCard;
};
export type Sequence = {
  combat?: boolean;
  lifeSource?: LifeSource;
  key: string;
  family: Family;
  seat: string;
  sourceRef: string;
  source?: PublicCard;
  emitter?: Destination;
  copy?: boolean;
  to?: Destination;
  targets: Target[];
  total: number;
};

// Keep scene and DOM ownership identical for solitary and grouped moves.
// An unqualified departure (including a sacrifice) stays with the outcome layer.
export function carriesDeparture(plan: Sequence, target: Target) {
  return target.kind === "card" && !!target.to && (plan.combat === true ||
    target.effect === "destroy" || target.effect === "exile" || !!target.amount);
}

export function faceIn(view: BoardMotion["view"], to: Destination) {
  if (!zoneShowsTransferCard(view.state.players, to, to.ref)) return;
  const player = record(record(view.state.players)[to.seat]);
  return record(list(player[to.zone]).find((item) => record(item).id === to.ref));
}

function visible(card: PublicCard) {
  return typeof card.id === "string" && !card.fd && !card.phased_out && typeof card.n === "string" && card.n !== "?";
}

function field(view: BoardMotion["view"]) {
  const rows = new Map<string, { card: PublicCard; seat: string }>();
  for (const [seat, player] of Object.entries(record(view.state.players))) {
    const state = record(player);
    if (state.in === 0 || state.in === false) continue;
    for (const value of list(state.bf)) {
      const card = record(value);
      if (visible(card)) rows.set(String(card.id), { card, seat });
    }
  }
  return rows;
}

function matches(a: PublicCard, b: PublicCard) {
  return a.n === b.n && (!(a.cid && b.cid) || a.cid === b.cid) && Number(a.face ?? 0) === Number(b.face ?? 0);
}

// Reserve a sample for each affected seat before spending the remaining
// visual budget. The announcement always retains the full confirmed count.
function sample(targets: Target[], slots?: ReadonlySet<string>) {
  const candidates = slots ? targets.filter(t => t.kind !== "card" || slots.has(t.ref)) : targets;
  if (candidates.length <= pacing.maxRows) return candidates;
  const ordered = new Map<string, Target[]>();
  for (const target of candidates) {
    const queue = ordered.get(target.seat) ?? [];
    queue.push(target);
    ordered.set(target.seat, queue);
  }
  const result: Target[] = [];
  const limit = Math.min(candidates.length, slots ? pacing.maxFaces : pacing.maxRows);
  for (let i = 0; result.length < limit; i++) {
    for (const queue of ordered.values()) if (queue[i]) result.push(queue[i]);
  }
  return result.slice(0, limit);
}

function familyOf(targets: Target[]): Family {
  if (!targets.length) return "resolve";
  if (targets.length > 1) {
    if (targets.every((row) => row.amount)) return "blast";
    if (targets.every((row) => row.effect === "destroy")) return "sweep";
    if (targets.every((row) => row.effect === "exile")) return "banish";
  }
  return targets[0].amount ? "damage" : targets[0].effect;
}

function publicDamage(event: PublicCard) {
  const motion = record(event.motion);
  if (
    (event.c !== "effect.damage" && event.c !== "effect.damage.fixed_set") ||
    motion.v !== 1 ||
    motion.kind !== "effect_damage"
  )
    return [];
  const hits = list(motion.hits);
  if (hits.length > 32) return [];
  return hits.flatMap((value) => {
    const hit = record(value),
      to = record(hit.recipient);
    return typeof hit.amount === "number" &&
      Number.isSafeInteger(hit.amount) &&
      hit.amount > 0 &&
      typeof to.ref === "string" &&
      (to.kind === "seat" || to.kind === "card")
      ? [{ ref: to.ref, kind: to.kind, amount: hit.amount }]
      : [];
  });
}

// A list of targeted hits can also cover every opponent. Only the public
// operation marker authorizes one simultaneous wave, even for a single seat.
function opponentEffect(row: PublicCard, players: PublicCard, revision: number): Sequence | undefined {
  const motion = record(row.motion);
  const seat = row.a;
  if (motion.v !== 1 || typeof seat !== "string" || !Object.hasOwn(players, seat)) return;
  const pulse = row.c === "effect.damage" && motion.kind === "effect_damage" && motion.each_opponent === true;
  const drain = row.c === "effect.life" && motion.kind === "opponent_loss";
  if (!pulse && !drain) return;
  const targets: Target[] = [];
  if (pulse) {
    for (const hit of publicDamage(row)) {
      if (hit.kind !== "seat") return;
      targets.push({ kind: "seat", ref: hit.ref, seat: hit.ref, effect: "damage", amount: hit.amount });
    }
    if (targets.length !== list(motion.hits).length) return;
  } else {
    for (const [ref, loss] of Object.entries(record(motion.losses))) {
      if (typeof loss !== "number" || !Number.isSafeInteger(loss) || loss <= 0) return;
      targets.push({ kind: "seat", ref, seat: ref, effect: "drain", loss });
    }
  }
  if (!targets.length || targets.length > 32 || new Set(targets.map(t => t.ref)).size !== targets.length ||
    targets.some(t => t.ref === seat || !Object.hasOwn(players, t.ref))) return;
  return { key: revision + "-opponents-" + row.id, family: pulse ? "pulse" : "drain", seat,
    sourceRef: "", targets, total: targets.length };
}

export function resolutionPlan(previous: BoardMotion, current: BoardMotion, slots?: ReadonlySet<string>): Sequence[] {
  if (!consecutiveMotion(previous, current)) return [];
  const publicRows = recentPublicEvents(previous, current);
  const participants = record(current.view.state.players);
  const result: Sequence[] = [];
  const credits = resolutionCredits(previous, current, publicRows);
  const grouped = new Set(credits.flatMap(group => group.damage));
  const ended = planStackCues(previous, current).filter((cue) => cue.kind !== "enter");
  const resolved = new Set(ended.filter(cue => cue.kind === "resolve").map(cue => cue.ref));
  const life: Sequence[] = [];
  const confirmed = new Set<string>();
  for (const row of publicRows) {
    const changed = lifeSequence(row, previous, current, resolved);
    if (changed) {
      life.push(changed);
      for (const t of changed.targets) confirmed.add(t.seat);
      continue;
    }
    if (grouped.has(row)) continue;
    const effect = opponentEffect(row, participants, current.view.viewRevision);
    if (effect) { result.push(effect); grouped.add(row); }
  }
  if (
    !result.length && !credits.length && !ended.length && !life.length &&
    !publicRows.some(e => record(e.motion).kind === "effect_damage") &&
    !(publicRows.some(e => e.c === "combat.damage") && publicRows.some(e => e.c === "state.creatures_died")) &&
    !publicRows.some((e) => e.departure_cues || record(e.motion).kind === "depart" || e.c === "life.gain" || e.c === "counter.add")
  )
    return [];
  const before = field(previous.view),
    after = field(current.view);
  const stack = list(previous.view.state.stack).map(record);
  const changes = planOutcomeCues(previous, current);
  const objects = new Map<string, Target>();
  for (const cue of changes) {
    if (cue.kind === "values" && !cue.damage && !cue.commander) {
      if (!cue.ref && !confirmed.has(cue.seat) && cue.changes.some((row) => row.name === "life" && row.delta > 0)) {
        objects.set(cue.seat, { ref: cue.seat, kind: "seat", seat: cue.seat, effect: "restore" });
      } else if (cue.ref && cue.changes.some((row) => row.delta > 0 && row.name !== "marked damage")) {
        const old = before.get(cue.ref),
          live = after.get(cue.ref);
        if (old && live && matches(old.card, live.card)) {
          objects.set(cue.ref, { ref: cue.ref, kind: "card", seat: cue.seat, effect: "enhance" });
        }
      }
    }
    if (cue.kind === "destroy" || cue.kind === "leave") {
      const old = before.get(cue.ref);
      if (!old) continue;
      const to = cue.pile && cue.seat ? { seat: cue.seat, zone: cue.pile, ref: cue.ref } : undefined;
      const card = to ? faceIn(current.view, to) : undefined;
      // A public departure can break continuity even if the card disappeared
      // completely. Never retain a departing image through a hidden move.
      if (!card || !matches(old.card, card)) continue;
      objects.set(cue.ref, {
        ref: cue.ref,
        seat: old.seat,
        kind: "card",
        to,
        card,
        effect: cue.pile === "ex" ? "exile" : cue.kind === "destroy" ? "destroy" : "leave",
      });
    }
  }
  const hits = publicRows.filter(row => !grouped.has(row)).flatMap((row) => publicDamage(row).map((hit) => ({ ...hit, source: record(row.source) })));
  for (const hit of hits) {
    const old = before.get(hit.ref),
      live = after.get(hit.ref);
    const departure = objects.get(hit.ref);
    if (hit.kind === "card" && (!old || (!departure && (!live || !matches(old.card, live.card))))) continue;
    if (hit.kind === "seat" && (!Object.hasOwn(participants, hit.ref) || (record(participants[hit.ref]).in === 0 && !publicRows.some(e=>e.c==="player.eliminated"&&e.a===hit.ref))))
      continue;
    const target: Target =
      departure && (departure.to || departure.amount)
        ? departure
        : {
            kind: hit.kind === "card" ? "card" : "seat",
            ref: hit.ref,
            seat: live?.seat ?? hit.ref,
            effect: "damage",
          };
    const sum = (target.amount ?? 0) + hit.amount;
    if (Number.isSafeInteger(sum)) objects.set(hit.ref, { ...target, amount: sum });
  }
  const spells = ended.flatMap((cue) => {
    const old = stack.find((s) => s.id === cue.ref);
    if (!old || !visible(old) || !cue.arrival || cue.arrival.zone === "bf" || old.kind !== "spell") return [];
    const card = faceIn(current.view, cue.arrival);
    if (!card || !matches(old, card)) return [];
    return [{ cue, old, card, to: cue.arrival }];
  });
  const used = new Set<string>(),
    consumed = new Set<string>();
  const key = (ref: string) => current.view.viewRevision + "-" + ref;
  // Spend a departure exactly once, even when several separate spells or
  // abilities contributed damage to it in the same delivered packet.
  const lastHit = new Map<string, PublicCard>();
  for (const group of credits) for (const event of group.damage)
    for (const hit of publicDamage(event)) lastHit.set(hit.ref, event);
  const creditedStacks = new Set<string>();
  const salvos = new Map<string, Sequence>();
  for (const group of credits) {
    const marks = new Map<string, Target>();
    for (const event of group.damage) for (const hit of publicDamage(event)) {
      const { ref } = hit;
      const moved = objects.get(ref);
      if (hit.kind === "card") {
        const start = before.get(ref), end = after.get(ref);
        if (!start || !(moved?.to || end && matches(start.card, end.card))) continue;
      } else if (!Object.hasOwn(participants, ref) ||
          (record(participants[ref]).in === 0 && !publicRows.some(e => e.c === "player.eliminated" && e.a === ref))) continue;
      const kill = moved?.to && lastHit.get(ref) === event ? moved : undefined;
      const amount = (marks.get(ref)?.amount ?? 0) + hit.amount;
      if (!Number.isSafeInteger(amount)) continue;
      marks.set(ref, kill ? { ...kill, amount } : {
        ref, kind: hit.kind === "seat" ? "seat" : "card", seat: before.get(ref)?.seat ?? ref, effect: "damage", amount,
      });
    }
    for (const row of group.departures) {
      const ids = row.departure_cues ? departureSet(row, current.view.state.players).map(move => move.ref)
        : [departedRef(row)];
      for (const ref of ids) {
        const target = ref ? objects.get(ref) : undefined;
        if (!target?.to || marks.has(target.ref) || used.has(target.ref)) continue;
        marks.set(target.ref, target);
      }
    }
    if (!marks.size) continue;
    for (const ref of marks.keys()) used.add(ref);
    creditedStacks.add(group.stack);
    const targets = [...marks.values()];
    const plan: Sequence = {
      key: key(group.stack), seat: group.seat, sourceRef: group.stack,
      ...(group.kind === "spell" ? { source: group.face, to: group.location }
        : { emitter: group.location }),
      family: familyOf(targets), total: targets.length, targets: sample(targets, slots),
    };
    // Repeated triggered hits need one contact each. They share one emitter
    // and one clock rather than competing for the three simultaneous slots.
    if (plan.emitter && plan.family === "damage" && targets.length === 1 && targets[0].kind === "seat") {
      const salvoKey = JSON.stringify([plan.seat, plan.emitter]);
      const salvo = salvos.get(salvoKey);
      if (salvo) {
        salvo.total++;
        if (salvo.targets.length < pacing.maxRows) salvo.targets.push(targets[0]);
        continue;
      }
      salvos.set(salvoKey, plan);
    }
    result.push(plan);
  }
  // The ordinary effect event carries no damage source. For copies, use
  // only the public event IDs joined by the projector to that exact row.
  for(const cue of ended){
    const old=stack.find(s=>s.id===cue.ref);
    if(cue.kind!=="resolve"||!old||old.kind!=="spell_copy"||!visible(old)||
       record(old.trace).copied!==true||typeof old.cid!=="string"||typeof old.ctl!=="string")continue;
    const releases=publicRows.filter(e=>e.c==="stack.resolve"&&e.a===old.ctl&&record(e.motion).ref===cue.ref);
    if(releases.length!==1)continue;
    const ids=list(record(releases[0].motion).damage_events);
    if(!ids.length||ids.length>32||new Set(ids).size!==ids.length)continue;
    const linked=publicRows.filter(e=>ids.includes(e.id)&&e.a===old.ctl);
    if(linked.length!==ids.length)continue;
    const hits=linked.flatMap(publicDamage);
    const marks:Target[]=[];
    for(const hit of hits){
      const target=objects.get(hit.ref);
      if(target&&target.kind===hit.kind&&target.amount===hit.amount&&!used.has(hit.ref)){
        marks.push(target);
        used.add(hit.ref);
      }
    }
    if(marks.length)result.push({key:key(cue.ref),family:familyOf(marks),sourceRef:cue.ref,source:old,
      seat:old.ctl,copy:true,targets:sample(marks, slots),total:marks.length});
  }
  for (const { old, card, to, cue } of spells.filter((row) => row.cue.kind === "resolve")) {
    if (creditedStacks.has(cue.ref)) continue;
    const refs = list(old.targets).filter((ref): ref is string => typeof ref === "string");
    const targets: Target[] = [];
    const counter = spells.find((other) => other.cue.kind === "counter" && refs.includes(other.cue.ref));
    if (counter) {
      consumed.add(counter.cue.ref);
      targets.push({
        kind: "stack",
        ref: counter.cue.ref,
        seat: String(counter.old.ctl),
        effect: "counter",
        to: counter.to,
        card: counter.card,
      });
    }
    // No guessing a source from the latest spell, a summary, or a target.
    // The projected event must credit this exact public spell unambiguously.
    if (stack.filter((row) => row.n === old.n).length === 1) {
      const credited = (s: PublicCard) => s.v === 1 && s.kind === "spell" && s.label === old.n;
      const batch = new Set(publicRows.flatMap(row => row.departure_cues && credited(record(row.source))
        ? departureSet(row, current.view.state.players).map(move => move.ref) : []));
      for (const target of objects.values()) {
        if (used.has(target.ref)) continue;
        const pertinent = hits.filter((hit) => hit.ref === target.ref && hit.kind === target.kind);
        const attributed = pertinent.length
          ? pertinent.every((row) => credited(row.source))
          : batch.has(target.ref) || publicRows.some(
              (row) =>
                record(row.motion).kind === "depart" &&
                record(row.motion).ref === target.ref &&
                credited(record(row.source)),
            );
        if (attributed) {
          targets.push(target);
          used.add(target.ref);
        }
      }
    }
    result.push({
      key: key(cue.ref),
      sourceRef: cue.ref,
      source: card,
      seat: String(old.ctl),
      to,
      family: familyOf(targets),
      total: targets.length,
      targets: sample(targets, slots),
    });
  }
  for (const { old, card, to, cue } of spells) {
    if (cue.kind === "resolve" || consumed.has(cue.ref)) continue;
    result.push({
      key: key(cue.ref),
      seat: String(old.ctl),
      sourceRef: cue.ref,
      source: card,
      to,
      targets: [],
      total: 1,
      family: cue.kind === "counter" ? "counter" : "fizzle",
    });
  }
  // Effects without an attributed source start at the affected objects only.
  // Never animate a card move as a kill solely because it went to a graveyard.
  const groups = new Map<Family, Target[]>();
  // Simultaneous lethal combat damage is still combat, not a destruction
  // spell. Only an actual public combat receipt can take this branch.
  const combatants = new Set(publicRows.filter(row => row.c === "combat.damage")
    .flatMap(row => list(row.cards).map(card => record(card).id)));
  const combat: Target[] = [];
  for (const t of objects.values()) {
    if (!used.has(t.ref) && t.to?.zone === "gy" && combatants.has(t.ref) &&
        (t.effect === "destroy" || (t.effect === "leave" && changes.some(cue =>
          cue.kind === "leave" && cue.ref === t.ref && cue.stateDeath)))) {
      combat.push(t);
      continue;
    }
    if (used.has(t.ref) || t.effect === "leave" || (!t.to && !t.amount && t.effect !== "restore" && t.effect !== "enhance"))
      continue;
    const group = groups.get(t.effect) ?? [];
    group.push(t);
    groups.set(t.effect, group);
  }
  if (combat.length) result.push({
    key: key("combat"), sourceRef: "", targets: sample(combat, slots), total: combat.length,
    seat: combat[0].seat, family: "leave", combat: true,
  });
  for (const [effect, targets] of groups) {
    result.push({
      key: key(effect),
      sourceRef: "",
      targets: sample(targets, slots),
      total: targets.length,
      seat: targets[0].seat,
      family: familyOf(targets),
    });
  }
  attachLife(result, life);
  return result.slice(0, 3);
}
