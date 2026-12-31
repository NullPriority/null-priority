import assert from "node:assert/strict";
import test from "node:test";
import { flightFrames, type Launch } from "../src/tabletop/motion/flightFrames.ts";
import { planZoneCues } from "../src/tabletop/motion/planZoneMotion.ts";
import type { BoardMotion } from "../src/tabletop/motion/planCues.ts";

test("the first landing or casting frame retains the hand centre, scale and signed angle", () => {
  const to = { left: 280, top: 200, width: 80, height: 112 } as DOMRect;
  for (const angle of [-12, 0, 8.5]) {
    const from = { left: 100, top: 360, width: 120, height: 168, angle } as Launch;
    for (const kind of ["land", "cast", "approach"] as const) {
      const frames = flightFrames(from, to, false, kind);
      assert.match(String(frames[0].transform), /^translate3d\(-160px,188px,0\)/);
      assert.ok(String(frames[0].transform).endsWith("rotateZ(" + angle + "deg) scale(1.5,1.5)"));
      assert.ok(String(frames.at(-1)?.transform).endsWith("rotateZ(0deg) scale(1,1)"));
    }
  }
});

test("a followed seat or spectator never receives a draw face, even with the same visible ref", () => {
  const frame = (principal: string, revision: number): BoardMotion => ({
    scope: "draw",
    view: { principal, viewRevision: revision, packetNumber: revision, viewHash: String(revision),
      decision: null, definitions: {},
      state: { players: { A: { hand_n: revision - 1, lib_n: 71 - revision,
        hand: revision === 1 ? [] : [{ id: "A3", n: "Forest" }] } } },
      events: revision === 1 ? [] : [{ id: 2, pub: true, c: "card.draw", a: "A",
        motion: { v: 1, kind: "draw", count: 1, ref: "A3" } }] },
  });
  for (const principal of ["spectator", "pilot:B", "pilot:A"]) {
    assert.deepEqual(planZoneCues(frame(principal, 1), frame(principal, 2), "A"),
      [{ kind: "draw", count: 1, seat: "A", refs: principal === "pilot:A" ? ["A3"] : [] }]);
  }
});
