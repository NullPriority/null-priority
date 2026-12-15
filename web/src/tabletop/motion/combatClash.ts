import { list, record } from "../../choices.ts";
import { cardContactEdge, contactArrival, contactLength, contactPress, strikeTransform, type ContactPoint } from "./contactPose.ts";
import { consecutiveMotion, departedRef, recentPublicEvents, type BoardMotion } from "./planCues.ts";
import { pitch, placementFace, rectCenter, screenToWorld, type BoardLayout, type Size } from "../scene/boardLayout.ts";

// Once a creature dies the rules projection deliberately drops its live
// endpoint. Only connect public combatants whose actual destruction receipt
// names the other combatant as a source of damage in this same transition.
export function publicClashes(previous: BoardMotion, current: BoardMotion) {
  if (!consecutiveMotion(previous, current)) return [];
  const rows = recentPublicEvents(previous, current);
  const combat = record(previous.view.state.combat);
  const attacks = record(combat.atk);
  const damage = rows.filter(e => e.c === "combat.damage");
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
  return [...pairs.values()];
}

// Strike the blocker at contact. A lethal attacker must return to its
// own position before breaking. Hold neighbouring slots through both.
export const blockerBreak = contactArrival + contactPress + 18;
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
