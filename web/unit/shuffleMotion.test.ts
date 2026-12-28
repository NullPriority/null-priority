import assert from "node:assert/strict";
import test from "node:test";
import type { JsonValue } from "../src/generated/protocol.ts";
import { budget, planAudio, type Hearing } from "../src/tabletop/audio/planAudio.ts";
import { libraryShuffles, pileTravelMs, riffleStart } from "../src/tabletop/motion/libraryShuffle.ts";

type Row = Record<string, JsonValue>;
const shuffle = { id: 5, c: "library.shuffle", pub: true, a: "A", motion: { v: 1, kind: "shuffle", seat: "B" } };
const search = { id: 4, c: "library.search", pub: true, a: "B",
  motion: { v: 1, kind: "pile_move", seat: "B", from: "lib", to: "hand", count: 1 } };

function frame(index: number, events: Row[] = [], player: Row = {}): Hearing {
  const scope = "table";
  return {
    board: { scope, view: {
      principal: "spectator", viewHash: String(index), viewRevision: index, packetNumber: index,
      events, decision: null, definitions: {}, state: {
        players: { A: { in: 1, lib_n: 25 }, B: { in: 1, lib_n: 30, hand_n: 2, ...player } },
      },
    } },
    layout: { cards: [], lanes: [], guides: [], seats: [] }, width: 900, animated: true, contacts: true,
    observation: { scope, online: true, full: false, revision: index, turn: 1 },
  };
}

test("the library owner, not the actor, gets one physical shuffle even for repeated occurrences", () => {
  const prev = frame(1), next = frame(2, [shuffle, { ...shuffle, id: 6 }]);
  for (const principal of ["pilot:A", "pilot:B", "spectator"]) {
    prev.board.view.principal = next.board.view.principal = principal;
    assert.deepEqual(libraryShuffles(prev.board, next.board), [{ seat: "B", delay: 0 }]);
    assert.deepEqual(planAudio(prev, next, 0), [{ bus: "cards", action: "shuffle", delay: riffleStart, pan: 0 }]);
  }
});

test("search and return finish before the shuffle and its sound", () => {
  const before = frame(1), after = frame(2, [search, shuffle], { lib_n: 29, hand_n: 3 });
  assert.deepEqual(libraryShuffles(before.board, after.board), [{ seat: "B", delay: pileTravelMs(1) }]);
  const cues = budget()(planAudio(before, after, 0), 0);
  assert.deepEqual(cues.map(cue => cue.delay), [0, pileTravelMs(1) + riffleStart]);
  after.animated = false;
  after.motionEnabled = true;
  assert.equal(planAudio(before, after, 0).at(-1)?.delay, pileTravelMs(1) + riffleStart);
  after.motionEnabled = false;
  assert.equal(planAudio(before, after, 0).at(-1)?.delay, 0);
  const tuck = { id: 4, c: "zone.move", pub: true, a: "B", motion: { v: 1, kind: "tuck", seat: "B", ref: "R" } };
  const from = frame(1, [], { bf: [{ id: "R", n: "Example", owner: "B" }] });
  assert.deepEqual(libraryShuffles(from.board, frame(2, [tuck, shuffle], { lib_n: 31 }).board),
    [{ seat: "B", delay: pileTravelMs(1) }]);
});

test("no shuffle from counts, loss of top knowledge, private or malformed receipts, or replayed events", () => {
  const before = frame(1, [], { public_top: true, known_top: [{ id: "T", n: "Example" }] });
  for (const event of [search, { ...shuffle, pub: false }, { ...shuffle, c: "library.search" },
    { ...shuffle, motion: null, s: "Seat B shuffled." }, { ...shuffle, motion: { ...shuffle.motion, v: 2 } },
    { ...shuffle, motion: { ...shuffle.motion, seat: "Z" } }]) {
    const after = frame(2, [event], { lib_n: 29, hand_n: 3 });
    assert.deepEqual(libraryShuffles(before.board, after.board), []);
    assert.ok(!planAudio(before, after, 0).some(cue => cue.bus === "cards" && cue.action === "shuffle"));
  }
  const after = frame(2, [shuffle]);
  assert.deepEqual(libraryShuffles(frame(1, [shuffle]).board, after.board), []);
  after.board.view.fullSnapshot = true;
  assert.deepEqual(libraryShuffles(before.board, after.board), []);
});
