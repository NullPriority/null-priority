import test from "node:test";
import assert from "node:assert/strict";
import { Vector3 } from "three";
import { list, record } from "../src/choices.ts";
import type { ProjectedView } from "../src/protocol.ts";
import { cardMotionFrames } from "../src/tabletop/dev/cardMotionCases.ts";
import { resolutionPlan } from "../src/tabletop/motion/resolutionPlan.ts";
import { lifePoint } from "../src/tabletop/scene/lifeEffects.ts";

function pair(id: string) {
  const base: ProjectedView = {
    principal: "pilot:A", viewRevision: 1, viewHash: "v1", packetNumber: 1, definitions: {},
    decision: null, events: [], state: { players: Object.fromEntries([..."ABCD"].map(seat => [seat, {
      in: 1, life: 40, hand_n: 0, lib_n: 70, gy: [], ex: [], hand: [],
      bf: [{ id: seat + "2", n: "Grizzly Bears", t: "Creature", p: 2, q: 2, cid: "14c8f55d", owner: seat, ctl: seat }],
    }])) },
  };
  const [before, after] = cardMotionFrames(id, base);
  return [{ view: before, scope: "table" }, { view: after, scope: "table" }] as const;
}

test("gain and loss energy always travel outward from the card", () => {
  const source = new Vector3(14, 20, 30), end = new Vector3(302, 10, 90);
  const at = (q: number) => lifePoint(new Vector3(), source, end, q, 1, 45);
  assert.ok(at(0).distanceTo(source) < .001);
  assert.ok(at(1).distanceTo(end) < .001);
  for (let i = 0; i < 10; i++) assert.ok(at(i / 10).x < at((i + 1) / 10).x);
});

test("a single print resolves, heals and leaves once without a second pickup", () => {
  const plans = resolutionPlan(...pair("restore"));
  assert.equal(plans.length, 1);
  assert.deepEqual(plans[0].lifeSource, { kind: "spell", ref: "S970" });
  assert.equal(plans[0].family, "restore");
  assert.equal(plans[0].targets[0].gain, 3);
  assert.equal(plans[0].to?.zone, "gy");
});

test("exile and life gain share a single Swords to Plowshares resolution", () => {
  const [before, after] = pair("exile");
  const [act] = resolutionPlan(before, after);
  assert.equal(act.family, "exile");
  assert.deepEqual(act.lifeSource, { kind: "spell", ref: "S970" });
  assert.equal(act.targets.find(t => t.kind === "seat" && t.seat === "B")?.gain, 2);
});

test("a life trigger radiates from its public permanent, independently of targets", () => {
  const [drain] = resolutionPlan(...pair("drain"));
  assert.deepEqual(drain.lifeSource, { kind: "permanent", ref: "A986" });
  assert.deepEqual(drain.targets.map(t => [t.ref, t.loss ?? 0, t.gain ?? 0]), [
    ["B", 1, 0], ["C", 1, 0], ["D", 1, 0], ["A", 0, 1],
  ]);
  assert.ok(drain.targets.every(t => t.amount === undefined));
  assert.equal(resolutionPlan(...pair("life-permanent"))[0].lifeSource?.kind, "permanent");
  assert.equal(resolutionPlan(...pair("life-fallback"))[0].lifeSource, undefined);
});

test("lost, hidden and ambiguous sources never borrow an unrelated launch point", () => {
  for (const mode of ["hidden", "ambiguous", "recovery", "label"]) {
    const [before, after] = pair("life-permanent");
    const rows = list(before.view.state.stack);
    if (mode === "hidden") record(rows[0]).fd = 1;
    if (mode === "label") record(after.view.events[0].source).label = "Other";
    if (mode === "recovery") after.view.fullSnapshot = true;
    if (mode === "ambiguous") {
      rows.push({ ...record(rows[0]), id: "S975" });
      after.view.events.push({ id: 9, pub: true, c: "stack.resolve", a: "A", motion: { v: 1, kind: "stack", ref: "S975" } });
    }
    const plans = resolutionPlan(before, after);
    if (mode === "recovery") assert.equal(plans.length, 0);
    else assert.equal(plans[0]?.lifeSource, undefined, mode);
  }
});
