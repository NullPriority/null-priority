import assert from "node:assert/strict";
import test from "node:test";
import { pileLanding } from "../src/tabletop/motion/pileLanding.ts";

test("wipe targets and resolving spell hold each visible pile top through the slowest arrival", () => {
  for (const progress of [.1, .5, .94, 1, 1.5]) {
    const top = pileLanding(progress, true);
    assert.equal(top.alpha, 1);
    assert.ok(top.fracture < .58 && top.erase < .5);
  }
  assert.deepEqual(pileLanding(1, true), {alpha:1, fracture:0, erase:0, shrink:1});
  assert.ok(pileLanding(1, false).alpha < 1e-6);
});
