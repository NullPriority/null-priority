import { Vector3 } from "three";

export const dissolveMs = 366;
// Lethal damage first lands on the intact body. Only the confirmed
// graveyard transfer waits for the damage readout.
export const damageHoldMs = 275;

export type WipeGroup = {
  key: string;
  exile: boolean;
  damage: boolean;
  center: Vector3;
  end: Vector3;
  merge: number;
  land: number;
  count: number;
  width: number;
};

type Departure = {
  kind: string;
  ref: string;
  position: Vector3;
  width: number;
  delay: number;
  amount?: number;
  picture?: { end: Vector3; to?: { seat: string; zone: string } };
};

// Group only confirmed, visible arrivals. A stolen creature returns to
// its owner's pile even when its old physical slot is on a different mat.
export function wipeGroups(marks: readonly Departure[], impact: number) {
  const groups = new Map<string, WipeGroup>();
  const byRef = new Map<string, WipeGroup>();
  for (const m of marks) {
    const to = m.picture?.to;
    if (m.kind !== "card" || !m.picture || !to || (to.zone !== "ex" && to.zone !== "gy")) continue;
    const damage = to.zone === "gy" && !!m.amount;
    const key = to.seat + "/" + to.zone;
    let group = groups.get(key);
    if (!group) {
      group = { key, damage, exile: to.zone === "ex", center: new Vector3(), end: m.picture.end.clone(), count: 0, width: 0, merge: 0, land: 0 };
      groups.set(key, group);
    }
    group.damage &&= damage;
    group.center.add(m.position);
    group.width += m.width;
    group.count++;
    group.merge = Math.max(group.merge, impact + m.delay + (damage ? damageHoldMs : 0) + dissolveMs);
    byRef.set(m.ref, group);
  }
  for (const group of groups.values()) {
    group.width /= group.count;
    group.center.multiplyScalar(1 / group.count);
    if (group.count > 1) {
      group.center.lerp(group.end, .13);
      group.center.y += group.width * .69;
      group.merge += 258;
    }
    group.land = group.merge + (group.count > 1 ? 388 : 478);
  }
  return { groups: [...groups.values()], byRef };
}

export function smoothUnit(t: number) {
  const x = Math.min(1, Math.max(0, t));
  return x * x * (3 - 2 * x);
}

// Each face starts at rest until the front contacts its original slot.
// All paths have zero velocity at the common merge and landing points.
export function gatherPoint(out: Vector3, from: Vector3, group: WipeGroup, hit: number, age: number) {
  const t = smoothUnit((age - hit) / (group.merge - hit));
  const arc = Math.sin(Math.PI * t);
  out.copy(from).lerp(group.center, t);
  out.x += (group.center.z - from.z) * arc * .23;
  out.z -= (group.center.x - from.x) * arc * .23;
  if (group.count > 1) out.y += group.width * .29 * arc;
  return t;
}

// The light ignites inside the closing rings or fragments, then lifts.
// Only energy follows this curve. No card geometry leaves the old pose.
export function energyPoint(out: Vector3, from: Vector3, group: WipeGroup, hit: number, age: number) {
  const start = hit + dissolveMs * .51;
  const lift = hit + dissolveMs * .88;
  const progress = gatherPoint(out, from, group, lift, age);
  return smoothUnit((age - start) / (lift - start)) * (1 - smoothUnit((progress - .69) / .31));
}

export function pilePoint(out: Vector3, group: WipeGroup, age: number) {
  const t = smoothUnit((age - group.merge) / (group.land - group.merge));
  const arc = Math.sin(Math.PI * t);
  out.copy(group.center).lerp(group.end, t);
  out.y += group.width * .61 * arc;
  out.x += group.width * .22 * arc;
  return t;
}
