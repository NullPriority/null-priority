import assert from "node:assert/strict";
import test from "node:test";
import type { JsonValue } from "../src/generated/protocol.ts";
import { exileStepMs, planOutcomeCues } from "../src/tabletop/motion/planOutcomeMotion.ts";
import type { BoardMotion } from "../src/tabletop/motion/planCues.ts";

const card = { id: "A1", n: "Unit", cid: "unit", owner: "A" };
type Row = Record<string, JsonValue>;
function frame(n: number, player: Row, events: Row[] = [], principal = "pilot:A"): BoardMotion {
  return { scope: "table", view: { principal, viewRevision: n, viewHash: String(n), packetNumber: n, definitions: {},
    decision: null, events: events.map((event, i) => ({ id: i + 1, pub: true, ...event })), state: { players: { A: player } } } };
}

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
