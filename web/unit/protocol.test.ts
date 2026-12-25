import assert from "node:assert/strict";
import test from "node:test";

import { readOutcomes } from "../src/outcomes.ts";
import { applyPatch, canFollowProjection, ingestPacket } from "../src/protocol.ts";
import { restoreProjectionText } from "../src/table/session/projectionText.ts";
import type { DecisionPacket } from "../src/generated/protocol.ts";

async function stateHash(state: Record<string, unknown>): Promise<string> {
  const digest = await crypto.subtle.digest(
    "SHA-256",
    new TextEncoder().encode(JSON.stringify(state)),
  );
  return [...new Uint8Array(digest)]
    .map((byte) => byte.toString(16).padStart(2, "0"))
    .join("")
    .slice(0, 20);
}

test("restores frame-local text before full and delta hash checks", async () => {
  const old = "Flying. ".repeat(100);
  const latest = "Lifelink. ".repeat(100);
  const display = (text: unknown) => ({ display_v1: { text, text_mode: "override" } });
  const makeState = (text: unknown) => ({ players: { A: { bf: [{ ...display(text), id: "T1", o: text }, { ...display(text), id: "T2", o: text }] } } });
  const expectedFull = makeState(old);
  const full: DecisionPacket = { v: "3.0", mode: "full", principal: "spectator", decision: null,
    view: await stateHash(expectedFull), base: null, pkt: 1, view_revision: 1, state: makeState({ text_ref: 0 }) };
  const baseline = await ingestPacket(null, restoreProjectionText(full, [old]));
  assert.deepEqual(baseline.state, expectedFull);
  const expectedDelta = makeState(latest);
  const delta: DecisionPacket = { ...full, mode: "delta", base: full.view, view: await stateHash(expectedDelta),
    pkt: 2, view_revision: 2, state: undefined, patch: [
      { op: "replace", path: "/players/A/bf/0/display_v1/text", value: { text_ref: 0 } },
      { op: "replace", path: "/players/A/bf/1/display_v1", value: display({ text_ref: 0 }).display_v1 },
      { op: "replace", path: "/players/A/bf/0/o", value: { text_ref: 0 } },
      { op: "replace", path: "/players/A/bf/1/o", value: { text_ref: 0 } },
    ] };
  const missing = structuredClone(delta);
  missing.patch![0].value = { text_ref: 1 };
  assert.throws(() => restoreProjectionText(missing, [latest]), /Invalid projection text reference/);
  await assert.rejects(() => ingestPacket(baseline, restoreProjectionText(structuredClone(delta), [old])), /hash/i);

  const changed = await ingestPacket(baseline, restoreProjectionText(delta, [latest]));
  assert.deepEqual(changed.state, expectedDelta);
  const expiry = { players: { A: { bf: [{ id: "T1" }, { id: "T2" }] } } };
  const expired: DecisionPacket = { ...delta, base: delta.view, view: await stateHash(expiry), pkt: 3, view_revision: 3, patch: [
    { op: "remove", path: "/players/A/bf/0/display_v1" },
    { op: "remove", path: "/players/A/bf/1/display_v1" },
    { op: "remove", path: "/players/A/bf/0/o" },
    { op: "remove", path: "/players/A/bf/1/o" },
  ] };
  assert.strictEqual(restoreProjectionText(expired, undefined), expired);
  assert.deepEqual((await ingestPacket(changed, expired)).state, expiry);
});

test("live event tails replace repeated rows without replaying an extra activity entry", async () => {
  const state = { rev: 1 };
  const view = await stateHash(state);
  const baseline = await ingestPacket(null, {
    v: "3.0", mode: "full", principal: "pilot:A", base: null, view, state, view_revision: 1, pkt: 1,
    decision: null, events: [{ id: 10, c: "combat.damage", motion: { v: 1 } }, { id: 11, c: "turn.phase" }],
  });
  const delta = await ingestPacket(baseline, {
    v: "3.0", mode: "delta", principal: "pilot:A", base: view, view, view_revision: 1, pkt: 2,
    decision: null, events: [{ id: 10, c: "combat.damage" }, { id: 12, c: "turn.step" }],
  });
  assert.deepEqual(delta.events, [{ id: 10, c: "combat.damage" }, { id: 11, c: "turn.phase" }, { id: 12, c: "turn.step" }]);
});

