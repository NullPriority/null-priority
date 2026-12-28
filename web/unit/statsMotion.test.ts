import { strict as assert } from "node:assert";
import { test } from "node:test";
import { Group, Mesh, Vector3 } from "three";
import { placeSlabLabels, puckPose, statPose } from "../src/tabletop/scene/slabLabelPose.ts";

import { printedStats, statInk, statReadout } from "../src/tabletop/scene/statReadout.ts";

const turn = Math.PI / 2;
const close = (a: number, b: number) => assert.ok(Math.abs(a - b) < 1e-8, a + " vs " + b);

function world(width: number, depth: number, puck: boolean, yaw: number) {
  const slab = new Group(), face = new Group(), mesh = new Mesh();
  const pose = (w: number, d: number) => puck ? puckPose(w, d, 9, 6) : statPose(w, d, 3.2);
  mesh.userData.slabLabel = { rest: pose(width, depth), opposite: pose(depth, width), puck };
  if (!puck) mesh.rotation.x = -turn;
  slab.add(face);
  face.add(mesh);
  slab.rotation.y = yaw;
  placeSlabLabels(slab, yaw);
  slab.updateMatrixWorld();
  return {
    center: mesh.getWorldPosition(new Vector3()),
    right: new Vector3(1, 0, 0).transformDirection(mesh.matrixWorld),
    scale: mesh.scale,
  };
}

for (const puck of [false, true]) {
  test((puck ? "keyword puck" : "stat plate") + " slides and turns continuously on tap and reversal", () => {
    for (const [w, d] of [[40, 56], [98, 137]]) {
      const original = world(w, d, puck, 0);
      const dest = world(d, w, puck, 0);
      for (const t of [0, .07, .24, .5, .72, .91, 1]) {
        const forward = world(d, w, puck, (t - 1) * turn);
        const reverse = world(w, d, puck, t * turn);
        close(forward.center.distanceTo(reverse.center), 0);
        close(forward.right.distanceTo(reverse.right), 0);
        close(forward.scale.distanceTo(reverse.scale), 0);
        if (t === 0 || t === 1) {
          close(forward.center.distanceTo((t ? dest : original).center), 0);
          close(forward.right.x, 1);
        } else {
          assert.ok(forward.center.distanceTo(original.center) > 0);
          assert.ok(forward.center.distanceTo(dest.center) > 0);
          assert.ok(forward.right.x > .98);
        }
      }
    }
  });
}

test("projected base wins over front-face stats and private identity never provides a baseline", () => {
  const view = { definitions: { a: { p: "2", q: "3" } } };
  const front = { cid: "a", n: "Front" };
  const display_v1 = { stats: { base: [4, 5] } };
  assert.equal(printedStats(front, view), "2/3");
  assert.equal(printedStats({ ...front, face: 1, display_v1 }, view), "4/5");
  assert.equal(printedStats({ ...front, tok: true, display_v1 }, view), "4/5");
  assert.equal(printedStats({ ...front, face: 1 }, view), undefined);
  assert.equal(printedStats({ ...front, tok: true }, view), undefined);
  assert.equal(printedStats({ ...front, fd: true, display_v1 }, view), undefined);
  assert.equal(printedStats({ ...front, n: "?" }, view), undefined);
});

test("power and toughness take independent colors, including mixed and unchanged signs", () => {
  for (const [stats, p, t] of [
    ["2/3", "neutral", "neutral"], ["3/3", "up", "neutral"], ["-1/3", "down", "neutral"],
    ["2/4", "neutral", "up"], ["2/1", "neutral", "down"], ["4/1", "up", "down"],
    ["1/5", "down", "up"], ["4/5", "up", "up"], ["1/1", "down", "down"],
  ]) {
    const badge = statReadout(stats, "2/3");
    assert.deepEqual([badge.powerTone, badge.toughnessTone, badge.text], [p, t, stats]);
  }
  assert.equal(statReadout("4/3", "*/2").powerTone, "neutral");
  assert.equal(statReadout("4/3", "*/2").toughnessTone, "up");
  assert.equal(new Set(Object.values(statInk)).size, 4);
});

test("marked damage changes the readout, never the counters or actual toughness", () => {
  const survivor = Object.freeze({ stats: "20/20", baseStats: "20/20", damage: 13, counters: { charge: 3 } });
  const hit = statReadout(survivor.stats, survivor.baseStats, survivor.damage);
  assert.deepEqual([hit.text, hit.toughnessTone, hit.remaining], ["20/7", "down", 7]);
  assert.equal(survivor.stats, "20/20");
  assert.equal(survivor.counters.charge, 3);
  assert.equal(statReadout(survivor.stats, survivor.baseStats, 0).text, "20/20");
  assert.equal(statReadout("5/6", "3/4", 1).toughnessTone, "up");
  assert.equal(statReadout("5/6", "3/4", 2).toughnessTone, "neutral");
  assert.equal(statReadout("5/6", "3/4", 3).toughnessTone, "down");
});

test("lethal damage clamps remaining health and unknown lethal amounts never invent damage", () => {
  for (const damage of [6, 13]) {
    const hit = statReadout("5/6", "3/4", damage);
    assert.deepEqual([hit.text, hit.powerTone, hit.toughnessTone], ["5/0", "up", "lethal"]);
  }
  assert.equal(statReadout("5/6", "3/4", 0, true).right, "×");
  assert.equal(statReadout("-1/0", "3/4", 11).text, "-1/0");
});
