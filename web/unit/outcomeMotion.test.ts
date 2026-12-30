import assert from "node:assert/strict";
import test from "node:test";
import type { JsonValue } from "../src/generated/protocol.ts";
import { exileStepMs, planOutcomeCues } from "../src/tabletop/motion/planOutcomeMotion.ts";
import { combatReadouts, publicClashes, attackerBreak, blockerBreak, clashClearance } from "../src/tabletop/motion/combatClash.ts";
import { contactArrival, contactPress, contactLength } from "../src/tabletop/motion/contactPose.ts";
import { resolutionPlan } from "../src/tabletop/motion/resolutionPlan.ts";
import type { BoardMotion } from "../src/tabletop/motion/planCues.ts";
import { finalStrike, finishCursor } from "../src/tabletop/motion/finalCombat.ts";

const card = { id: "A1", n: "Unit", cid: "unit", owner: "A" };
type Row = Record<string, JsonValue>;
function frame(n: number, player: Row, events: Row[] = [], principal = "pilot:A"): BoardMotion {
  return { scope: "table", view: { principal, viewRevision: n, viewHash: String(n), packetNumber: n, definitions: {},
    decision: null, events: events.map((event, i) => ({ id: i + 1, pub: true, ...event })), state: { players: { A: player } } } };
}

test("a closing strike needs a fresh, visible combat hit and an actual elimination, even with positive life", () => {
  const before = frame(4, { bf: [card], hand: [{ n: "private" }] }).view;
  before.state.players = { ...before.state.players as Row, B: { in: 1, life: 18 } };
  const cursor = finishCursor("one", before);
  assert.ok(!JSON.stringify(cursor).includes("private"));
  const damage = { c: "combat.damage", motion: { v: 1, kind: "hits", turn: 15, step: 1, firstStrike: true,
    hits: [{ amount: 7, source: { kind: "card", ref: "A1" }, recipient: { kind: "seat", ref: "B" } }] } };
  const after = frame(5, { bf: [card] }, [damage, { c: "player.eliminated", a: "B" }]).view;
  after.state.turn = { seq: 15 };
  after.state.players = { ...after.state.players as Row, B: { in: 0, life: 11 } };
  const plan = finalStrike(cursor, "one", after, "A");
  assert.deepEqual(plan?.defeated, ["B"]);
  assert.deepEqual(plan?.keys, ["1/0"]);
  assert.equal(finalStrike(undefined, "one", after, "A"), undefined);
  assert.equal(finalStrike(cursor, "different", after, "A"), undefined);
  assert.equal(finalStrike(cursor, "one", after, "B"), undefined);
  for (const change of [{ fullSnapshot: true }, { timeline: "rewound" }, { baseViewHash: "other" },
    { principal: "spectator" }, { events: [after.events[0]] }, { events: [{ ...after.events[0], pub: false }, after.events[1]] },
    { state: { ...after.state, players: before.state.players } }]) {
    assert.equal(finalStrike(cursor, "one", { ...after, ...change }, "A"), undefined);
  }
});

test("a pile return uses a public departure and only the pilot's exact projected hand", () => {
  const receipt = { c: "zone.move", motion: { v: 1, kind: "pile_move", seat: "A", from: "gy", to: "hand" } };
  const old = { gy: [card], hand_n: 0 }, live = { gy: [], hand_n: 1, hand: [card] };
  const expected = { kind: "return", from: "gy", ref: card.id, seat: "A" };
  const check = (principal: string, before: Row, after: Row) =>
    planOutcomeCues(frame(1, before, [], principal), frame(2, after, [receipt], principal));
  assert.deepEqual(check("pilot:A", old, live), [{ ...expected, known: true }]);
  assert.deepEqual(check("pilot:B", old, { gy: [], hand_n: 1, known_hand: [card] }), [{ ...expected, known: false }]);
  assert.deepEqual(check("spectator", old, { gy: [], hand_n: 1 }), [{ ...expected, known: false }]);
  assert.equal(check("pilot:A", old, { ...live, hand: [] })[0].kind, "pile");
  assert.equal(check("pilot:B", { ...old, gy: [{ ...card, fd: 1 }] }, live)[0].kind, "pile");
  assert.deepEqual(planOutcomeCues(frame(1, old), frame(2, live)), []);
  assert.deepEqual(planOutcomeCues(frame(1, old), frame(2, live, [{ ...receipt, pub: false }])), []);
  assert.deepEqual(planOutcomeCues(frame(1, old), frame(3, live, [receipt])), []);
});

test("a battlefield return always turns away for other seats, including spectators with known hands", () => {
  const receipt = { c: "stack.resolve", return_cues: { v: 1, cards: [{ ref: card.id, seat: "A" }] } };
  const live = { bf: [], hand_n: 1, hand: [card], known_hand: [card] };
  for (const principal of ["pilot:A", "pilot:B", "spectator"]) {
    const old = frame(1, { bf: [card] }, [], principal);
    const expected = { kind: "return", seat: "A", ref: card.id, known: principal === "pilot:A" };
    assert.deepEqual(planOutcomeCues(old, frame(2, live, [receipt], principal)), [expected]);
    assert.deepEqual(planOutcomeCues(old, frame(2, live, [receipt, receipt], principal)), []);
    assert.deepEqual(planOutcomeCues(old, frame(2, { ...live, hand_n: 2 }, [receipt], principal)), [{ ...expected, known: false }]);
  }
});

