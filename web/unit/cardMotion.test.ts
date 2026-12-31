import assert from "node:assert/strict";
import test from "node:test";
import { list, record } from "../src/choices.ts";
import type { ProjectedView } from "../src/protocol.ts";
import { cardMotionCases, cardMotionFrames } from "../src/tabletop/dev/cardMotionCases.ts";
import { planAudio, type Hearing } from "../src/tabletop/audio/planAudio.ts";
import { planOutcomeCues } from "../src/tabletop/motion/planOutcomeMotion.ts";
import { planZoneCues } from "../src/tabletop/motion/planZoneMotion.ts";
import { planStackCues } from "../src/tabletop/motion/planStackMotion.ts";
import { directPermanentDrops, libraryArrivals, newEntrySlots, planPermanentArrivals, tokenContact } from "../src/tabletop/motion/planPermanentArrivals.ts";
import { entryPose, spaceDuration } from "../src/tabletop/motion/reflowStarts.ts";
import { resolutionPlan } from "../src/tabletop/motion/resolutionPlan.ts";
import { continuesCast, pileCastOrigin, tableauSpells } from "../src/tabletop/motion/cardTravel.ts";
import { flightFrames } from "../src/tabletop/motion/flightFrames.ts";

const scope = "motion";
const base: ProjectedView = {
  principal: "pilot:A", viewRevision: 1, viewHash: "before", packetNumber: 1, definitions: {}, decision: null, events: [],
  state: { players: Object.fromEntries([..."ABCD"].map(seat => [seat, {
    in: 1, life: 40, hand_n: 1, lib_n: 75, gy: [], ex: [],
    ...(seat === "A" ? { hand: [{ id: "A4", n: "Forest", t: "Basic Land", cid: "test" }] } : {}),
    bf: [{ id: seat + "1", owner: seat, n: "Unit", t: "Creature", cid: "unit" }],
  }])) },
};
function hearing(view: ProjectedView): Hearing {
  const cards = Object.entries(record(view.state.players)).flatMap(([seat, player]) => list(record(player).bf).map(record)
    .map(card => ({ card: { id: card.id }, seat, x: 1, y: 1, width: 70, height: 100,
      ...(card.at ? { relation: { placement: "side", host: card.at } } : {}) })));
  return { board: { view, scope }, width: 900, animated: true, contacts: true,
    observation: { scope, online: true, full: false, revision: view.viewRevision, turn: 1 },
    layout: { cards, lanes: [], guides: [], seats: [] } as unknown as Hearing["layout"] };
}

test("every card demonstration reaches the production sound planner and ignores recovery snapshots", () => {
  const original = structuredClone(base);
  assert.equal(new Set(cardMotionCases.map(row => row.id)).size, cardMotionCases.length);
  for (const { id } of cardMotionCases) {
    const [old, live] = cardMotionFrames(id, base).map(hearing);
    const sounds = planAudio(old, live, 150);
    assert.ok(sounds.length, id);
    assert.ok(sounds.every(c => Number.isFinite(c.delay) && c.delay >= 0), id);
    live.board.view.fullSnapshot = true;
    assert.deepEqual(planAudio(old, live, 150), [], id);
  }
  assert.deepEqual(base, original);
});

test("public deck flights require exact counts and public receipts and never carry a ref", () => {
  const [a, b] = cardMotionFrames("top-exile-many", base).map(view => ({ view, scope }));
  assert.deepEqual(planOutcomeCues(a, b), [{ kind: "pile", seat: "A", from: "lib", to: "ex", count: 4 }]);
  const [cue] = planAudio(hearing(a.view), hearing(b.view), 150);
  assert.equal(cue.bus === "spells" && cue.family, "banish");
  for (const invalid of [{ pub: false }, { motion: {} }, { id: 2 }, { c: "card.draw" }]) {
    const changed = structuredClone(b);
    Object.assign(changed.view.events[0], invalid);
    assert.deepEqual(planOutcomeCues(a, changed), []);
  }
  record(record(b.view.state.players).A).lib_n = 72;
  assert.deepEqual(planOutcomeCues(a, b), []);
});

test("a public cast starts at the one corroborated pile without consulting a private face", () => {
  for (const [id, zone] of [["cast-exile", "ex"], ["siege-cast", "ex"], ["cast-command", "cmd"], ["cast-grave", "gy"], ["cast-top", "lib"]]) {
    const [a, b] = cardMotionFrames(id, base).map(view => ({ view, scope }));
    const [spell] = tableauSpells(b);
    assert.deepEqual(pileCastOrigin(a, b, spell), { seat: "A", zone });
    assert.equal(pileCastOrigin(a, { ...b, scope: "different table" }, spell), undefined);
    const owner = record(record(a.view.state.players).A);
    if (zone === "lib") owner.public_top = false;
    else record(list(owner[zone])[0]).fd = 1;
    assert.equal(pileCastOrigin(a, b, spell), undefined);
  }
  const [a, b] = cardMotionFrames("quick", base).map(view => ({ view, scope }));
  assert.equal(tableauSpells(b).length, 0);
  assert.deepEqual(planStackCues(a, b), []);
  assert.equal(directPermanentDrops(a, b).length, 1);
});

