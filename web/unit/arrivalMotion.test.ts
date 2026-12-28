import { test } from "node:test";
import assert from "node:assert/strict";
import type { BoardMotion } from "../src/tabletop/motion/planCues.ts";
import { advanceArrival, arrivalContact, splashProgress, tokenContact, type ArrivalClock } from "../src/tabletop/motion/planPermanentArrivals.ts";
import { entryPose, tokenOrigins } from "../src/tabletop/motion/reflowStarts.ts";
import type { CardPlacement } from "../src/tabletop/scene/boardLayout.ts";

test("mana is visible at contact, expands continuously and keeps the full tail", () => {
  for (const lifetime of [1030, 1480, 1560]) {
    assert.ok(splashProgress(-1, lifetime) < 0);
    assert.ok(splashProgress(0, lifetime) > 0);
    assert.ok(splashProgress(110, lifetime) >= .11);
    for (let ms = 1; ms < lifetime - arrivalContact; ms++) {
      assert.ok(splashProgress(ms, lifetime) > splashProgress(ms - 1, lifetime));
    }
    assert.equal(splashProgress(lifetime - arrivalContact, lifetime), 1);
  }
});

test("a stalled upload cannot consume contact or the opening of the splash", () => {
  const timer: ArrivalClock = {};
  assert.equal(advanceArrival(timer, 3000, 100, true), -1);
  timer.hit = true;
  assert.equal(advanceArrival(timer, 3010, 100, true), arrivalContact);
  assert.equal(advanceArrival(timer, 4010, 3010, false), arrivalContact + 32);
  assert.equal(advanceArrival(timer, 4026, 3010, false), arrivalContact + 48);
  assert.equal(advanceArrival({}, 500, 100, false), arrivalContact);
});

const card = (id: string, x: number): CardPlacement => ({
  key: id, seat: "A", card: { id, name: id === "A1" ? "Elspeth Tirel" : "Soldier" }, x, y: 10, width: 60, height: 80,
});
const before = [card("A1", 10)], after = [card("T1", 210), card("T2", 300)];
const slots = new Set(["T1", "T2"]);
const frame = (index: number): BoardMotion => ({
  scope: "watch", view: { principal: "spectator", timeline: "1", viewRevision: index, packetNumber: index,
    viewHash: String(index), definitions: {}, decision: null, state: {
      players: { A: { bf: [{ id: "A1", n: "Elspeth Tirel" },
        ...(index === 1 ? [] : after.map(row => ({ id: row.key, n: "Soldier", tok: 1 }))) ] } },
      stack: index === 1 ? [{ id: "S4", ctl: "A", kind: "activated_ability", trace: { source: { ref: "A1" } } }] : [],
    }, events: index === 1 ? [] : [
      { id: 8, pub: true, c: "token.create", a: "A", source: { v: 1, kind: "ability", label: "Elspeth Tirel" } },
      { id: 9, pub: true, c: "stack.resolve", motion: { v: 1, kind: "stack", ref: "S4" } },
    ] },
});

test("tokens fan out from a traced ability with staggered contact", () => {
  const origins = tokenOrigins(frame(1), frame(2), before, after, slots, () => undefined);
  assert.deepEqual([...origins.values()], [{ x: 40, y: 50 }, { x: 40, y: 50 }]);
  const origin = origins.get("T1");
  assert.equal(entryPose(after[0], 0, 0, origin).rect.x, 40);
  const mid = entryPose(after[0], 220, 0, origin);
  assert.ok(mid.fan && mid.fan > .8);
  assert.ok(mid.lift > 0 && mid.rect.x > 40 && mid.rect.x < after[0].x);
  assert.deepEqual(entryPose(after[0], tokenContact, 0, origin).rect, after[0]);
  assert.equal(entryPose(after[1], tokenContact, 1, origin).landed, false);
});

test("a public spell uses only its measured departing print", () => {
  const prior = frame(1), live = frame(2);
  prior.view.state.stack = [{ id: "S4", kind: "spell", n: "Raise the Alarm", ctl: "A" }];
  live.view.events[0].source = { v: 1, kind: "spell", label: "Raise the Alarm" };
  const origins = tokenOrigins(prior, live, before, after, slots, ref => ref === "S4" ? { x: 170, y: 140 } : undefined);
  assert.deepEqual(origins.get("T1"), { x: 170, y: 140 });
  assert.equal(tokenOrigins(prior, live, before, after, slots, () => undefined).size, 0);
  live.view.fullSnapshot = true;
  assert.equal(tokenOrigins(prior, live, before, after, slots, () => ({ x: 1, y: 2 })).size, 0);
});

test("ambiguous, hidden and uncorroborated sources never direct a spawn", () => {
  const live = frame(2);
  const find = () => tokenOrigins(frame(1), live, before, after, slots, () => undefined);
  live.view.events.push({ ...live.view.events[0], id: 10 });
  assert.equal(find().size, 0);
  live.view.events.pop();
  live.view.events[0].pub = false;
  assert.equal(find().size, 0);
  live.view.events[0].pub = true;
  live.view.events[0].source = { v: 1, kind: "ability", label: "Other" };
  assert.equal(find().size, 0);
});
