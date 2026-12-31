import { test } from "node:test";
import assert from "node:assert/strict";
import type { BoardMotion } from "../src/tabletop/motion/planCues.ts";
import { advanceArrival, arrivalContact, splashProgress, tokenContact, type ArrivalClock } from "../src/tabletop/motion/planPermanentArrivals.ts";
import { entryPose, tokenOrigins } from "../src/tabletop/motion/reflowStarts.ts";
import { layoutBoard, layoutPlayerBoard, type SceneSeat, type CardPlacement } from "../src/tabletop/scene/boardLayout.ts";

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

function tokenTable(count: number, width: number, selected?: string) {
  const soldiers = Array.from({ length: count }, (_, i) =>
    ({ id: "T" + i, name: "Soldier", token: true, stackKey: "soldier" }));
  const seat: SceneSeat = {
    id: "A", name: "Seat A", life: 40, accent: "#8ea", hand: 7,
    zones: { cmd: { count: 0 }, lib: { count: 70 }, gy: { count: 0 }, ex: { count: 0 } },
    lanes: { lands: [], creatures: [{ id: "other", name: "Scout" }, ...soldiers],
      support: [{ id: "relic", name: "Relic" }], planeswalkers: [{ id: "source", name: "Elspeth Tirel" }] },
  };
  if (width < 800) return layoutPlayerBoard({ width, height: 850 }, [seat], "A", { "A:creatures": 1 }, true, 64, false);
  return layoutBoard({ width, height: 850 }, [seat], "A", {}, true, width, 64, 0,
    selected ? { selected: new Set([selected]), eligible: new Set(), payment: false } : undefined);
}

test("roomy lanes share their spare width and expose each token without a vacant group slot", () => {
  const board = tokenTable(3, 1100);
  const creatures = board.cards.filter(row => row.lane === "creatures");
  assert.deepEqual(creatures.map(row => row.key), ["other", "T0", "T1", "T2"]);
  assert.ok(creatures.every(row => row.stack?.length === 1 && row.y === creatures[0].y));
  assert.ok(board.lanes.every(lane => lane.pages <= 1));
  for (const row of board.cards.filter(row => row.lane)) {
    const lane = board.lanes.find(lane => lane.key === row.laneKey)!;
    assert.ok(row.x >= lane.x && row.x + row.width <= lane.x + lane.width);
  }
  const widthOf = (key: string) => board.lanes.find(l => l.key === "A:" + key)!.width;
  assert.ok(widthOf("creatures") > widthOf("support"));
});

test("compact, crowded and selected token groups retain their single occupied stack", () => {
  for (const [board, count] of [[tokenTable(3, 390), 3], [tokenTable(36, 1100), 36],
    [tokenTable(3, 1100, "T1"), 3]] as const) {
    const soldiers = board.cards.filter(row => row.card?.token);
    assert.equal(soldiers.length, 1);
    assert.equal(soldiers[0].stack?.length, count);
  }
});

function returnTable(width: number, height: number, pages: Record<string, number> = {}, desktop = false) {
  const creatures = ["Aarakocra Sneak", "Underdark Explorer", "Grizzly Bears", "Zulaport Cutthroat",
    "Emmara, Soul of the Accord", "Azorius Guildmage"].map((name, i) => ({ id: i < 2 ? name : "A" + (979 + i), name }));
  const pilot: SceneSeat = {
    id: "A", name: "Seat A", life: 40, hand: 7, accent: "#82e5d0",
    zones: { cmd: { count: 1 }, lib: { count: 78 }, gy: { count: 1 }, ex: { count: 0 } },
    lanes: { creatures, support: [{ id: "signet", name: "Arcane Signet" }], planeswalkers: [],
      lands: Array.from({ length: 4 }, (_, i) => ({ id: "land" + i, name: "Land" })) },
  };
  const opponent = { ...pilot, id: "B", lanes: { ...pilot.lanes, creatures: creatures.slice(0,2) } };
  const pair = width > height;
  const clearance = pair ? Math.min(Math.max(50, height - 113), 110, Math.max(94, Math.round(height * .28))) : 112;
  return desktop ? layoutBoard({ width, height }, [pilot, opponent], "A", pages, true, width * .85, 0, 0, undefined, true)
    : layoutPlayerBoard({ width, height }, [pilot, opponent], "A", pages, true, clearance, pair);
}

test("four returning creatures share the first page with existing creatures and the Signet stays accessible", () => {
  const sizes = [[390,585],[620,360],[750,390],[840,430],[940,420],[1080,460],[864,410],[854,205],[1040,417],[960,317]];
  for (const [width,height] of [...sizes,[724,519],[1366,500]]) {
    const field = returnTable(width,height,{},width === 724 || width === 1366);
    const rows = field.cards.filter(row => row.seat === "A" && (row.lane === "creatures" || row.lane === "support"));
    const context = width + "x" + height;
    assert.equal(rows.length, 7, context);
    assert.equal(rows.filter(row => /^A98[1-4]$/.test(row.key)).length, 4, context);
    assert.ok(rows.some(row => row.key === "signet"), context);
    for (const row of rows) {
      const lane = field.lanes.find(lane => lane.key === row.laneKey)!;
      assert.equal(lane.pages, 1, context);
      assert.ok(row.width >= 28 && row.x >= lane.x && row.x + row.width <= lane.x + lane.width + 1e-6, context);
      assert.ok(row.y + row.height <= lane.y + lane.height, context);
      assert.ok(!rows.some(other => row !== other && row.x < other.x + other.width &&
        other.x < row.x + row.width && row.y < other.y + other.height && other.y < row.y + row.height), context);
    }
  }
});

test("one-line compact station keeps the returning batch together and both controls navigable", () => {
  for (const height of [180, 205, 217]) {
    const active = (pages = {}) => returnTable(667,height,pages).cards.filter(c => c.seat === "A" && c.lane !== "lands" && !c.zone);
    assert.deepEqual(active().map(c => c.key), ["A981","A982","A983","A984"]);
    assert.ok(active().every(c => c.width >= 30));
    assert.deepEqual(active({ "A:creatures": 1 }).map(c => c.key), ["Aarakocra Sneak","Underdark Explorer"]);
    assert.deepEqual(active({ "A:types": 1 }).map(c => c.key), ["signet"]);
  }
});
