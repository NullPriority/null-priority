import assert from "node:assert/strict";
import test from "node:test";
import type { ChoiceForm } from "../src/generated/protocol.ts";
import { clearChangedDependencies, mergeNativeQuoteDomains, nativeQuoteKey } from "../src/table/session/nativeQuoteDomains.ts";

const issued: ChoiceForm = {
  v: 1,
  submit_label: "Cast spell",
  fields: [
    { name: "mode", control: "select" },
    { name: "first_recipient", control: "refs" },
    { name: "second_recipient", control: "refs" },
    { name: "allocation", control: "number", min: 1, max: 3 },
    { name: "mana_sources", control: "refs" },
  ],
};

const draft = { mode: ["mode-1", "mode-2"], first_recipient: ["O3"], second_recipient: ["O4"],
  allocation: 2, mana_sources: ["option-1"], invented: "foreign" };

test("app forwards only choices still issued by the exact quote", () => {
  const updated = mergeNativeQuoteDomains(issued, draft, [
    { name: "second_recipient", state: "inactive" },
    { name: "first_recipient", state: "unchanged" },
    { name: "allocation", state: "constrained", field: { name: "allocation", control: "number", min: 2, max: 2 } },
  ]);
  assert.deepEqual(updated?.form.fields.map(field => field.name), ["mode", "first_recipient", "allocation", "mana_sources"]);
  assert.deepEqual(updated?.choices, { mode: draft.mode, first_recipient: ["O3"], allocation: 2, mana_sources: ["option-1"] });
  assert.equal(updated?.form.fields[2].min, 2);
  assert.equal(issued.fields[3].min, 1);
  assert.deepEqual(draft.second_recipient, ["O4"]);
});

test("app fails closed on unknown, contradictory or control-changing quote updates", () => {
  assert.equal(mergeNativeQuoteDomains(issued, draft, [{ name: "foreign", state: "inactive" }]), undefined);
  assert.equal(mergeNativeQuoteDomains(issued, draft, [
    { name: "mode", state: "inactive" }, { name: "mode", state: "unchanged" },
  ]), undefined);
  assert.equal(mergeNativeQuoteDomains(issued, draft, [
    { name: "mode", state: "constrained", field: { name: "mode", control: "number" } },
  ]), undefined);
});

test("a changed selector clears only the native-declared downstream draft choices", () => {
  const updated = clearChangedDependencies(draft, { ...draft, mode: ["mode-2"] },
    { mode: ["second_recipient", "allocation"], first_recipient: ["mana_sources"] });
  assert.deepEqual(updated.mode, ["mode-2"]);
  assert.deepEqual(updated.first_recipient, ["O3"]);
  assert.deepEqual(updated.mana_sources, ["option-1"]);
  assert.equal(updated.second_recipient, undefined);
  assert.equal(updated.allocation, undefined);
});

test("late quotes never cross a changed principal, capability, rewind branch or edit prefix", () => {
  const scope = { game: "example", principal: "pilot:A", timeline: "branch-a", revision: 4,
    decision: "decision-4", capability: "issued-4", offer: "offer-2" };
  const prefix = '{"mode":["mode-1"]}';
  const initial = nativeQuoteKey(scope, prefix);
  for (const changed of [
    { ...scope, principal: "pilot:B" }, { ...scope, timeline: "branch-b" },
    { ...scope, offer: "offer-3" }, { ...scope, revision: 5 },
    { ...scope, capability: "renewed-4" }, { ...scope, decision: "decision-5" },
  ]) assert.notEqual(nativeQuoteKey(changed, prefix), initial);
  assert.notEqual(nativeQuoteKey(scope, '{"mode":["mode-2"]}'), initial);
});