test("a commander can finish its public lift across priority or in one cast-and-resolve packet", () => {
  const [a, b] = cardMotionFrames("cast-command", base).map(view => ({ view, scope }));
  const [spell] = tableauSpells(b);
  assert.ok(continuesCast(spell, { ...spell, depth: 1 }));
  assert.ok(!continuesCast(spell, { ...spell, card: { ...spell.card, trace: { origin: "hand" } } }));
  const commander = { id: "A18", cid: "e0000018", n: "Captain", cmd: 1, t: "Creature" };
  const partner = { ...commander, id: "A19", cid: "e0000019", n: "Admiral" };
  const cast = { id: 1, c: "stack.cast", pub: true, a: "A" };
  const resolve = { id: 2, c: "stack.resolve", pub: true, a: "A",
    motion: { v: 1, kind: "stack", ref: "S2" }, entry_cues: { v: 1, cards: [{ seat: "A", ref: commander.id }] } };
  const before = { scope, view: { ...base, principal: "spectator", state: { players: { A: { cmd: [partner, commander] } } } } };
  const after = { scope, view: { ...before.view, viewRevision: 2, packetNumber: 2, events: [cast, resolve],
    state: { players: { A: { cmd: [partner], bf: [commander] } } } } };
  assert.equal(directPermanentDrops(before, after)[0].fromCommand, true);
  for (const extra of [{ fd: true }, { phased_out: true }, { id: "A99" }, { face: 1 }, { cid: "mismatch" }]) {
    const invalid = { ...before, view: { ...before.view, state: { players: { A: { cmd: [{ ...commander, ...extra }] } } } } };
    assert.ok(!directPermanentDrops(invalid, after)[0].fromCommand);
  }
  for (const extra of [{ a: "B" }, { pub: false }, { id: 3 }, { motion: { ref: "S2" } },
    { motion: { v: 1, kind: "stack", ref: "S3" } }]) {
    const invalid = { ...after, view: { ...after.view, events: [{ ...cast, ...extra }, resolve] } };
    assert.ok(!directPermanentDrops(before, invalid)[0].fromCommand);
  }
});

test("Battle and tapped permanent flights finish at opposite quarter turns", () => {
  const start = { left: 0, top: 0, width: 200, height: 280 } as DOMRect;
  const end = { left: 100, top: 40, width: 140, height: 100 } as DOMRect;
  const battle = flightFrames(start, end, false, "resolve", true);
  assert.match(String(battle[0].transform), /rotateZ\(0deg\) scale\(2,2\)/);
  assert.match(String(battle.at(-1)?.transform), /rotateZ\(90deg\) scale\(1,1\)/);
  assert.match(String(flightFrames(start, end, true, "resolve").at(-1)?.transform), /rotateZ\(-90deg\)/);
});

test("new token groups wait for space and leave existing stacks visible", () => {
  const [before, after] = cardMotionFrames("tokens", base).map(hearing);
  const [old, ...tokens] = after.layout.cards.filter(row => row.seat === "A");
  const stack = { ...tokens[0], key: "stack", stack: tokens.map(row => row.card!) };
  const layout = { ...after.layout, cards: [old, stack] };
  assert.deepEqual([...newEntrySlots(before.board, after.board, layout)], ["stack"]);
  assert.equal(newEntrySlots(before.board, after.board, { ...layout, cards: [
    { ...stack, stack: [...stack.stack, old.card!] },
  ] }).size, 0);
  assert.equal(entryPose(stack, spaceDuration, 0).scale, 0);
  assert.equal(entryPose(stack, tokenContact, 0).scale, 1);
  assert.ok(entryPose(stack, tokenContact, 1).scale < 1);
  for (let age = 0; age <= 1100; age += 8) {
    const { rect } = entryPose(stack, age, 0);
    assert.ok(rect.x >= stack.x && rect.y >= stack.y);
    assert.ok(rect.width <= stack.width && rect.height <= stack.height);
  }
  const [cue] = planAudio(before, { ...after, layout }, 0);
  assert.equal(cue.delay, tokenContact);
});

test("the table receives the expected spell, entry, zone and departure cues", () => {
  const pair = (id: string) => cardMotionFrames(id, base).map(view => ({ view, scope })) as
    [{ view: ProjectedView; scope: string }, { view: ProjectedView; scope: string }];
  for (const family of ["exile", "destroy", "sweep", "banish", "restore", "enhance", "resolve", "counter", "fizzle"]) {
    const [act] = resolutionPlan(...pair(family));
    assert.equal(act.family, family);
    if (family === "sweep" || family === "banish") assert.equal(act.total, 4);
  }
  const [prior, now] = pair("battle");
  assert.equal(planStackCues(prior, now)[0].arrival?.zone, "bf");
  const [arrival] = planPermanentArrivals(prior, now, hearing(now.view).layout);
  assert.equal(arrival.landing?.kind, "permanent");
  assert.ok(arrival.delay > 0);
  assert.equal(directPermanentDrops(...pair("quick"))[0].fromHand, true);
  assert.equal(libraryArrivals(...pair("search")).length, 1);
  assert.equal(planOutcomeCues(...pair("grave-exile")).length, 4);
  assert.deepEqual(planOutcomeCues(...pair("opponents-exile")).map(cue => cue.kind === "pile" && cue.seat), ["B", "C", "D"]);
  assert.deepEqual(planOutcomeCues(...pair("search-hand")), [{ kind: "pile", from: "lib", to: "hand", seat: "A", count: 1 }]);
  assert.equal(planOutcomeCues(...pair("tuck"))[0].kind, "tuck");
  const [old, controlled] = pair("control");
  assert.deepEqual(planOutcomeCues(old, controlled), [{ kind: "transfer", ref: "A1",
    from: { seat: "A", zone: "bf" }, to: { seat: "B", zone: "bf" } }]);
  controlled.view.events[0].c = "zone.move";
  assert.deepEqual(planOutcomeCues(old, controlled), []);
  assert.equal(planOutcomeCues(...pair("bottom-rise")).length, 1);
  assert.equal(planOutcomeCues(...pair("mill"))[0].kind, "mill");
  const [top] = planZoneCues(...pair("land-top"), "A");
  assert.equal(top.kind === "land" && top.origin, "known_top");
});
