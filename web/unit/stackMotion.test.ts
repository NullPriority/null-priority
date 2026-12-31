import assert from "node:assert/strict";
import test from "node:test";
import { Vector3 } from "three";
import { activationPath, drawFizzle, fizzlePhase } from "../src/tabletop/motion/stackRelease.ts";
import type { ResolutionDrawer, ResolutionParts } from "../src/tabletop/scene/resolutionDraw.ts";

test("an activation follows a single tapered arc from the permanent to the stack thumbnail", () => {
  const from = { x: 240, y: 260 };
  assert.equal(activationPath(from, from), undefined);
  for (const to of [{ x: 1200, y: 85 }, { x: 800, y: 500 }, { x: 240, y: 35 }, { x: 50, y: 82 }]) {
    const arc = activationPath(from, to);
    assert.ok(arc);
    const { center, d, length, angle } = arc;
    assert.ok(Math.abs(from.x + length * Math.cos(angle) - to.x) < 1e-6);
    assert.ok(Math.abs(from.y + length * Math.sin(angle) - to.y) < 1e-6);
    assert.deepEqual(d.match(/[A-Z]/g), ["M", "Q", "Q", "Z"]);
    const numbers = d.split(/[ MQZ]+/).filter(Boolean).map(Number);
    assert.deepEqual(numbers.slice(0, 2), [0, center]);
    assert.deepEqual(numbers.slice(4, 6), [length, center]);
    assert.deepEqual(numbers.slice(-2), [0, center]);
    const thickness = (numbers[7] - numbers[3]) / 2;
    assert.ok(thickness > 0 && thickness <= 2.5);
  }
});

test("a lost-target spell dissolves once and stays dissolved through pile contact", () => {
  assert.deepEqual(fizzlePhase(-1), { erase: 0, travel: 0, glow: 0 });
  assert.ok(fizzlePhase(302).erase > .98);
  assert.equal(fizzlePhase(302).travel, 0);
  let last = fizzlePhase(0);
  for (let hit = 1; hit <= 900; hit++) {
    const live = fizzlePhase(hit);
    assert.ok(live.erase >= last.erase && live.travel >= last.travel);
    if (live.travel > .05 && live.travel < 1) assert.ok(live.erase > 1 && live.glow > 0);
    last = live;
  }
  assert.equal(last.travel, 1);
  assert.equal(last.glow, 0);
});

test("the violet beam touches the confirmed destination and leaves no residual drawing", () => {
  const start = new Vector3(100, 40, 50), end = new Vector3(-150, 2, -100);
  const parts = { a: new Vector3(), b: new Vector3() } as ResolutionParts;
  const samples: Vector3[] = [];
  const draw = {
    glow: (p: Vector3) => samples.push(p.clone()),
    beam: (p: Vector3) => samples.push(p.clone()),
  } as unknown as ResolutionDrawer;
  drawFizzle(703, start, end, 100, parts, draw);
  assert.ok(samples[0].distanceTo(end) < 1e-6);
  assert.ok(samples.some(p => p.distanceTo(end) > 1));
  samples.length = 0;
  drawFizzle(850, start, end, 100, parts, draw);
  assert.equal(samples.length, 0);
});
