import { list, record } from "../../choices.ts";
import { cardContactEdge, contactArrival, contactLength, contactPress, strikeTransform, type ContactPoint } from "./contactPose.ts";
import { combatCueEntities, consecutiveMotion, departedRef, planCombatCues, recentPublicEvents, type BoardMotion } from "./planCues.ts";
import { planOutcomeCues } from "./planOutcomeMotion.ts";
import { pitch, placementFace, rectCenter, screenToWorld, type BoardLayout, type Size } from "../scene/boardLayout.ts";

// Hold only the exact contribution of flights that actually launched.
// Unanimated damage is already reflected in the first painted subtotal.
export function combatReadouts(previous: BoardMotion, current: BoardMotion, launched: ReadonlySet<string>) {
  const result = new Map<string, Map<string, number>>();
  if (!launched.size || !consecutiveMotion(previous, current)) return result;
  const events = recentPublicEvents(previous, current);
  const { cues } = planCombatCues(0, { state: current.view.state, events }, combatCueEntities(current.view));
  const totals = new Map<string, number>();
  for (const { recipient, key, amount } of cues) {
    if (recipient.kind !== "seat") continue;
    const seat = recipient.ref;
    totals.set(seat, (totals.get(seat) ?? 0) + amount);
    if (!launched.has(key)) continue;
    const hits = result.get(seat) ?? new Map<string, number>();
    hits.set(key, amount);
    result.set(seat, hits);
  }
  for (const seat of result.keys()) {
    const was = record(record(previous.view.state.players)[seat]).life;
    const now = record(record(current.view.state.players)[seat]).life;
    if (typeof was !== "number" || typeof now !== "number" || was - now !== totals.get(seat)) result.delete(seat);
  }
  return result;
}

// Once a creature dies the rules projection deliberately drops its live
// endpoint. Only connect public combatants whose actual destruction receipt
// names the other combatant as a source of damage in this same transition.
export function publicClashes(previous: BoardMotion, current: BoardMotion) {
  if (!consecutiveMotion(previous, current)) return [];
  const rows = recentPublicEvents(previous, current);
  const combat = record(previous.view.state.combat);
  const attacks = record(combat.atk);
  // First strike and regular damage may arrive in the same delta. Match
  // the last corroborated exchange before the death.
  const damage = rows.filter(e => e.c === "combat.damage").sort((a, b) => Number(b.id) - Number(a.id));
  if (!damage.length) return [];
  const pairs = new Map<string, { attacker: string; blocker: string; event: number }>();
  for (const event of rows) {
    const dead = departedRef(event);
    if (!dead || event.c !== "permanent.destroyed" || record(event.motion).to !== "gy") continue;
    for (const participant of list(event.cards)) {
      const other = record(participant).id;
      if (typeof other !== "string" || other === dead) continue;
      const attacker = Object.hasOwn(attacks, dead) ? dead : other;
      const blocker = attacker === dead ? other : dead;
      if (!Object.hasOwn(attacks, attacker) || Object.hasOwn(attacks, blocker)) continue;
      const receipt = damage.find(e => {
        const refs = list(e.cards).map(card => record(card).id);
        return refs.includes(attacker) && refs.includes(blocker) && Number(e.id) < Number(event.id);
      });
      if (receipt && !pairs.has(attacker)) pairs.set(attacker, { attacker, blocker, event: Number(receipt.id) });
    }
  }
  // State-based batches do not name a source per casualty. In a single
  // public exchange the last blocker assignment and both public faces
  // identify the pair. Never pair by proximity, power or card order.
  const blocks = record(combat.blk);
  if (!Object.keys(blocks).length || !rows.some(e => e.c === "state.creatures_died")) return [...pairs.values()];
  const confirmed = new Set(planOutcomeCues(previous, current).flatMap(cue =>
    cue.kind === "leave" && cue.stateDeath && cue.pile === "gy" ? [cue.ref] : []));
  for (const event of rows) {
    if (event.c !== "state.creatures_died") continue;
    const dead = new Set(list(event.cards).map(card => record(card).id)
      .filter(id => typeof id === "string" && confirmed.has(id)));
    for (const receipt of damage) {
      if (Number(receipt.id) >= Number(event.id)) continue;
      const refs = new Set(list(receipt.cards).map(card => record(card).id));
      if (refs.size !== 2) continue;
      for (const attacker of Object.keys(attacks)) {
        const blockers = list(blocks[attacker]);
        const blocker = blockers[0];
        if (blockers.length !== 1 || typeof blocker !== "string" || pairs.has(attacker) ||
            !refs.has(attacker) || !refs.has(blocker) || (!dead.has(attacker) && !dead.has(blocker))) continue;
        pairs.set(attacker, { attacker, blocker, event: Number(receipt.id) });
      }
    }
  }
  return [...pairs.values()];
}

// Strike the blocker at contact. A lethal attacker must return to its
// own position before breaking. Hold neighbouring slots through both.
// Leave enough time after recoil to read the lethal stat before departure.
export const blockerBreak = contactArrival + contactPress + 166;
export const attackerBreak = contactLength + 18;
export const clashClearance = attackerBreak + 260;

export function clashKick(clash: Clash, force: number) {
  const x = clash.target[0] - clash.from[0], z = clash.target[2] - clash.from[2];
  const scale = force * Math.min(12, clash.width * .115) / (Math.hypot(x, z) || 1);
  return { x:x * scale, z:z * scale, roll:force * .055 * Math.sign(x) };
}

export type Clash = {
  attacker: string; blocker: string; event: number; from: ContactPoint; target: ContactPoint;
  width: number; length: number; tapped: boolean;
};

export function clashGeometry(pair: ReturnType<typeof publicClashes>[number], layout: BoardLayout, size: Size): Clash | undefined {
  const find = (id: string) => layout.cards.find(r => !r.zone && !r.relation && !r.card?.faceDown &&
    r.card?.id === id && (r.stack?.length ?? 1) === 1);
  const a = find(pair.attacker), b = find(pair.blocker);
  if (!a || !b || a.seat === b.seat) return;
  const from = screenToWorld(rectCenter(a), size, placementFace(a));
  const to = screenToWorld(rectCenter(b), size, placementFace(b));
  const target = cardContactEdge(from, to, b.width / 2, b.height / Math.cos(pitch) / 2);
  const tapped = !!a.card?.tapped;
  const width = (tapped ? a.height / Math.cos(pitch) : a.width) - 3;
  const length = (tapped ? a.width : a.height / Math.cos(pitch)) - 3;
  return { ...pair, from, target, width, length, tapped };
}

export function clashPose({ from, target, width, length, tapped }: Clash, age: number) {
  return strikeTransform(from, target, width, length, tapped, age);
}