test("a completed rewind restores only the authenticated, previously eliminated seat", () => {
  const watching = { principal: "spectator", state: { players: { A: { in: 0 }, B: { in: 0 } } } };
  const pilot = { principal: "pilot:B", state: { players: { B: { in: 1 } } } };
  assert.equal(canFollowProjection(watching, pilot, { seat: "B", rewind: { status: "complete" } }), true);
  assert.equal(canFollowProjection(watching, pilot, { seat: "B", rewind: { status: "pending" } }), false);
  assert.equal(canFollowProjection(watching, pilot, { seat: "A", rewind: { status: "complete" } }), false);
  assert.equal(canFollowProjection(watching, pilot, { seat: null, rewind: { status: "complete" } }), false);
  assert.equal(canFollowProjection(watching, pilot, { seat: "B", timeline_id: "restored", rewind: { status: "declined" } }), true);
  assert.equal(canFollowProjection(watching, { ...pilot, state: watching.state }, { seat: "B", timeline_id: "restored" }), false);
});

test("a full projection starts a new per-connection packet stream", async () => {
  const initialState = { rev: 1 };
  const initial = await ingestPacket(null, {
    v: "3.0",
    mode: "full",
    principal: "pilot:A",
    base: null,
    view: await stateHash(initialState),
    state: initialState,
    view_revision: 1,
    pkt: 9,
    decision: null,
    events: [{ id: 1, c: "old" }],
  });

  const reconnectedState = { rev: 2 };
  const reconnected = await ingestPacket(initial, {
    v: "3.0",
    mode: "full",
    principal: "pilot:A",
    base: null,
    view: await stateHash(reconnectedState),
    state: reconnectedState,
    view_revision: 2,
    pkt: 1,
    decision: null,
    events: [{ id: 2, c: "reconnect" }],
  });

  assert.equal(reconnected.packetNumber, 1);
  assert.deepEqual(reconnected.state, reconnectedState);
  assert.deepEqual(reconnected.events, [{ id: 2, c: "reconnect" }]);

  await assert.rejects(
    ingestPacket(reconnected, {
      v: "3.0",
      mode: "delta",
      principal: "pilot:A",
      base: reconnected.viewHash,
      view: reconnected.viewHash,
      view_revision: 2,
      pkt: 1,
      decision: null,
      patch: [],
    }),
    /stale or duplicated/,
  );
});

test("a rewound timeline rejects an old delta and accepts a full earlier battlefield", async () => {
  const lost = { players: { B: { bf: [], in: 0 } } };
  const restored = { players: { B: { bf: [{ id: "B1" }], in: 1 } } };
  const projection = await ingestPacket(null, {
    v: "3.0", mode: "full", principal: "pilot:A", base: null, pkt: 45,
    view_revision: 45, view: await stateHash(lost), state: lost, decision: null,
  });
  const rewind = { seat: "A", timeline_id: "earlier-board" };
  await assert.rejects(ingestPacket(projection, {
    v: "3.0", mode: "delta", principal: "pilot:A", base: projection.viewHash, pkt: 46,
    view_revision: 19, view: await stateHash(lost), patch: [], decision: null,
  }, undefined, rewind), /requires a full projection/);
  const replacement = await ingestPacket(projection, {
    v: "3.0", mode: "full", principal: "pilot:A", base: null, pkt: 1,
    view_revision: 19, view: await stateHash(restored), state: restored, decision: null,
  }, undefined, rewind);
  assert.equal(replacement.timeline, "earlier-board");
  assert.deepEqual(replacement.state, restored);
});

test("an eliminated pilot follows a full public projection with no private retained data", async () => {
  const initialState = { players: { A: { in: 1 } }, rev: 1 };
  const initial = await ingestPacket(null, {
    v: "3.0", mode: "full", principal: "pilot:A", base: null,
    view: await stateHash(initialState), state: initialState, view_revision: 1, pkt: 4,
    decision: null, defs: [{ cid: "secret-definition" }], events: [{ id: 1, c: "private" }],
  }, { "fixture-token": "a".repeat(24) });
  assert.deepEqual(initial.tokenArt, { "fixture-token": "a".repeat(24) });
  assert.deepEqual(initial.state, initialState);

  const publicState = { players: { A: { in: 0 } }, rev: 2 };
  const publicPacket = {
    v: "3.0", mode: "full", principal: "spectator", base: null,
    view: await stateHash(publicState), state: publicState, view_revision: 2, pkt: 5,
    decision: null, defs: [{ cid: "public-definition" }], events: [{ id: 2, c: "player.eliminated" }],
  } as const;
  const mutablePublicPacket = {
    ...publicPacket, defs: [...publicPacket.defs], events: [...publicPacket.events],
  };
  const observing = await ingestPacket(initial, mutablePublicPacket);
  assert.equal(observing.principal, "spectator");
  assert.equal(observing.tokenArt, undefined);
  assert.deepEqual(Object.keys(observing.definitions), ["public-definition"]);
  assert.deepEqual(observing.events, [{ id: 2, c: "player.eliminated" }]);

  await assert.rejects(ingestPacket(initial, { ...mutablePublicPacket, mode: "delta" }), /another principal/);
  await assert.rejects(ingestPacket(initial, { ...mutablePublicPacket, state: initialState }), /another principal/);
  await assert.rejects(ingestPacket(observing, { ...mutablePublicPacket, principal: "pilot:A" }), /another principal/);
});

