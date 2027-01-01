import assert from "node:assert/strict";
import { test } from "node:test";
import { makeTableReturn, parseTableReturn, resolveTableReturn } from "../src/tabletop/tableReturn.ts";

test("@T04 restores only the current tab’s validated and fresh Discord return", () => {
  const now = 3_000_000;
  const attempt = "12a47d2e-6677-4aaa-bbbb-123456789abc";
  const hash = "#/invite/AAAAAAAAAAAAAAAAAAAAAAAA";
  const pending = makeTableReturn(hash, now, attempt);
  const wire = JSON.stringify(pending);
  assert.deepEqual(parseTableReturn(wire, now + 30), pending);
  // In-flight authentication started before the rollout can still return.
  for (const renderer of ["classic", "tabletop"]) {
    const legacy = JSON.stringify({ ...pending, version: 1, renderer });
    const restored = parseTableReturn(legacy, now);
    assert.deepEqual(restored, pending);
    assert.equal(resolveTableReturn(restored, { pathname: "/", hash: "", search: "" }, "linked"),
      "/tabletop" + hash);
  }
  assert.equal(parseTableReturn(wire, now + 600_001), null);
  assert.equal(parseTableReturn(wire, now - 30), null);
  assert.equal(parseTableReturn("{broken}", now), null);
  assert.equal(makeTableReturn("#//outside.example", now, attempt).hash, "");
  assert.equal(makeTableReturn("#/invite/%2fexample", now, attempt).hash, "");
  assert.equal(resolveTableReturn(pending, { pathname: "/", hash: "", search: "" }, "linked"), "/tabletop" + hash);
  assert.equal(resolveTableReturn(pending, { pathname: "/", hash: "", search: "?discord_error=canceled" }, "failure"),
    "/tabletop?discord_error=canceled" + hash);
  assert.equal(resolveTableReturn(pending, { pathname: "/", hash: "#/decks", search: "" }, "linked"), null);
  assert.equal(resolveTableReturn(pending, { pathname: "/", hash: "", search: "" }, "unverified"), null);
});
