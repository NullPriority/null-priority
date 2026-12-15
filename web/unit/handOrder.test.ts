import assert from "node:assert/strict";
import test from "node:test";
import { moveInHand, orderedHand, shuffleHand } from "../src/tabletop/handOrder.ts";

test("hand movement uses card IDs and keeps the latest projection for every retained card", () => {
  const entries = Object.freeze([{ id: "A2", name: "Forest", playable: true },
    { id: "A1", name: "Forest", playable: false }, { id: "A3", name: "Bear", playable: false }]);
  const ids = entries.map(card => card.id);
  const moved = moveInHand(ids, 0, 2);
  assert.deepEqual(moved, ["A1", "A3", "A2"]);
  const revision = [{ ...entries[0], playable: false }, entries[1], { ...entries[2], id: "A4" }];
  const next = orderedHand(revision, moved);
  assert.deepEqual(next.map(card => card.id), ["A1", "A2", "A4"]);
  assert.equal(next[1], revision[0]);
  assert.deepEqual(entries.map(card => card.id), ids);
  assert.deepEqual(orderedHand([...revision, entries[2]], next.map(card => card.id)).at(-1), entries[2]);
});

test("the entire hand can be rearranged independently of the mounted sweep window", () => {
  for (const size of [2, 7, 80, 500]) {
    const ids = Object.freeze(Array.from({length: size}, (_, i) => "A" + i));
    const moved = moveInHand(ids, 0, size - 1);
    assert.equal(moved.at(-1), ids[0]);
    assert.deepEqual(moveInHand(moved, size - 1, 0), ids);
    for (const index of [-1, size]) assert.equal(moveInHand(ids, 1, index), ids);
    for (const n of [0, .45, .999999]) {
      const shuffled = shuffleHand(ids, () => n);
      assert.deepEqual(new Set(shuffled), new Set(ids));
      assert.equal(shuffled.length, size);
      assert.notDeepEqual(shuffled, ids);
    }
  }
  assert.deepEqual(shuffleHand([]), []);
  assert.deepEqual(shuffleHand(["A1"]), ["A1"]);
});