test("projection deltas share untouched branches and detach every edited path", () => {
  const state = {
    rev: 1,
    players: { A: { bf: [{ id: "permanent", tap: false }] }, B: { bf: [] } },
    stack: [{ label: "effect" }, { label: "other" }],
  };
  const replacement = { id: "replacement", tap: true };
  const updated = applyPatch(state, [
    { op: "replace", path: "/rev", value: 2 },
    { op: "remove", path: "/stack/0" },
    { op: "add", path: "/players/A/bf/-", value: replacement },
  ]) as typeof state;
  assert.notEqual(updated.players, state.players);
  assert.equal(updated.players.B, state.players.B);
  assert.equal(updated.players.A.bf[0], state.players.A.bf[0]);
  assert.equal(updated.stack[0], state.stack[1]);
  assert.equal(state.stack.length, 2);
  assert.equal(state.players.A.bf.length, 1);
  replacement.tap = false;
  assert.equal(updated.players.A.bf[1].tap, true);

  const next = applyPatch(updated, [{ op: "replace", path: "/rev", value: 3 }]) as typeof state;
  assert.equal(next.players, updated.players);
  assert.equal(next.stack, updated.stack);
  assert.equal(applyPatch(next, []), next);
});

test("reused canonical branches stay immutable and changed branches still verify", async () => {
  const initialState = { players: { A: { life: 40 } }, rev: 1 };
  const initial = await ingestPacket(null, {
    v: "3.0", mode: "full", principal: "pilot:A", base: null,
    state: initialState, view: await stateHash(initialState), view_revision: 1, pkt: 1, decision: null,
  });
  assert.ok(Object.isFrozen((initial.state.players as typeof initialState.players).A));
  assert.ok(!Object.isFrozen(initialState.players.A));
  initialState.players.A.life = 99;

  const nextState = { players: { A: { life: 39 } }, rev: 2 };
  const delta = {
    v: "3.0", mode: "delta", principal: "pilot:A", base: initial.viewHash,
    view: await stateHash(nextState), view_revision: 2, pkt: 2, decision: null,
    patch: [{ op: "replace", path: "/players/A/life", value: 39 }, { op: "replace", path: "/rev", value: 2 }],
  } as const;
  const next = await ingestPacket(initial, { ...delta, patch: [...delta.patch] });
  assert.deepEqual(next.state, nextState);
  assert.equal((initial.state.players as typeof initialState.players).A.life, 40);
  await assert.rejects(ingestPacket(initial, { ...delta, patch: [
    { op: "replace", path: "/players/A/life", value: 7 }, delta.patch[1],
  ] }), /Projected-state hash mismatch/);
});

test("authorized outcomes recover from overlapping pages without guessing missing facts", () => {
  const base = { actor: "A", audience: "public", stage: "committed", revision: 7, group: "roll" };
  const die = { id: 2, result_v1: { ...base, event_id: 2, kind: "die", sides: 20, effective: 22 } };
  const coin = { id: 3, result_v1: { ...base, event_id: 3, kind: "coin", won: false } };
  const choices = [["A", "0007"], ["B", "9007199254740993"]];
  const reveal = { id: 40, result_v1: { ...base, event_id: 40, kind: "secret_numbers", choices } };
  const rows = readOutcomes([reveal, coin], [coin, die], [reveal]);
  assert.deepEqual(rows, [die.result_v1, coin.result_v1, reveal.result_v1]);
  assert.deepEqual(readOutcomes([
    { ...die, id: 1 }, { id: 2, summary: "Legacy roll" },
    { id: 2, result_v1: { ...die.result_v1, natural: 22 } },
    { id: 3, result_v1: { ...coin.result_v1, face: "maybe" } },
    { id: 3, result_v1: { ...coin.result_v1, stage: "pending" } },
    { id: 40, result_v1: { ...reveal.result_v1, audience: "private" } },
    { id: 40, result_v1: { ...reveal.result_v1, choices: [["A", 7]] } },
    { id: 40, result_v1: { ...reveal.result_v1, kind: "secret_vote" } },
  ]), []);
});
