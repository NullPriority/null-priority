import { Vector3 } from "three";

export type WipeGroup = {
  key: string;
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
    const key = to.seat + "/" + to.zone;
    let group = groups.get(key);
    if (!group) {
      group = { key, center: new Vector3(), end: m.picture.end.clone(), count: 0, width: 0, merge: 0, land: 0 };
      groups.set(key, group);
    }
    group.center.add(m.position);
    group.width += m.width;
    group.count++;
    group.merge = Math.max(group.merge, impact + m.delay + 342);
    byRef.set(m.ref, group);
  }
  for (const group of groups.values()) {
    group.width /= group.count;
    group.center.multiplyScalar(1 / group.count).lerp(group.end, .13);
    group.center.y += group.width * .69;
    group.land = group.merge + 344;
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
  out.y += group.width * .29 * arc;
  return t;
}

export function pilePoint(out: Vector3, group: WipeGroup, age: number) {
  const t = smoothUnit((age - group.merge) / (group.land - group.merge));
  const arc = Math.sin(Math.PI * t);
  out.copy(group.center).lerp(group.end, t);
  out.y += group.width * .61 * arc;
  out.x += group.width * .22 * arc;
  return t;
}
