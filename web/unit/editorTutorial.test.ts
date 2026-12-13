import assert from "node:assert/strict";
import { test } from "node:test";
import { captain, catalog, details, krenkoDeck, roles } from "../src/tutorials/editor/krenko.ts";
import { checkExercise, handAdvice, starter } from "../src/tutorials/editor/lesson.ts";

test("Krenko practice list is singleton except for basics and covers the stated roles", () => {
  const list = krenkoDeck();
  const quantity = (rows: typeof list) => rows.reduce((sum, row) => sum + row.quantity, 0);
  assert.equal(quantity(list), 100);
  assert.deepEqual(list.filter(row => row.board === "commander").map(row => row.name), [captain]);
  assert.equal(quantity(list.filter(row => row.board === "mainboard")), 99);
  assert.equal(catalog.length, new Set(list.map(row => row.name)).size);
  assert.deepEqual(roles.map(role => quantity(list.filter(row => row.tags.includes(role)))), [36, 9, 10, 10, 24, 10]);
  for (const { name, quantity } of list) {
    assert.equal(quantity, name === "Mountain" ? 36 : 1);
    assert.ok(details[name].color_identity?.every(color => color === "R"));
  }
  assert.equal(details[captain].mana_value, 4);
  assert.equal(details.Mountain.mana_value, 0);
  assert.equal(checkExercise("Repair", list), null);
});

test("the learner repairs an illegal 100-card list without changing the starter", () => {
  const leader = krenkoDeck().slice(0, 1);
  assert.match(checkExercise("Search", [{ ...leader[0], board: "mainboard" }])!, /Commander/);
  assert.equal(checkExercise("Search", leader), null);
  const core = starter("Roles", leader);
  core[0].tags = ["Interaction"];
  assert.match(checkExercise("Roles", core)!, /earlier/);
  for (const row of core) row.tags = krenkoDeck().find(card => card.name === row.name)!.tags;
  const threat = core.find(row => row.name === "Goblin Instigator")!;
  threat.tags = ["Draw"];
  assert.match(checkExercise("Roles", core)!, /Threat/);
  threat.tags = ["threat"];
  assert.equal(checkExercise("Roles", core), null);
  const broken = starter("Repair", core);
  assert.equal(broken.reduce((sum, row) => sum + row.quantity, 0), 100);
  assert.match(checkExercise("Repair", broken)!, /Lightning Bolt/);
  broken.find(row => row.name === "Lightning Bolt")!.quantity = 1;
  assert.match(checkExercise("Repair", broken)!, /Mountain/);
  broken.find(row => row.name === "Mountain")!.quantity = 36;
  assert.equal(checkExercise("Repair", broken), null);
  assert.match(checkExercise("Repair", starter("Repair", core))!, /Lightning Bolt/);
  assert.equal(checkExercise("Repair", krenkoDeck()), null);
});

test("sample hand coaching responds to land count and early plays", () => {
  const list = krenkoDeck();
  const draw = (card: string, n: number) => Array(n).fill(list.find(row => row.name === card)!);
  assert.match(handAdvice(draw("Mountain", 7)), /few plays/);
  assert.match(handAdvice(list.slice(2, 9)), /risky/);
  assert.match(handAdvice([...draw("Mountain", 3), ...list.slice(2, 6)]), /early play/);
  assert.match(handAdvice([...draw("Mountain", 3), ...list.filter(row => details[row.name].mana_value > 2).slice(1, 5)]), /miss/);
});
