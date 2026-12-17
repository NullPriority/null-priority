import { test } from "node:test";
import assert from "node:assert/strict";
import { reflowStarts } from "../src/tabletop/motion/reflowStarts.ts";
import type { CardPlacement } from "../src/tabletop/scene/boardLayout.ts";

const token = (id: string) => ({ id, name: "Elf" });
const row = (key: string, x: number): CardPlacement => ({
  key, seat: "A", card: token(key), x, y: 10, width: 60, height: 80,
});

test("survivors reflow across a token split and a new arrival", () => {
  const starts = reflowStarts([{ ...row("a", 10), stack: [token("a"), token("b")] }],
    [row("a", 20), row("b", 90), row("c", 160)], new Set(), new Map());
  assert.deepEqual([...starts.values()].map(r => r.x), [10, 10]);
  const next = reflowStarts([row("b", 90)], [row("b", 140)], new Set(), new Map(),
    { starts, progress: .5 });
  assert.equal(next.get("b")?.x, 50);
});

test("departures, hidden cards and turning seats do not get duplicate motion", () => {
  const before = [row("a", 10)];
  const after = [row("a", 90)];
  assert.equal(reflowStarts(before, after, new Set(["a"]), new Map()).size, 0);
  assert.equal(reflowStarts(before, after, new Set(), new Map([["a", true]])).size, 0);
  assert.equal(reflowStarts(before, [{ ...after[0], card: { ...token("a"), faceDown: true } }],
    new Set(), new Map()).size, 0);
});
