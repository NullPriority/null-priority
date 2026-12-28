import assert from "node:assert/strict";
import test from "node:test";
import { Vector3 } from "three";
import { gatherPoint, pilePoint, wipeGroups } from "../src/tabletop/motion/wipePaths.ts";
import { resolutionPlan } from "../src/tabletop/motion/resolutionPlan.ts";
import type { BoardMotion } from "../src/tabletop/motion/planCues.ts";

function departure(ref: string, seat: string, zone: string, x: number, delay: number) {
  return { ref, kind: "card", position: new Vector3(x, 3, 4), delay, width: 91,
    picture: { to: { seat, zone }, end: new Vector3(320, 5, 105) } };
}

test("a wipe gathers visible faces by their confirmed owner and pile, excluding survivors", () => {
  const a = departure("borrowed", "A", "gy", 4, 20);
  const b = departure("second", "A", "gy", 12, 160);
  const result = wipeGroups([a, b, departure("third", "A", "ex", 80, 120),
    departure("fourth", "B", "gy", 46, 10), departure("commander", "A", "cmd", 9, 8),
    { ...a, ref: "living", picture: undefined }, { ...b, ref: "player", kind: "seat" }], 460);
  assert.equal(result.groups.length, 3);
  assert.equal(result.byRef.size, 4);
  const first = result.byRef.get(a.ref)!;
  assert.equal(first.count, 2);
  assert.equal(first, result.byRef.get(b.ref));
  assert.notEqual(first, result.byRef.get("third"));
  assert.notEqual(first, result.byRef.get("fourth"));
  assert.equal(first.key, "A/gy");
});

test("each face waits for contact, joins the common light and lands exactly at its well", () => {
  const from = [departure("first", "D", "ex", 91, 22), departure("top", "D", "ex", 175, 517)];
  const [group] = wipeGroups(from, 460).groups;
  const point = new Vector3();
  for (const mark of from) {
    const hit = 460 + mark.delay;
    assert.equal(gatherPoint(point, mark.position, group, hit, hit - 1), 0);
    assert.deepEqual(point, mark.position);
    const progress = gatherPoint(point, mark.position, group, hit, (hit + group.merge) / 2);
    assert.equal(progress, .5);
    assert.ok(point.y > mark.position.y);
    assert.equal(gatherPoint(point, mark.position, group, hit, group.merge), 1);
    assert.ok(point.distanceTo(group.center) < 1e-8);
  }
  assert.equal(pilePoint(point, group, group.merge), 0);
  assert.ok(point.distanceTo(group.center) < 1e-8);
  assert.equal(pilePoint(point, group, group.land), 1);
  assert.ok(point.distanceTo(group.end) < 1e-8);
});

test("a confirmed lethal exchange travels intact without inventing a destruction wave", () => {
  const cards = ["A", "B"].map(seat => ({ id: seat + "1", cid: seat, n: "Creature " + seat }));
  function board(now: boolean, combat: boolean): BoardMotion {
    const n = now ? 2 : 1;
    const players = Object.fromEntries(cards.map(card => [card.cid, { in: 1, bf: now ? [] : [card], gy: now ? [card] : [] }]));
    const deaths = cards.map((card, i) => ({ id: 10 + i, c: "permanent.destroyed", pub: true, cards,
      motion: { v: 1, kind: "depart", ref: card.id, seat: card.cid, to: "gy" } }));
    return { scope: "combat", view: { principal: "pilot:A", packetNumber: n, viewRevision: n, viewHash: String(n),
      definitions: {}, decision: null, state: { players, stack: [] }, events: !now ? [] :
        [...(combat ? [{ id: 9, c: "combat.damage", pub: true, cards }] : []), ...deaths] } };
  }
  const initial = board(false, false);
  const [clash] = resolutionPlan(initial, board(true, true));
  assert.equal(clash.family, "leave");
  assert.equal(clash.combat, true);
  assert.equal(clash.targets.length, 2);
  assert.equal(resolutionPlan(initial, board(true, false))[0].family, "sweep");
  assert.deepEqual(resolutionPlan(initial, { ...board(true, true), scope: "other" }), []);
});
