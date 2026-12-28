import assert from "node:assert/strict";
import test from "node:test";
import type { JsonValue } from "../src/generated/protocol.ts";
import { budget, planAudio, type Hearing } from "../src/tabletop/audio/planAudio.ts";
import { knownTopCards, observeTop } from "../src/tabletop/motion/knownTop.ts";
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

test("only the currently projected, contiguous top cards have positions", () => {
  const cards = ["A", "B", "C", "D", "E", "F"].map(id => ({ id, n: "Example " + id }));
  assert.deepEqual(knownTopCards(cards), cards.slice(0, 5));
  for (const gap of [null, { id: "X", n: "?" }, { id: "X", n: "Secret", fd: true }, { n: "Unknown" }]) {
    assert.deepEqual(knownTopCards([cards[0], gap, cards[1]]), [cards[0]]);
  }
  const ordered = [cards[2], cards[1], cards[0]];
  assert.deepEqual(knownTopCards(ordered), ordered);
  const first = observeTop({ lib_n: 30, known_top: ordered });
  assert.deepEqual(first, { id: "C", known: 3, count: 30, open: false, seen: false, flip: undefined });
  const next = observeTop({ lib_n: 29, known_top: ordered.slice(1) }, first, 2);
  assert.deepEqual(next, { id: "B", known: 2, count: 29, open: false, seen: false, flip: 2 });
  assert.equal(observeTop({ lib_n: 29 }, next), undefined);
  assert.equal(observeTop({ lib_n: 0, known_top: ordered }, first), undefined);
});

test("known top returns and continuing public reveals never create visibility without a current projection", () => {
  const known_top = [{ id: "R", n: "Example" }];
  const returned = { lib_n: 4, known_top };
  const known = observeTop(returned, undefined, 3);
  assert.equal(known?.seen, false);
  const open = observeTop({ ...returned, public_top: true }, known, 4);
  assert.equal(open?.open, true);
  assert.equal(observeTop(returned, open)?.seen, true);
  assert.equal(observeTop({ lib_n: 4 }, open), undefined);
  assert.equal(observeTop(returned)?.seen, false);
});
