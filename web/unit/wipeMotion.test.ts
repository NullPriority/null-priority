import assert from "node:assert/strict";
import test from "node:test";
import { Vector3 } from "three";
import type { ProjectedView } from "../src/protocol.ts";
import { cardMotionFrames } from "../src/tabletop/dev/cardMotionCases.ts";
import { carriesDeparture, resolutionPlan } from "../src/tabletop/motion/resolutionPlan.ts";
import { dissolveMs, energyPoint, pilePoint, wipeGroups } from "../src/tabletop/motion/wipePaths.ts";

const base: ProjectedView = {
  principal: "pilot:A", packetNumber: 1, viewRevision: 1, viewHash: "before",
  definitions: {}, decision: null, events: [],
  state: { players: Object.fromEntries([..."ABCD"].map(seat => [seat, {
    in: 1, gy: [], ex: [], bf: [{ id: seat + "1", owner: seat, n: "Unit", t: "Creature", cid: "unit" }],
  }])) },
};

test("field departures share one owner across singles, wipes and the defeated Siege", () => {
  for (const [id, count] of Object.entries({
    destroy: 1, exile: 1, "siege-exile": 1, sweep: 4, banish: 4, sacrifice: 0, death: 0,
  })) {
    const [before, after] = cardMotionFrames(id, base).map(view => ({ view, scope: "demo" }));
    const plans = resolutionPlan(before, after);
    const moved = plans.flatMap(plan => plan.targets.filter(target => carriesDeparture(plan, target)));
    assert.equal(moved.length, count, id);
    assert.equal(new Set(moved.map(card => card.ref)).size, count, id);
    const zone = id === "destroy" || id === "sweep" ? "gy" : "ex";
    assert.ok(moved.every(card => card.to?.zone === zone), id);
    after.view.fullSnapshot = true;
    assert.deepEqual(resolutionPlan(before, after), []);
  }
});

test("light forms at each old slot before travelling to the exact pile", () => {
  const position = new Vector3(4, 7, 5);
  const end = new Vector3(540, 2, 212);
  const point = new Vector3();
  const hit = 810;
  for (const zone of ["ex", "gy"]) {
    const [group] = wipeGroups([{ kind: "card", ref: "c", position, delay: 0, width: 80,
      picture: { to: { seat: "A", zone }, end } }], hit).groups;
    assert.equal(group.exile, zone === "ex");
    assert.equal(group.merge, hit + dissolveMs);
    assert.equal(pilePoint(point, group, hit + dissolveMs - 1), 0);
    assert.deepEqual(point, position);
    assert.equal(pilePoint(point, group, group.land), 1);
    assert.ok(point.distanceTo(end) < 1e-8);
  }
});

test("multiple cards dissolve locally before their energy converges at a common point", () => {
  const from = new Vector3(40, 5, 30);
  const point = new Vector3();
  const hit = 460;
  const [group] = wipeGroups([from, new Vector3(170, 5, 220)].map((position, i) => ({
    kind: "card", ref: String(i), position, delay: i * 120, width: 80,
    picture: { to: { seat: "A", zone: "ex" }, end: new Vector3(500, 5, 42) },
  })), hit).groups;
  assert.equal(energyPoint(point, from, group, hit, hit - 1), 0);
  assert.deepEqual(point, from);
  assert.ok(energyPoint(point, from, group, hit, hit + .8 * dissolveMs) > .7);
  assert.deepEqual(point, from);
  assert.equal(energyPoint(point, from, group, hit, group.merge), 0);
  assert.ok(point.distanceTo(group.center) < 1e-8);
});
