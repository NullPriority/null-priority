import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import { nextResolutionFrame } from "../src/tabletop/motion/effectLibrary.ts";
import { cameraView, type Catalog } from "../src/userAdmin/animations/sceneCatalog.ts";
import { Vector3 } from "three";
import { list, record } from "../src/choices.ts";
import type { ProjectedView } from "../src/protocol.ts";
import { cardMotionFrames } from "../src/tabletop/dev/cardMotionCases.ts";
import { carriesDeparture, resolutionPlan } from "../src/tabletop/motion/resolutionPlan.ts";
import { damageHoldMs, dissolveMs, energyPoint, pilePoint, wipeGroups } from "../src/tabletop/motion/wipePaths.ts";

test("a stalled first paint cannot jump past contact or expire a spell during pickup", () => {
  for (const interval of [16, 43, 180, 570, 900]) {
    let time = 0;
    for (let wall = interval; wall <= 6000 && time < 810; wall += interval) {
      time = nextResolutionFrame(time, interval, 810, true);
    }
    assert.equal(time, 810, String(interval));
  }
  assert.equal(nextResolutionFrame(810, 0, 810, true), 810);
});

const receipts: Catalog = JSON.parse(readFileSync(new URL("../../server/animation_cases.json", import.meta.url), "utf8"));

test("physical spells and permanent abilities reach every public recipient on both sides of the table", () => {
  const expected: Record<string, [string, number]> = {
    "beast-within": ["destroy", 1], "end-the-festivities": ["blast", 5], "raid-bombardment": ["damage", 2],
    "prodigal-sorcerer": ["damage", 1], "blasphemous-act": ["blast", 2],
    "lightning-bolt": ["damage", 1], "swords-to-plowshares": ["exile", 1],
  };
  for (const id of Object.keys(expected)) assert.ok(receipts.cases.some(row => row.id === id), id);
  for (const {id, name, variants} of receipts.cases) {
    if (!expected[id]) continue;
    for (const [variant, pair] of Object.entries(variants)) for (const seat of ["", "A", "B"]) {
      const camera = cameraView(pair, seat);
      const [a, b] = [camera.before, camera.after].map(view => ({view, scope:"real"}));
      const context = [id,variant,seat].join("/");
      const plans = resolutionPlan(a, b);
      const plan = plans.find(x => x.family === expected[id][0]);
      assert.ok(plan, context);
      const hits = id === "raid-bombardment" && variant.startsWith("step") ? 1 : expected[id][1];
      assert.equal(plan.targets.length, hits, context);
      assert.equal(plan.total, hits, context);
      if (id === "raid-bombardment" || id === "prodigal-sorcerer") {
        assert.equal(plan.source, undefined);
        assert.equal(plan.emitter?.zone, "bf");
        assert.equal(plan.emitter?.ref, "A899");
        if (id === "raid-bombardment") assert.ok(plan.targets.every(t => t.ref === "B" && t.amount === 1));
      } else {
        assert.equal(plan.source?.n, name, context);
        assert.equal(plan.to?.zone, "gy");
      }
      if (id === "end-the-festivities") {
        assert.equal(plan.targets.filter(t => t.kind === "card").length, 2);
        assert.equal(plan.targets.filter(t => t.to?.zone === "gy").length, 1);
        assert.ok(plan.targets.every(t => t.amount === 1));
      }
      if (id === "beast-within") assert.equal(plan.targets[0].to?.zone, "gy");
      assert.deepEqual(resolutionPlan(a, { ...b, view:{...b.view, fullSnapshot:true} }), []);
      assert.deepEqual(resolutionPlan(a, { ...b, view:{...b.view, baseViewHash:"wrong"} }), []);
      assert.deepEqual(resolutionPlan(b,b), []);
    }
  }
});

test("the public camera cannot be applied to private frames or expose a face after revocation", () => {
  const pair = receipts.cases.find(c => c.id === "beast-within")!.variants.coalesced;
  const copy = structuredClone(pair);
  assert.throws(() => cameraView(copy, "Z"));
  assert.throws(() => cameraView(cameraView(copy, "A"), "B"));
  record(record(copy.before.state.players).B).hand = [];
  assert.throws(() => cameraView(copy, "A"));
  record(record(copy.after.state.players).A).gy = [];
  const [a,b] = [copy.before, copy.after].map(view => ({view,scope:"real"}));
  assert.ok(!resolutionPlan(a,b).some(p => p.source));
});

const base: ProjectedView = {
  principal: "pilot:A", packetNumber: 1, viewRevision: 1, viewHash: "before",
  definitions: {}, decision: null, events: [],
  state: { players: Object.fromEntries([..."ABCD"].map(seat => [seat, {
    in: 1, gy: [], ex: [], bf: [{ id: seat + "1", owner: seat, n: "Unit", t: "Creature", cid: "unit" }],
  }])) },
};

test("field departures share one owner across singles, wipes and the defeated Siege", () => {
  for (const [id, count] of Object.entries({
    destroy: 1, exile: 1, "siege-exile": 1, sweep: 4, banish: 4, sacrifice: 0, death: 1,
  })) {
    const [before, after] = cardMotionFrames(id, base).map(view => ({ view, scope: "demo" }));
    const plans = resolutionPlan(before, after);
    const moved = plans.flatMap(plan => plan.targets.filter(target => carriesDeparture(plan, target)));
    assert.equal(moved.length, count, id);
    assert.equal(new Set(moved.map(card => card.ref)).size, count, id);
    const zone = id === "banish" || id.includes("exile") ? "ex" : "gy";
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

test("a lethal public hit waits on the intact card and the 20/20 survivor has no death route", () => {
  const [old, live] = cardMotionFrames("blast", base).map(view => ({ view, scope: "demo" }));
  const [act] = resolutionPlan(old, live);
  assert.equal(act.family, "blast");
  assert.equal(act.source?.n, "Blasphemous Act");
  assert.equal(act.targets.length, 5);
  assert.ok(act.targets.every(t => t.amount === 13));
  const remaining = list(record(record(live.view.state.players).C).bf).map(record);
  const hydra = remaining.find(c => c.n === "Primordial Hydra")!;
  assert.deepEqual([hydra.p, hydra.q, hydra.dmg], [20, 20, 13]);
  assert.deepEqual(act.targets.filter(t => !carriesDeparture(act, t)).map(t => t.ref), [hydra.id]);
  const marks = act.targets.map(t => ({ ...t, position: new Vector3(), delay: 80, width: 80,
    picture: t.to && { to: t.to, end: new Vector3(300, 5, 50) } }));
  const { groups, byRef } = wipeGroups(marks, 460);
  assert.equal(byRef.has(String(hydra.id)), false);
  assert.equal(groups.length, 4);
  assert.ok(groups.every(group => group.damage && group.merge === 460 + 80 + damageHoldMs + dissolveMs));
  const victim = marks.find(m => m.to)!;
  const [direct] = wipeGroups([{ ...victim, amount: undefined }], 460).groups;
  assert.equal(direct.damage, false);
  assert.equal(byRef.get(victim.ref)!.land - direct.land, damageHoldMs);
});

test("a state death is combat only with a matching public combat receipt", () => {
  const [old, live] = cardMotionFrames("death", base).map(view => ({ view, scope: "demo" }));
  assert.equal(resolutionPlan(old, live)[0]?.combat, true);
  live.view.events = live.view.events.filter(row => row.c !== "permanent.destroyed");
  assert.equal(resolutionPlan(old, live)[0]?.combat, true);
  live.view.events = live.view.events.filter(row => row.c !== "combat.damage");
  assert.deepEqual(resolutionPlan(old, live), []);
});