test("only a matching public cost or choice identifies a sacrifice", () => {
  const old = frame(1, { bf: [card] }), live = { bf: [], gy: [card] };
  const move = { c: "zone.move", motion: { v: 1, kind: "depart", ref: card.id, seat: "A", to: "gy" } };
  const cost = { c: "cost.sacrifice", cards: [card] };
  const cue = { kind: "leave", seat: "A", pile: "gy", ref: card.id };
  assert.deepEqual(planOutcomeCues(old, frame(2, live, [move, cost])), [{ ...cue, sacrifice: true }]);
  assert.deepEqual(planOutcomeCues(old, frame(2, live, [{ ...cost, c: "choice.sacrifice" }])), [{ ...cue, sacrifice: true }]);
  assert.deepEqual(planOutcomeCues(old, frame(2, live, [move, { ...cost, pub: false }])), [cue]);
  assert.deepEqual(planOutcomeCues(old, frame(2, live, [{ ...cost, c: "state.creatures_died" }])), [{ ...cue, stateDeath: true }]);
  assert.deepEqual(planOutcomeCues(old, frame(2, { gy: [{ ...card, fd: 1 }] }, [cost])), []);
});

test("exiling a large graveyard shortens each step but keeps each face on screen", () => {
  assert.ok(exileStepMs(4) > 250);
  assert.ok(exileStepMs(20) < exileStepMs(4));
  assert.ok(exileStepMs(85) >= 34 && exileStepMs(85) * 85 < 4000);
  const cards = Array.from({ length: 85 }, (_, i) => ({ ...card, id: "A" + (i + 1) }));
  const receipt = { c: "effect.public_zone_move_set", motion: { v: 1, kind: "transfer_set", from: "gy", to: "ex",
    cards: cards.map(c => ({ seat: "A", ref: c.id })) } };
  const cues = planOutcomeCues(frame(1, { gy: cards }), frame(2, { ex: cards }, [receipt]));
  assert.equal(cues.length, 85);
  assert.ok(cues.every(c => c.kind === "transfer"));
});

test("combat life waits only for launched hits and each step reveals its own subtotal", () => {
  const hit = (step: number, amount: number) => ({ c: "combat.damage", motion: {
    kind: "hits", v: 1, step, firstStrike: step === 1, turn: 7, hits: [{
      source: { kind: "card", ref: "B1" }, recipient: { kind: "seat", ref: "A" }, amount,
    }],
  } });
  const old = frame(1, { life: 40 }), next = frame(2, { life: 31 }, [hit(1, 5), hit(2, 4)]);
  next.view.state.turn = { seq: 7 };
  next.view.state.players = { A: { life: 31 }, B: { bf: [{ id: "B1", n: "Unit" }] } };
  const keys = new Set(["1/0", "2/0"]);
  const pending = combatReadouts(old, next, keys).get("A")!;
  const shown = () => 31 + [...pending.values()].reduce((sum, amount) => sum + amount, 0);
  assert.equal(shown(), 40);
  pending.delete("1/0");
  assert.equal(shown(), 35);
  pending.delete("2/0");
  assert.equal(shown(), 31);
  assert.equal(combatReadouts(old, next, new Set()).size, 0);
  assert.equal(combatReadouts(old, { ...next, scope: "elsewhere" }, keys).size, 0);
  next.view.state.players = { A: { life: 32 } };
  assert.equal(combatReadouts(old, next, keys).size, 0);
});

test("a lethal clash follows public blocked combat, even when departed recipients have no hits", () => {
  const attacker = { ...card, p: 5, q: 4 }, blocker = { id: "B1", n: "Blocker", cid: "blocker", p: 2, q: 2 };
  const old = frame(1, {}), live = frame(2, {}, [
    { c: "combat.damage", cards: [attacker, blocker] },
    { c: "state.creatures_died", cards: [blocker] },
  ]);
  old.view.state.combat = { atk: { A1: "B" }, blk: { A1: ["B1"] } };
  old.view.state.players = { A: { bf: [attacker] }, B: { bf: [blocker] } };
  live.view.state.players = { A: { bf: [attacker] }, B: { gy: [blocker] } };
  assert.deepEqual(publicClashes(old, live), [{ attacker: "A1", blocker: "B1", event: 1 }]);
  assert.equal(resolutionPlan(old, live)[0]?.combat, true);
  assert.ok(blockerBreak >= contactArrival + contactPress + 150);
  assert.ok(attackerBreak >= contactLength && clashClearance > attackerBreak);
  old.view.state.combat = { atk: { A1: "B" }, blk: { A1: ["B1", "B2"] } };
  assert.deepEqual(publicClashes(old, live), []);
  live.view.events[0].pub = false;
  assert.deepEqual(publicClashes(old, live), []);
});
