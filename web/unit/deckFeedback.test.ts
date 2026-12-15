import assert from "node:assert/strict";
import test from "node:test";
import { rulesCards } from "../src/deckFeedback.ts";

test("all rules names survive the detail limit without duplicating stale cards or editor rows", () => {
  const names = Array.from({ length: 52 }, (_, index) => String(index));
  const check = {
    trusted_only_ready: false,
    problem_card_names: [...names, "stale", "51"],
    affected_cards: names.slice(0, 40).map(name => ({ name, reasons: ["missing"] })),
    data_integrity_blockers: [{ card: "stale" }],
  } as Parameters<typeof rulesCards>[0];
  assert.deepEqual(rulesCards(check).map(card => card.name), names);
  assert.deepEqual(rulesCards(check, names.slice(0, 51)), [{ name: "51", reasons: [] }]);
  assert.deepEqual(rulesCards(check)[0].reasons, ["missing"]);
});
