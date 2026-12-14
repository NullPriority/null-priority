import assert from "node:assert/strict";
import { test } from "node:test";
import { tutorialView } from "../src/tutorials/tutorialView.ts";
import type { ProjectedView } from "../src/protocol.ts";

test("tutorial art follows visible cards without changing the original projection", () => {
  const forest = { cid: "b34bb2dc", n: "Forest" };
  const hidden = { ...forest, fd: 1 };
  const custom = { ...forest, printing: { set_code: "abc" } };
  const token = { ...forest, tok: 1 };
  const raw = { state: { players: { A: { hand: [forest], bf: [hidden, custom, token] } } },
    decision: { ctx: { preview_cards: [forest] } } } as unknown as ProjectedView;
  const view = tutorialView(raw);
  const art = { ...forest, printing: { set_code: "woe", collector_number: "266", language: "en",
    scryfall_id: "ecd6d8fb-780c-446c-a8bf-93386b22fe95" } };
  assert.deepEqual(view.state.players, { A: { hand: [art], bf: [hidden, custom, token] } });
  assert.deepEqual(view.decision?.ctx.preview_cards, [art]);
  assert.equal("printing" in forest, false);
  assert.deepEqual(raw.decision?.ctx.preview_cards, [forest]);
});

import { statGroups } from "../src/table/inspection/ruleChanges.ts";

test("group stat changes by public source, ability, duration and amount", () => {
  const a = { operation: "modify_power_toughness", source_ref: "A2", ability_id: 1, p: 3, q: 0 };
  const groups = statGroups([a, { ...a }, { ...a, source_ref: "A3" }, { ...a, ability_id: 2 },
    { ...a, duration: "until_end_of_turn" }, { ...a, p: -1, q: -1 }]);
  assert.deepEqual(groups.map(g => [g.amount, g.count]), [
    ["+3/0", 2], ["+3/0", 1], ["+3/0", 1], ["+3/0", 1], ["-1/-1", 1],
  ]);
});
