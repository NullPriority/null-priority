import assert from "node:assert/strict";
import { test } from "node:test";
import { makeTableReturn, parseTableReturn, resolveTableReturn } from "../src/tabletop/tableReturn.ts";

test("@T04 restores only the current tab’s validated and fresh Discord return", () => {
  const now = 3_000_000;
  const attempt = "12a47d2e-6677-4aaa-bbbb-123456789abc";
  const hash = "#/invite/AAAAAAAAAAAAAAAAAAAAAAAA";
  const pending = makeTableReturn("tabletop", hash, now, attempt);
  const wire = JSON.stringify(pending);
  assert.deepEqual(parseTableReturn(wire, now + 30), pending);
  assert.equal(parseTableReturn(wire, now + 600_001), null);
  assert.equal(parseTableReturn(wire, now - 30), null);
  assert.equal(parseTableReturn("{broken}", now), null);
  assert.equal(makeTableReturn("tabletop", "#//outside.example", now, attempt).hash, "");
  assert.equal(makeTableReturn("tabletop", "#/invite/%2fexample", now, attempt).hash, "");
  assert.equal(resolveTableReturn(pending, { pathname: "/", hash: "", search: "" }, "linked", true), "/tabletop" + hash);
  assert.equal(resolveTableReturn(pending, { pathname: "/", hash: "", search: "?discord_error=canceled" }, "failure", false),
    "/?discord_error=canceled" + hash);
  assert.equal(resolveTableReturn(pending, { pathname: "/", hash: "#/decks", search: "" }, "linked", true), null);
  assert.equal(resolveTableReturn(pending, { pathname: "/", hash: "", search: "" }, "unverified", true), null);
});
