import assert from "node:assert/strict";
import test from "node:test";
import type { JsonValue } from "../src/generated/protocol.ts";
import type { BoardMotion } from "../src/tabletop/motion/planCues.ts";
import { changedFaces, pileSides } from "../src/tabletop/motion/outcomeMotion/pileFaces.ts";

function frame(row: Record<string, JsonValue>, principal = "pilot:A"): BoardMotion {
  return { scope: "game", view: {
    principal, viewRevision: 1, viewHash: "state", packetNumber: 1, definitions: {}, decision: null, events: [],
    state: { players: { A: row } },
  } };
}
const one = { id: "A1", n: "Forest" }, two = { id: "A2", n: "Plains" }, three = { id: "A3", n: "Swamp" };

test("search and discard require a complete owner hand on both sides", () => {
  const small = { hand: [one], hand_n: 1 }, full = { hand: [two, one, three], hand_n: 3 };
  const cards = (principal: string, row: Record<string, JsonValue>) =>
    changedFaces(frame(small, principal), frame(row, principal), "A", "hand", 2, true);
  assert.deepEqual(cards("pilot:A", full), [two, three]);
  assert.deepEqual(changedFaces(frame(full), frame(small), "A", "hand", 2, false), [two, three]);
  for (const principal of ["pilot:B", "spectator", "coordinator"]) assert.deepEqual(cards(principal, full), []);
  for (const row of [{ ...full, hand_n: 4 }, { known_hand: full.hand, hand_n: 3 },
    { ...full, hand: [one, two, two] }, { ...full, hand: [one, two, { ...three, fd: true }] },
    { ...full, hand: [two, three, { ...one, id: "A4" }] }]) assert.deepEqual(cards("pilot:A", row), []);
  assert.deepEqual(changedFaces(frame(small), { ...frame(full), scope: "other" }, "A", "hand", 2, true), []);
});

test("mill and exile use the newly public set, ignoring deck and private previews", () => {
  for (const zone of ["gy", "ex"] as const) {
    const publicRow = (cards: JsonValue[]) => frame({ [zone]: cards, known_top: [one], known_hand: [three] }, "spectator");
    const before = publicRow([one]);
    const delta = (cards: JsonValue[]) => changedFaces(before, publicRow(cards), "A", zone, 2, true);
    assert.deepEqual(delta([two, one, three]), [two, three]);
    assert.deepEqual(delta([one, two, { ...three, fd: true }]), []);
    assert.deepEqual(delta([one, two, { ...three, n: "?" }]), []);
    assert.deepEqual(delta([one, two]), []);
  }
});

test("pile surfaces switch only when the card is edge-on, including bottom extractions", () => {
  const path = [{ offset: 0, transform: "rotateY(180deg)" }, { offset: 1, transform: "rotateY(0deg)" }];
  for (const [open, landed, edge] of [
    [false, true, .46], [true, false, .46], [false, false, .46], [true, true, .46],
    [false, true, .475], [false, true, .66],
  ] as const) {
    const frames = pileSides(path, open, landed, edge);
    assert.deepEqual(frames.filter(frame => frame.transform), path);
    const sides = frames.filter(frame => frame["--np-pile-face"]);
    assert.deepEqual(sides.map(frame => frame.offset), open === landed ? [0, 1] : [0, edge, edge, 1]);
    for (const frame of sides) {
      assert.notEqual(frame["--np-pile-face"], frame["--np-pile-sleeve"]);
    }
    for (const time of [0, edge - .001, edge + .001, 1]) {
      const frame = sides.filter(f => (f.offset ?? 0) <= time).at(-1)!;
      assert.equal(frame["--np-pile-face"] === "visible", time < edge ? open : landed);
    }
  }
});
