import assert from "node:assert/strict";
import test from "node:test";
import { quickActionChoices } from "../src/choices/quickAction.ts";

import {
  activeFields,
  choiceCompatibilityErrors,
  castsWithNoTargets,
  choicesWithDefaults,
  executableChoices,
  forcedModalChoices,
  initialChoices, quotedModes,
  initialModalChoices,
  restoreCastChoices,
  updateModalTargetSelection,
  validateChoices,
  selectedTargetCostLabel,
  targetSelectionPrompt,
  visibleTargetMaximum,
} from "../src/choices.ts";
import { enteringAttackPlan, myriadCopyPlan } from "../src/tabletop/enteringAttackPlan.ts";
import type { ChoiceForm, Decision } from "../src/generated/protocol.ts";
import { quantityWheel, steppedQuantity } from "../src/quantityInput.ts";

function form(fields: ChoiceForm["fields"]): ChoiceForm {
  return { v: 1, fields, submit_label: "Submit" };
}

test("quick play submits only the one required projected target, including the normal price variant", () => {
  const group = { id: "target_0", min: 1, max: 1, distinct: true, allow_reuse: false,
    different_from_groups: [], zones: ["stack"], categories: ["spell"], legal_refs: ["S1"] };
  const schema = { count: 1, types_none: ["creature"], groups: [group], legal_refs: ["S1"] };
  const field = { name: "targets", control: "targets", required: true, schema };
  const offer = { id: "cast:A1", action: "cast", card: "A1", auto_pay: true, form: form([field]) };
  const price = { id: "normal", requirements: { U: 1 }, snow: 0, target_schema: schema };
  const branch = { value: "normal", fields: [field] };
  const variants = { field: "cost_option", default: "normal", required: false, options: [branch] };
  const cast = { ...offer, cost_options: [price], form: { ...form([]), variants } };
  const original = structuredClone(cast);
  const expected = { targets: { target_0: ["S1"] } };
  assert.deepEqual(quickActionChoices(offer, false, false), expected);
  assert.deepEqual(quickActionChoices(cast, false, false), { ...expected, cost_option: "normal" });
  assert.deepEqual(cast, original);
  assert.equal(quickActionChoices(cast, true, false), undefined);
  for (const change of [
    { auto_pay: false }, { action: "activate" }, { action: "choose" }, { target_costs: {} },
    { cost_options: [price, { ...price, id: "alternative" }] },
    { cost_options: [{ ...price, additional_life: 2 }] }, { cost_options: [{ ...price, snow: 1 }] },
    { cost_options: [{ ...price, available: false }] },
    { cost_options: [{ ...price, target_costs: {} }] },
    { form: { ...form([]), variants: { ...variants, options: [branch, { value: "free", fields: [] }] } } },
    { form: { ...form([]), variants: { ...variants, when: { field: "choice", value: "cast" } } } },
    { form: { ...form([]), variants: { ...variants, options: [{ ...branch, value: "kicker" }] } } },
    { form: { ...form([{ name: "mana_pool_payment", control: "mana_pool_payment", required: false }]), variants } },
    { form: { ...form([]), variants: { ...variants, options: [{ ...branch,
      fields: [field, { name: "x", control: "integer", minimum: 0, maximum: 1 }] }] } } },
  ]) assert.equal(quickActionChoices({ ...cast, ...change }, false, false), undefined);
  for (const change of [
    { required: false }, { available: false }, { target_costs: {} }, { schema: { groups: [] } },
    { schema: { ...schema, min: 0 } }, { schema: { ...schema, legal_refs: ["S2"] } },
    { schema: { groups: [group, { ...group, id: "second" }] } },
    { schema: { groups: [group], legal_modes: ["first"], min_modes: 1, max_modes: 1,
      mode_schemas: { first: { groups: [group] } } } },
    ...[{ min: 0 }, { max: 2 }, { min: 2, max: 2 }, { legal_refs: [] }, { legal_refs: ["S1", "S2"] },
      { legal_refs: ["S1", "S1"] }, { legal_refs: [""] }, { legal_refs: [12] }, { id: "__proto__" }]
      .map(modifier => ({ schema: { groups: [{ ...group, ...modifier }] } })),
  ]) assert.equal(quickActionChoices({ ...offer, form: form([{ ...field, ...change }]) }, false, false), undefined);
});

test("an explicit activation can use a fixed tap, sacrifice itself or take one forced target", () => {
  const tap = { id: "activate:A5:one", action: "activate", source: "A5", ability: "one",
    mana_ability: true, cost_summary: { tap: 1 } };
  const draw = { ...tap, id: "activate:A5:two", ability: "two", mana_ability: false,
    cost_summary: { m: { GENERIC: 1 }, tap: 1, sac_self: 1 } };
  const sole = { name: "targets", control: "targets", required: true,
    schema: { groups: [{ id: "target", min: 1, max: 1, legal_refs: ["B"] }] } };
  const target = { ...tap, mana_ability: false, form: form([sole]) };
  assert.deepEqual(quickActionChoices(tap, true, true), {});
  assert.deepEqual(quickActionChoices(draw, false, true), {});
  assert.deepEqual(quickActionChoices(target, false, true), { targets: { target: ["B"] } });
  assert.equal(quickActionChoices(draw, true, true), undefined);
  for (const action of [tap, draw, target]) assert.equal(quickActionChoices(action, false, false), undefined);
  for (const change of [
    { cost_summary: { life: 1, tap: 1, sac_self: 1 } }, { cost_summary: { choose_cost: [] } },
    { cost_summary: { announced_x_symbols: 1 } }, { cost_summary: { m: { X: 1 } } }, { cost_summary: { random_discard: 2 } },
    { form: form([{ name: "mana_output", control: "select" }]) }, { cost_options: [{ id: "alternate" }] },
    { form: form([sole, { name: "cost_cards", control: "refs" }]) },
    { form: form([{ ...sole, schema: { groups: [{ id: "target", min: 1, max: 1, legal_refs: ["A","B"] }] } }]) },
    { target_schema: sole.schema },
  ]) assert.equal(quickActionChoices({ ...draw, ...change }, false, true), undefined);
});

test("@T32 quantity adjustments stay on the legal increment and never wrap", () => {
  const bounds = { min: 1, max: 6, step: 2 };
  assert.equal(steppedQuantity("", bounds, 1), 1);
  assert.equal(steppedQuantity("1", bounds, -1), undefined);
  assert.equal(steppedQuantity("2", bounds, 1), 3);
  assert.equal(steppedQuantity("4", bounds, -1), 3);
  assert.equal(steppedQuantity("5", bounds, 1), undefined);
  assert.equal(steppedQuantity("16", bounds, -1), 5);
  assert.equal(steppedQuantity("2", { ...bounds, max: 0 }, -1), undefined);
  const quantity = form([{ name: "x", label: "X", control: "integer", minimum: 0 }]);
  assert.match(validateChoices(quantity, { x: "" }).join(), /integer/);
  assert.match(validateChoices(quantity, { x: Number.MAX_SAFE_INTEGER + 1 }).join(), /integer/);
});

test("@T32 accumulates a trackpad detent and forgets it after reversal or idle", () => {
  const delta = (deltaY: number, timeStamp: number, deltaMode = 0, deltaX = 0) =>
    ({ deltaY, deltaX, deltaMode, timeStamp });
  const first = quantityWheel(undefined, delta(-40, 20));
  const second = quantityWheel(first?.progress, delta(-40, 35));
  assert.equal(second?.complete, false);
  assert.deepEqual(quantityWheel(second?.progress, delta(-20, 40)),
    { direction: 1, complete: true, progress: { direction: 1, amount: 0, at: 40 } });
  assert.equal(quantityWheel(second?.progress, delta(-30, 235))?.complete, false);
  assert.equal(quantityWheel(second?.progress, delta(30, 40))?.progress.amount, 30);
  assert.equal(quantityWheel(undefined, delta(3, 40, 1))?.complete, true);
  assert.equal(quantityWheel(undefined, delta(-1, 40, 2))?.complete, true);
  assert.equal(quantityWheel(undefined, delta(-120, 40))?.progress.amount, 0);
  assert.equal(quantityWheel(second?.progress, delta(-5, 40, 0, 150)), undefined);
});

test("An optional distinct group is shown with the number of currently eligible targets", () => {
  const group = { id: "target_0", min: 0, max: 413, distinct: true, legal_refs: [] };
  assert.equal(visibleTargetMaximum(group), 0);
  assert.equal(targetSelectionPrompt(group), "No eligible targets");
  assert.equal(targetSelectionPrompt({ ...group, categories: ["spell"] }), "No eligible spells on the stack");
  assert.equal(targetSelectionPrompt({ ...group, legal_refs: ["S1"] }), "Choose up to 1");
  assert.equal(targetSelectionPrompt({ ...group, legal_refs: ["S1", "S2", "S3"] }), "Choose up to 3");
  assert.equal(visibleTargetMaximum({ ...group, distinct: false, legal_refs: ["S1"] }), 413);
  assert.equal(targetSelectionPrompt({ ...group, min: 2, legal_refs: ["S1"] }), "Not enough eligible targets");
  assert.equal(targetSelectionPrompt({ ...group, max: 0, maximum_from: "x" }), "Choose 0");
  const actionForm = form([{ name: "targets", control: "targets", schema: { groups: [group] } }]);
  assert.equal(castsWithNoTargets(actionForm, {}), true);
  assert.equal(castsWithNoTargets(actionForm, { targets: { target_0: ["S1"] } }), false);
  assert.equal(castsWithNoTargets(form([]), {}), false);
});

test("A complete modal submits exact typed singleton primitives and forced cardinalities", () => {
  const selected = form([
    { name: "mode", control: "select", required: true, options: [{ value: "first" }] },
    { name: "number", control: "integer", required: true, minimum: 4, maximum: 4 },
    { name: "marked", control: "boolean", required: true, legal_values: [false] },
    { name: "cards", control: "refs", required: true, distinct: true,
      options: [{ value: "A1" }, { value: "A2" }], minimum: 2, maximum: 2 },
    { name: "targets", control: "targets", required: true, schema: {
      groups: [{ id: "target", min: 1, max: 1, legal_refs: ["B1"] }],
    } },
  ]);
  assert.deepEqual(forcedModalChoices(selected), {
    mode: "first", number: 4, marked: false, cards: ["A1", "A2"], targets: { target: ["B1"] },
  });
});

test("A single mandatory reference is selected even when another field needs input", () => {
  const pick = form([
    { name: "cards", control: "refs", required: true, minimum: 1, maximum: 1, options: [{ value: "A1" }] },
    { name: "name", control: "text", required: true },
  ]);
  assert.deepEqual(initialModalChoices(pick), { cards: ["A1"], name: "" });
  assert.equal(forcedModalChoices(pick), undefined);
});

test("Projected modal target groups preserve the original mode and target payload", () => {
  const group = { id: "target", zones: ["battlefield"], categories: ["permanent"],
    min: 1, max: 1, distinct: true, allow_reuse: false, different_from_groups: [], legal_refs: ["B1"] };
  const field = { name: "targets", control: "targets", required: true,
    schema: { mode_count: 1, legal_modes: ["only"], min_modes: 1, max_modes: 1,
      legal_refs: ["B1"], mode_schemas: { only: { groups: [group] } } } };
  assert.deepEqual(forcedModalChoices(form([field])), { targets: { target: ["B1"] }, modes: ["only"] });
  assert.deepEqual(forcedModalChoices(form([{ ...field, schema: { zones: ["battlefield"],
    categories: ["permanent"], count: 1, legal_refs: ["B1"], groups: [group] } }])), { targets: { target: ["B1"] } });
  assert.equal(forcedModalChoices(form([{ ...field, schema: { ...field.schema, min_modes: 0 } }])), undefined);
  assert.equal(forcedModalChoices(form([{ ...field, schema: { ...field.schema, mode_schemas: { only: {
    groups: [{ ...group, legal_refs: ["B1", "B2"] }],
  } } } }])), undefined);
});

test("Modal automation rejects incomplete or ambiguous authority, optional effects and ordering", () => {
  const ref = { name: "cards", control: "refs", required: true,
    minimum: 1, maximum: 1, options: [{ value: "A1" }] };
  const open = [
    { ...ref, required: false, minimum: 0 },
    { ...ref, minimum: 0, maximum: 0, options: [] },
    { ...ref, options: [{ value: "A1", available: false }] },
    { ...ref, options: [{ value: "A1" }, { value: "A2" }] },
    { ...ref, name: "cost_cards" },
    { ...ref, allowed_cardinalities: [0] },
    { ...ref, minimum: 2, maximum: 2, ordered: true, distinct: true, options: [{ value: "A1" }, { value: "A2" }] },
    { name: "pay", control: "boolean", required: true, legal_values: [true] },
    { name: "choice", control: "select", required: true, options: [{ value: "decline" }] },
    { name: "confirm", control: "boolean", required: true, default: true },
    { name: "mode", control: "select", required: true, options: [{ value: "first" }, { value: "second" }], default: "first" },
    { name: "position", control: "integer", required: true, minimum: 1 },
    { ...ref, control: "ordered_partition" },
    { ...ref, control: "unknown" },
  ];
  for (const field of open) assert.equal(forcedModalChoices(form([field])), undefined, JSON.stringify(field));
  assert.equal(forcedModalChoices({ ...form([ref]), v: 2 }), undefined);
  assert.equal(forcedModalChoices({ ...form([ref]), variants: { options: [] } }), undefined);
  assert.equal(forcedModalChoices(form([])), undefined);
});

test("A fixed target requirement can be satisfied in either selected role", () => {
  const groups = [
    { id: "first", min: 1, max: 1, legal_refs: ["flag", "A"] },
    { id: "second", min: 1, max: 1, legal_refs: ["flag", "B"] },
  ];
  const requirement = { kind: "flagbearer", legal_refs: ["flag"] };
  const selectors = [
    { groups, target_choice_requirement: requirement },
    { min_modes: 1, max_modes: 1, legal_modes: ["required"], mode_schemas: {
      required: { groups, target_choice_requirement: requirement },
    } },
  ];
  for (const schema of selectors) {
    const action = form([{ name: "targets", control: "targets", schema }]);
    const modes = schema.mode_schemas ? ["required"] : [];
    assert.deepEqual(validateChoices(action, { modes, targets: { first: ["A"], second: ["flag"] } }), []);
    assert.match(validateChoices(action, {
      modes, targets: { first: ["A"], second: ["B"], unused: ["flag"] },
    }).join(), /Choose at least one Flagbearer/);
  }
});

test("A target requirement uses the chosen count and the complete set of modes", () => {
  const targets = (id: string, min: number, max: number) => ({ id, min, max, legal_refs: ["flag", "A", "B"] });
  const requirement = { kind: "flagbearer", legal_refs: ["flag"], when_target_counts: [{ first: [1, 2] }] };
  const direct = form([{ name: "targets", control: "targets", schema: {
    groups: [targets("first", 0, 2)], target_choice_requirement: requirement,
  } }]);
  assert.deepEqual(validateChoices(direct, { targets: { first: [] } }), []);
  assert.deepEqual(validateChoices(direct, { targets: { first: ["flag", "B"] } }), []);
  assert.match(validateChoices(direct, { targets: { first: ["A", "B"] } }).join(), /Choose at least one Flagbearer/);

  const modal = form([{ name: "targets", control: "targets", schema: {
    min_modes: 2, max_modes: 2, legal_modes: ["one", "two", "three"],
    mode_schemas: {
      one: { groups: [targets("first", 0, 2)] },
      two: { groups: [targets("second", 1, 1)] },
      three: { groups: [targets("third", 1, 1)] },
    },
    combined_target_choice_requirements: [{ ...requirement, modes: ["one", "two"] }],
  } }]);
  assert.deepEqual(validateChoices(modal, { modes: ["two", "one"], targets: { first: [], second: ["A"] } }), []);
  assert.deepEqual(validateChoices(modal, { modes: ["two", "one"], targets: { first: ["A"], second: ["flag"] } }), []);
  assert.deepEqual(validateChoices(modal, { modes: ["one", "three"], targets: { first: ["A"], third: ["B"] } }), []);
  assert.match(validateChoices(modal, {
    modes: ["one", "two"], targets: { first: ["A"], second: ["B"], third: ["flag"] },
  }).join(), /Choose at least one Flagbearer/);
});

test("required controls from newer forms block commitment with a version message", () => {
  const required = form([{ name: "future", label: "Choose a value", control: "future_control", required: true }]);
  assert.match(validateChoices(required, {})[0], /Update Null Priority.*required control/);
  assert.deepEqual(choiceCompatibilityErrors(required, {}), validateChoices(required, {}));
  assert.match(validateChoices({ ...required, v: 2 }, {})[0], /version of the action form/);
  assert.deepEqual(choiceCompatibilityErrors({ ...required, v: 2 }, {}), validateChoices({ ...required, v: 2 }, {}));
  const ordinary = form([{ name: "name", label: "Name", control: "text", required: true }]);
  assert.match(validateChoices(ordinary, {})[0], /required/);
  assert.deepEqual(choiceCompatibilityErrors(ordinary, {}), []);
  const variants = {
    ...form([]),
    variants: { field: "cost_option", default: "normal", options: [
      { value: "normal", fields: [] },
      { value: "future", fields: required.fields },
    ] },
  };
  assert.deepEqual(choiceCompatibilityErrors(variants, { cost_option: "normal" }), []);
  assert.match(choiceCompatibilityErrors(variants, { cost_option: "future" })[0], /required control/);
});

test("resuming a cast keeps offered targets and costs and clears choices that expired", () => {
  const current = form([
    { name: "targets", control: "targets", schema: { groups: [{ id: "target", min: 1, max: 2, legal_refs: ["B", "C"] }] } },
    { name: "cost_cards", control: "refs", minimum: 1, maximum: 1, legal_refs: ["A1"] },
    { name: "mana_pool_payment", control: "mana_pool_payment", rows: [{ id: "new-pool", maximum: 1 }] },
  ]);
  const restored = restoreCastChoices(current, {
    targets: { target: ["B", "D"] }, cost_cards: ["A1"], mana_pool_payment: { "old-pool": 1 },
  });
  assert.deepEqual(restored, { targets: { target: ["B"] }, cost_cards: ["A1"] });
  assert.deepEqual(validateChoices(current, restored), []);
});

test("Exact pool payment submits only bounded quantities from offered mana classes", () => {
  const payment = form([{
    name: "mana_pool_payment", control: "mana_pool_payment", required: false,
    rows: [{ id: "pool-ordinary", maximum: 1 }, { id: "pool-protected", maximum: 2 }],
  }]);
  assert.deepEqual(validateChoices(payment, {}), []);
  assert.deepEqual(executableChoices(payment, { mana_pool_payment: {} }), {});
  const selected = { mana_pool_payment: { "pool-protected": 2 } };
  assert.deepEqual(validateChoices(payment, selected), []);
  assert.deepEqual(executableChoices(payment, selected), selected);
  for (const invalid of [{ "pool-other": 1 }, { "pool-ordinary": 2 }, { "pool-protected": 1.5 }]) {
    assert.equal(validateChoices(payment, { mana_pool_payment: invalid }).length, 1);
  }
});

test("Announced damage is editable and only submitted for its active target form", () => {
  const choices = form([{ name: "targets", control: "targets", schema: {
    groups: [{ id: "target", min: 0, max: 3, legal_refs: ["B", "D"] }],
    damage_allocation: { schema_version: 1, total: 3 },
  } }]);
  const targets = { target: ["B", "D"] };
  assert.deepEqual(validateChoices(choices, { targets }), []);
  assert.deepEqual(executableChoices(choices, { targets }), {
    targets, damage_allocation: { B: 2, D: 1 },
  });
  const edited = { targets, damage_allocation: { B: 1, D: 2 } };
  assert.deepEqual(validateChoices(choices, edited), []);
  assert.deepEqual(executableChoices(choices, edited), edited);
  for (const damage_allocation of [{ B: 1, D: 1 }, { B: 0, D: 3 }, { B: 3 }, { B: 1, D: 2, C: 1 }]) {
    assert.match(validateChoices(choices, { targets, damage_allocation }).join(), /exactly 3 damage/);
  }
  assert.deepEqual(validateChoices(choices, { targets: { target: [] } }), []);
  assert.deepEqual(executableChoices(choices, { targets: { target: [] } }).damage_allocation, {});
  assert.equal(choicesWithDefaults(choices, edited).damage_allocation, undefined);
  assert.deepEqual(executableChoices(form([]), edited), {});
});

test("Announced counter shares use a distinct target form and preserve a selected split", () => {
  const choices = form([{ name: "targets", control: "targets", schema: {
    groups: [{ id: "target", min: 1, max: 3, legal_refs: ["first", "second", "third"] }],
    target_counter_allocation: { schema_version: 1, total: 3 },
  } }]);
  const targets = { target: ["first", "second"] };
  assert.deepEqual(executableChoices(choices, { targets }), {
    targets, target_counter_allocation: { first: 2, second: 1 },
  });
  const edited = { targets, target_counter_allocation: { first: 1, second: 2 } };
  assert.deepEqual(validateChoices(choices, edited), []);
  assert.deepEqual(executableChoices(choices, edited), edited);
  const invalid = { targets, target_counter_allocation: { first: 3, second: 0 } };
  assert.match(validateChoices(choices, invalid).join(), /all three counters/);
  assert.deepEqual(executableChoices(form([]), edited), {});
});

test("Optional counter shares preserve zero, partial and full allocations", () => {
  const make = (spec: Record<string, number | boolean>) => form([{
    name: "targets", control: "targets", schema: {
      groups: [{ id: "target", min: 0, max: 8, legal_refs: ["first", "second"] }],
      target_counter_allocation: spec,
    },
  }]);
  const choices = make({ schema_version: 3, total: 8, up_to: true });
  const targets = { target: ["first", "second"] };
  const empty = { targets: { target: [] } };
  assert.deepEqual(validateChoices(choices, empty), []);
  assert.deepEqual(executableChoices(choices, empty).target_counter_allocation, {});
  for (const second of [1, 3, 6]) {
    const values = { targets, target_counter_allocation: { first: 2, second } };
    assert.deepEqual(validateChoices(choices, values), []);
    assert.deepEqual(executableChoices(choices, values), values);
  }
  for (const second of [0, -1, 1.5, 7, true]) {
    const values = { targets, target_counter_allocation: { first: 2, second } };
    assert.match(validateChoices(choices, values).join(), /at most 8/);
  }
  for (const spec of [
    { schema_version: 3, total: 8, up_to: false },
    { schema_version: 3, total: 0, up_to: true },
    { schema_version: 3, total: 1.5, up_to: true },
  ]) {
    assert.match(validateChoices(make(spec), { targets }).join(), /counter limit/);
  }
  for (const version of [1, 2]) {
    const exact = make({ schema_version: version, total: 3 });
    assert.ok(validateChoices(exact, { targets, target_counter_allocation: { first: 1, second: 1 } }).length);
  }
});

test("Variable divided damage uses the announced X and the printed target ceiling", () => {
  const xField = { name: "x", control: "integer", minimum: 0, maximum: 6 };
  const group = { id: "target", min: 0, max: 2, legal_refs: ["B", "D"] };
  const choices = (increment: number, doubleFrom: number | null) => form([xField, {
    name: "targets", control: "targets", schema: {
      groups: [group],
      damage_allocation: { schema_version: 2, amount: { kind: "x", increment, double_from: doubleFrom } },
    },
  }]);
  const targets = { target: ["B", "D"] };
  const doubled = choices(0, 6);
  assert.deepEqual(validateChoices(doubled, { x: 6, targets, damage_allocation: { B: 3, D: 9 } }), []);
  assert.match(validateChoices(doubled, { x: 6, targets, damage_allocation: { B: 3, D: 3 } }).join(), /12 damage/);
  assert.deepEqual(executableChoices(doubled, { x: 5, targets }), {
    x: 5, targets, damage_allocation: { B: 4, D: 1 },
  });
  assert.ok(validateChoices(doubled, { x: 0, targets }).length);
  assert.deepEqual(executableChoices(choices(1, null), { x: 0, targets: { target: ["B"] } }).damage_allocation, { B: 1 });
  assert.ok(validateChoices(choices(1, null), { x: 0, targets }).length);
});

test("declining a resolving cast ignores its targets and additional payments", () => {
  const cast: ChoiceForm = {
    v: 1, submit_label: "Choose",
    fields: [{ name: "choice", control: "select", required: true,
      options: [{ value: "cast", label: "Cast" }, { value: "decline", label: "Decline" }] }],
    variants: { field: "cost_option", default: "miracle+squad", when: { field: "choice", value: "cast" },
      options: [{ value: "miracle+squad", label: "Miracle with Squad", fields: [
        { name: "squad_count", control: "integer", minimum: 1, required: true },
        { name: "targets", control: "targets", schema: { groups: [
          { id: "target", min: 1, max: 1, legal_refs: ["B"] }] } },
      ] }] },
  };
  assert.deepEqual(activeFields(cast, { choice: "decline" }).map((field) => field.name), ["choice"]);
  assert.deepEqual(validateChoices(cast, { choice: "decline" }), []);
  assert.deepEqual(executableChoices(cast, { choice: "decline", cost_option: "miracle+squad",
    squad_count: 3, targets: { target: ["B"] } }), { choice: "decline" });
  assert.ok(validateChoices(cast, { choice: "cast", cost_option: "miracle+squad" }).length > 0);
  const accepted = { choice: "cast", cost_option: "miracle+squad", squad_count: 1, targets: { target: ["B"] } };
  assert.deepEqual(validateChoices(cast, accepted), []);
  assert.deepEqual(executableChoices(cast, accepted), accepted);
});

test("Per-extra-target prices match the chosen count as well as static target taxes", () => {
  const field = { name: "targets", control: "targets", schema: { groups: [{ id: "target", min: 0, max: 9,
    legal_refs: ["TAXED", "ORDINARY", "THIRD"] }] }, target_costs: {
    clauses: [{ component_id: "tax", any_target_refs: ["TAXED"] }], prices: [
      { modes: [], components: [], target_count: 0, label: "Pay {U}" },
      { modes: [], components: [], target_count: 1, label: "Pay {U}" },
      { modes: [], components: [], target_count: 2, label: "Pay {2}{U}{U}" },
      { modes: [], components: ["tax"], target_count: 1, label: "Pay {2}{U}" },
      { modes: [], components: ["tax"], target_count: 2, label: "Pay {4}{U}{U}" }] } };
  assert.equal(selectedTargetCostLabel(field, { targets: { target: [] } }), "Pay {U}");
  assert.equal(selectedTargetCostLabel(field, { targets: { target: ["ORDINARY"] } }), "Pay {U}");
  assert.equal(selectedTargetCostLabel(field, { targets: { target: ["ORDINARY", "THIRD"] } }), "Pay {2}{U}{U}");
  assert.equal(selectedTargetCostLabel(field, { targets: { target: ["TAXED", "ORDINARY"] } }), "Pay {4}{U}{U}");
  assert.match(selectedTargetCostLabel(field, { targets: { target: ["TAXED", "ORDINARY", "THIRD"] } }) ?? "", /No payable/);
});

test("Declared X updates exact and up-to target groups without limiting paid X", () => {
  for (const exact of [true, false]) {
    const choices = form([
      { name: "x", control: "integer", minimum: 0, maximum: 20 },
      { name: "targets", control: "targets", schema: { groups: [{ id: "target", min: 0, max: 0,
        legal_refs: ["P1", "P2"], [exact ? "count_from" : "maximum_from"]: "x" }] } },
    ]);
    assert.deepEqual(validateChoices(choices, { x: 0, targets: { target: [] } }), []);
    assert.deepEqual(validateChoices(choices, { x: 2, targets: { target: ["P1", "P2"] } }), []);
    assert.equal(validateChoices(choices, { x: 2, targets: { target: ["P1"] } }).length === 0, !exact);
    if (!exact) assert.deepEqual(validateChoices(choices, { x: 20, targets: { target: [] } }), []);
    const target = activeFields(choices, { x: 9, targets: [] })[1];
    assert.equal((target.schema as { groups: { max: number }[] }).groups[0].max, 9);
  }
});

test("Declared X uses the server's minimum and maximum for each target", () => {
  const choices = form([
    { name: "x", control: "integer", minimum: 0, maximum: 4 },
    { name: "targets", control: "targets", schema: {
      groups: [{ id: "target", min: 1, max: 1, legal_refs: ["LOW", "HIGH"] }],
      x_bounds_by_ref: { LOW: { minimum: 0, maximum: 2 }, HIGH: { minimum: 3, maximum: 4 } },
    } },
  ]);
  assert.deepEqual(validateChoices(choices, { x: 0, targets: { target: ["LOW"] } }), []);
  assert.deepEqual(validateChoices(choices, { x: 3, targets: { target: ["HIGH"] } }), []);
  assert.deepEqual(validateChoices(choices, { x: 1, targets: { target: ["HIGH"] } }), [
    "Choose an X within the offered range for each target.",
  ]);
  assert.ok(validateChoices(choices, { x: 3, targets: { target: ["LOW"] } }).length);
  const schema = activeFields(choices, { x: 3 })[1].schema as { groups: { legal_refs: string[] }[] };
  assert.deepEqual(schema.groups[0].legal_refs, ["HIGH"]);
});

test("A stale ordinary target receives one readable group message", () => {
  const choices = form([{ name: "targets", control: "targets", schema: {
    groups: [{ id: "raw_target_group", min: 1, max: 1, legal_refs: ["A"] }],
  } }]);
  assert.deepEqual(validateChoices(choices, { targets: { raw_target_group: ["stale"] } }), [
    "Targets changed. Choose from the current targets.",
  ]);
});

test("Declared X updates the exact graveyard payment count", () => {
  const choices = form([
    { name: "x", control: "integer", minimum: 0, maximum: 3, required: true },
    { name: "exile_cards", control: "refs", minimum: 0, maximum: 0, count_from: "x",
      options: ["C1", "C2", "C3"].map((value) => ({ value, label: value })) },
  ]);
  assert.deepEqual(validateChoices(choices, { x: 0, exile_cards: [] }), []);
  const field = activeFields(choices, { x: 2, exile_cards: [] })[1];
  assert.equal(field.minimum, 2);
  assert.equal(field.maximum, 2);
  assert.ok(validateChoices(choices, { x: 2, exile_cards: ["C1"] }).length);
  assert.deepEqual(validateChoices(choices, { x: 2, exile_cards: ["C1", "C2"] }), []);
  assert.ok(validateChoices(choices, { x: 1, exile_cards: ["C1", "C2"] }).length);
  assert.deepEqual(executableChoices(choices, { x: 2, exile_cards: ["C1", "C2"] }),
    { x: 2, exile_cards: ["C1", "C2"] });
});

test("Declared X uses the server's affordable maximum for the selected tax sources", () => {
  const field = { name: "targets", control: "targets", schema: { groups: [{ id: "target", min: 0, max: 0,
    count_from: "x", legal_refs: ["TAXED", "ORDINARY"] }] },
    target_costs: { clauses: [{ component_id: "tax", any_target_refs: ["TAXED"] }], prices: [
      { modes: [], components: [], label: "Pay {U}", maximum_x: 4 },
      { modes: [], components: ["tax"], label: "Pay {2}{U}", maximum_x: 2 }] } };
  const choices = form([{ name: "x", control: "integer", minimum: 0, maximum: 4 }, field]);
  assert.deepEqual(validateChoices(choices, { x: 2, targets: { target: ["TAXED", "ORDINARY"] } }), []);
  assert.match(selectedTargetCostLabel(field, { x: 3, targets: { target: ["TAXED"] } }) ?? "", /No payable/);
  assert.equal(selectedTargetCostLabel(field, { x: 3, targets: { target: ["ORDINARY"] } }), "Pay {U}");
});

test("Target-dependent casting prices display the server row once per source and reject missing combinations", () => {
  const field = { name: "targets", control: "targets", schema: { groups: [{ id: "target_0", min: 0, max: 2 }] },
    target_costs: { kind: "generic_increase_once_per_source", clauses: [
      { component_id: "esior", any_target_refs: ["COMMANDER_A", "COMMANDER_B"] },
      { component_id: "other", any_target_refs: ["OTHER"] }], prices: [
      { modes: [], components: [], label: "Pay {U}" },
      { modes: [], components: ["esior"], label: "Pay {3}{U}" }] } };
  const choices = form([field]);
  assert.equal(selectedTargetCostLabel(field, { targets: { target_0: [] } }), "Pay {U}");
  assert.equal(selectedTargetCostLabel(field, { targets: { target_0: ["COMMANDER_A", "COMMANDER_B"] } }), "Pay {3}{U}");
  assert.deepEqual(validateChoices(choices, { targets: { target_0: ["COMMANDER_A", "COMMANDER_B"] } }), []);
  assert.match(selectedTargetCostLabel(field, { targets: { target_0: ["COMMANDER_A", "OTHER"] } }) ?? "", /No payable/);
  assert.ok(validateChoices(choices, { targets: { target_0: ["COMMANDER_A", "OTHER"] } }).length);
  assert.deepEqual(executableChoices(choices, { targets: { target_0: ["COMMANDER_A"] }, target_costs: { generic: 0 } }),
    { targets: { target_0: ["COMMANDER_A"] } });
});

test("Distinct-target prices use signed counts and retain repeated target identity", () => {
  const field = { name: "targets", control: "targets", schema: { groups: [
    { id: "one", min: 1, max: 1 }, { id: "two", min: 1, max: 1 }] },
    target_costs: { kind: "generic_adjustment_per_distinct_target", clauses: [
      { component_id: "hinata", generic: -1, counted_targets: "all", any_target_refs: [] }], prices: [
      { modes: [], components: ["hinata"], generic_adjustments: [{ component_id: "hinata", generic: -1 }], label: "Pay {1}{G}{W}" },
      { modes: [], components: ["hinata"], generic_adjustments: [{ component_id: "hinata", generic: -2 }], label: "Pay {G}{W}" }] } };
  assert.equal(selectedTargetCostLabel(field, { targets: { one: ["A"], two: ["A"] } }), "Pay {1}{G}{W}");
  assert.equal(selectedTargetCostLabel(field, { targets: { one: ["A"], two: ["B"] } }), "Pay {G}{W}");
});

test("Creature target prices ignore noncreatures and do not borrow another count's X maximum", () => {
  const field = { name: "targets", control: "targets", schema: { groups: [{ id: "target", min: 0, max: 4 }] },
    target_costs: { clauses: [
      { component_id: "thaumaturge", generic: -1, counted_targets: "creatures", any_target_refs: ["CREATURE", "OTHER"] }], prices: [
      { modes: [], components: ["thaumaturge"], generic_adjustments: [{ component_id: "thaumaturge", generic: -1 }], label: "One creature", maximum_x: 2 },
      { modes: [], components: ["thaumaturge"], generic_adjustments: [{ component_id: "thaumaturge", generic: -2 }], label: "Two creatures", maximum_x: 4 }] } };
  assert.equal(selectedTargetCostLabel(field, { x: 2, targets: { target: ["CREATURE", "ARTIFACT"] } }), "One creature");
  assert.match(selectedTargetCostLabel(field, { x: 3, targets: { target: ["CREATURE", "ARTIFACT"] } }) ?? "", /No payable/);
  assert.equal(selectedTargetCostLabel(field, { x: 3, targets: { target: ["CREATURE", "OTHER"] } }), "Two creatures");
});

test("Opening hand actions allow one eligible card or finishing without exposing a continuation", () => {
  const opening = form([{ name: "refs", label: "Opening-hand card", control: "refs", distinct: true,
    minimum: 0, maximum: 1, options: [{ value: "A01", label: "First opener" },
      { value: "A02", label: "Second opener" }] }]);
  assert.deepEqual(initialChoices(opening), { refs: [] });
  assert.deepEqual(validateChoices(opening, { refs: [] }), []);
  assert.deepEqual(validateChoices(opening, { refs: ["A02"] }), []);
  for (const refs of [["A01", "A02"], ["A01", "A01"], ["FOREIGN"]]) {
    assert.ok(validateChoices(opening, { refs }).length > 0);
  }
  assert.deepEqual(executableChoices(opening, { refs: ["A02"], opening_hand: { index: 3 } }), { refs: ["A02"] });
});

test("Reference forms enforce the issued combined mana value over every selected card", () => {
  const costs = { first: 3, second: 2, third: 2, fourth: 1, extra: 0 };
  const choice = form([{ name: "cards", control: "refs", distinct: true, required: false,
    minimum: 0, maximum: 5, options: Object.keys(costs).map((value) => ({ value })),
    mana_value_budget: { maximum: 6, values: costs } }]);
  assert.deepEqual(validateChoices(choice, {}), []);
  assert.deepEqual(executableChoices(choice, {}), {});
  for (const cards of ["first", { first: true }, [true], [1], ["first", null]]) {
    assert.match(validateChoices(choice, { cards }).join(" "), /list of card references/);
  }
  const single = form([{ name: "cards", control: "refs", minimum: 0, maximum: 1,
    required: false, options: [{ value: "first" }], mana_value_budget: { maximum: 6, values: costs } }]);
  assert.deepEqual(validateChoices(single, { cards: ["first"] }), []);
  assert.deepEqual(executableChoices(single, { cards: ["first"], card: "second" }), { cards: ["first"] });
  assert.ok(validateChoices(single, { cards: "first" }).length);
  const scalar = form([{ name: "card", control: "ref", required: false, options: [{ value: "first" }] }]);
  assert.deepEqual(validateChoices(scalar, { card: "first" }), []);
  assert.deepEqual(executableChoices(scalar, { card: "first" }), { card: "first" });
  for (const cards of [[], ["first", "second", "fourth", "extra"], ["second", "third"]]) {
    assert.deepEqual(validateChoices(choice, { cards }), []);
    assert.deepEqual(executableChoices(choice, { cards }), { cards });
  }
  assert.match(validateChoices(choice, { cards: ["first", "second", "third"] }).join(" "), /mana value 7/);
  for (const cards of [["extra", "extra"], ["foreign"]]) {
    assert.ok(validateChoices(choice, { cards }).length);
  }
  for (const cost of [true, -1, "2", null]) {
    const bad = form([{ name: "cards", control: "refs", minimum: 0, maximum: 1,
      options: [{ value: "bad" }], mana_value_budget: { maximum: 6, values: { bad: cost } } }]);
    assert.ok(validateChoices(bad, { cards: ["bad"] }).length);
  }
});

test("Overlapping untap limits preserve all maximal choices and optional exclusions", () => {
  const limit = form([{ name: "refs", control: "refs", required: true, distinct: true,
    options: ["ANIMATED", "LAND", "CREATURE", "OPTIONAL"].map((value) => ({ value })),
    minimum: 0, maximum: 4, maximal_refs: ["ANIMATED", "LAND", "CREATURE"],
    subset_maxima: [{ refs: ["ANIMATED", "LAND"], maximum: 1 },
      { refs: ["ANIMATED", "CREATURE"], maximum: 1 }] }]);
  assert.deepEqual(validateChoices(limit, { refs: ["ANIMATED"] }), []);
  assert.deepEqual(validateChoices(limit, { refs: ["LAND", "CREATURE"] }), []);
  assert.deepEqual(validateChoices(limit, { refs: ["ANIMATED", "OPTIONAL"] }), []);
  for (const refs of [[], ["LAND"], ["ANIMATED", "LAND"], ["ANIMATED", "ANIMATED"], ["UNKNOWN"]]) {
    assert.ok(validateChoices(limit, { refs }).length > 0);
  }
});

test("Exert costs require declared attackers and keep linked instances independent", () => {
  const exert = form([
    { name: "attackers", control: "assignment_map", required: true, allow_none: true,
      rows: [{ value: "CREATURE", options: [{ value: "B" }] }] },
    { name: "exert", control: "assignment_map", required: false, allow_none: true,
      source_assignment: "attackers", rows: [{ value: "CREATURE", maximum: 2,
        options: [{ value: "first-result" }, { value: "second-result" }] }] },
  ]);
  const attackers = { CREATURE: "B" };
  assert.deepEqual(validateChoices(exert, { attackers, exert: {} }), []);
  assert.deepEqual(validateChoices(exert, { attackers, exert: { CREATURE: "first-result" } }), []);
  assert.deepEqual(validateChoices(exert, { attackers, exert: { CREATURE: ["first-result", "second-result"] } }), []);
  for (const values of [
    { attackers: {}, exert: { CREATURE: "first-result" } },
    { attackers, exert: { CREATURE: ["first-result", "first-result"] } },
    { attackers, exert: { CREATURE: "unknown-result" } },
  ]) assert.ok(validateChoices(exert, values).length);
});

test("dynamic mana allocations enforce colors, integers, total and color multiplicity", () => {
  const field = {name: "mana_output", label: "Mana", control: "mana_modes", required: true,
    allowed_colors: ["G", "U"], total: 3, single_color: false, default: {G: 3}};
  const choicesForm = form([field]);
  for (const mana_output of [{G: 3}, {G: 1, U: 2}, {G: 0, U: 3}]) {
    assert.deepEqual(validateChoices(choicesForm, {mana_output}), []);
  }
  for (const mana_output of [undefined, null, 3, "3", [], {}, {G: "3"}, {G: true},
    {G: 1.5, U: 1.5}, {G: -1, U: 4}, {G: 4}, {G: 2}, {R: 3}, {G: 3, R: 0}]) {
    assert.equal(validateChoices(choicesForm, {mana_output}).length, 1);
  }
  const single = form([{...field, single_color: true}]);
  assert.deepEqual(validateChoices(single, {mana_output: {U: 3}}), []);
  assert.equal(validateChoices(single, {mana_output: {G: 1, U: 2}}).length, 1);
  const zero = form([{...field, total: 0}]);
  for (const mana_output of [{}, {G: 0}, {G: 0, U: 0}]) {
    assert.deepEqual(validateChoices(zero, {mana_output}), []);
  }
  assert.equal(validateChoices(zero, {mana_output: {R: 0}}).length, 1);
  const enumerated = form([{name: "mana_output", control: "mana_modes", required: true,
    options: [{value: {G: 1}}, {value: {U: 1}}]}]);
  assert.deepEqual(validateChoices(enumerated, {mana_output: {U: 1}}), []);
  assert.equal(validateChoices(enumerated, {mana_output: {G: 1, U: 0}}).length, 1);
});

test("combat assignment permits only the server's optional zero or full totals", () => {
  const choicesForm = form([{
    name: "assignments", label: "Combat damage", control: "damage_assignments",
    combat: { damage_sources: { attacker: { power: 5, targets: ["B"], allowed_totals: [0, 5] } } },
  }]);
  assert.deepEqual(validateChoices(choicesForm, { assignments: [] }), []);
  assert.deepEqual(validateChoices(choicesForm, { assignments: [{ source: "attacker", target: "B", amount: 5 }] }), []);
  assert.equal(validateChoices(choicesForm, { assignments: [{ source: "attacker", target: "B", amount: 3 }] }).length, 1);
  const mandatory = form([{
    name: "assignments", label: "Combat damage", control: "damage_assignments",
    combat: { damage_sources: { attacker: { power: 5, targets: ["B"] } } },
  }]);
  assert.equal(validateChoices(mandatory, { assignments: [] }).length, 1);
});

test("copied target slots distinguish retained identities and current objects", () => {
  const choicesForm = form([{
    name: "copy_targets", label: "Copy targets", control: "copy_targets",
    copy_count: 1, may_retain_each_default: true,
    copies: [{default_targets: ["OLD", "OTHER"], default_target_groups: {target: ["OLD", "OTHER"]},
      target_schema: {groups: [{id: "target", min: 2, max: 2, legal_refs: ["OLD", "NEW"]}]}}],
  }]);
  const initial = initialChoices(choicesForm);
  assert.deepEqual(initial.copy_targets, [[{retain: 0}, {retain: 1}]]);
  assert.deepEqual(validateChoices(choicesForm, initial), []);
  initial.copy_targets = [[{retain: 0}, {group: "target", ref: "NEW"}]];
  assert.deepEqual(validateChoices(choicesForm, initial), []);
  initial.copy_targets = [[{group: "target", ref: "OLD"}, {retain: 1}]];
  assert.deepEqual(validateChoices(choicesForm, initial), []);
  initial.copy_targets = [[{retain: true}, {retain: 1}]];
  assert.match(validateChoices(choicesForm, initial)[0], /invalid retained/);
  initial.copy_targets = [[{retain: 0}, {group: "target", ref: "HIDDEN"}]];
  assert.match(validateChoices(choicesForm, initial)[0], /legal new target/);
  initial.copy_targets = [[{retain: 0}]];
  assert.match(validateChoices(choicesForm, initial)[0], /original target count/);
});

test("copied target slots retain departed defaults in their original groups", () => {
  const choicesForm = form([{
    name: "targets", label: "Targets", control: "copy_targets", single_copy: true,
    copy_count: 1, may_retain_each_default: true,
    copies: [{default_targets: ["DEPARTED", "PRESENT"], default_target_groups: {source: ["DEPARTED"], recipient: ["PRESENT"]},
      target_schema: {groups: [
        {id: "source", min: 1, max: 1, legal_refs: []},
        {id: "recipient", min: 1, max: 1, legal_refs: ["NEW"]},
      ]}}],
  }]);
  const initial = initialChoices(choicesForm);
  assert.deepEqual(initial.targets, [{retain: 0}, {retain: 1}]);
  assert.deepEqual(validateChoices(choicesForm, initial), []);
  initial.targets = [{retain: 1}, {retain: 0}];
  assert.match(validateChoices(choicesForm, initial)[0], /invalid retained/);
  initial.targets = [{retain: 0}, {group: "recipient", ref: "NEW"}];
  assert.deepEqual(validateChoices(choicesForm, initial), []);
});

test("copied target slots keep a selected zero-target count", () => {
  const choicesForm = form([{
    name: "copy_targets", label: "Copy targets", control: "copy_targets", copy_count: 1,
    may_retain_each_default: true, copies: [{default_targets: [],
      target_schema: {groups: [{id: "target", min: 0, max: 0, legal_refs: ["AVAILABLE"]}]}}],
  }]);
  const initial = initialChoices(choicesForm);
  assert.deepEqual(initial.copy_targets, [[]]);
  assert.deepEqual(validateChoices(choicesForm, initial), []);
  initial.copy_targets = [[{group: "target", ref: "AVAILABLE"}]];
  assert.match(validateChoices(choicesForm, initial)[0], /original target count/);
});

test("fixed optional costs permit decline or complete payment, not the intervening range", () => {
  const payment = form([{
    name: "cards", label: "Cards", control: "refs", required: false,
    minimum: 0, maximum: 2, allowed_cardinalities: [0, 2], distinct: true,
    options: [{ value: "A01", label: "First" }, { value: "A02", label: "Second" }, { value: "A03", label: "Third" }],
  }]);
  assert.deepEqual(validateChoices(payment, { cards: [] }), []);
  assert.notDeepEqual(validateChoices(payment, { cards: ["A01"] }), []);
  assert.deepEqual(validateChoices(payment, { cards: ["A01", "A02"] }), []);
  assert.notDeepEqual(validateChoices(payment, { cards: ["A01", "A01"] }), []);
  assert.notDeepEqual(validateChoices(payment, { cards: ["A01", "A02", "A03"] }), []);
  const insufficient = form([{ ...payment.fields[0], maximum: 0, allowed_cardinalities: [0] }]);
  assert.deepEqual(validateChoices(insufficient, { cards: [] }), []);
  assert.notDeepEqual(validateChoices(insufficient, { cards: ["A01"] }), []);
  for (const malformed of [[], [false, 2], "0,2"]) {
    const invalid = form([{ ...payment.fields[0], allowed_cardinalities: malformed }]);
    assert.notDeepEqual(validateChoices(invalid, { cards: [] }), []);
  }
  const { allowed_cardinalities: _allowed, ...ordinaryField } = payment.fields[0];
  const ordinary = form([ordinaryField]);
  assert.deepEqual(validateChoices(ordinary, { cards: ["A01"] }), []);
});

test("private mulligan-bottom refs require exactly the server count", () => {
  const bottom = form([
    {
      name: "cards",
      label: "Cards",
      control: "refs",
      required: true,
      minimum: 1,
      maximum: 1,
      options: [
        { value: "A01", label: "Forest" },
        { value: "A02", label: "Island" },
      ],
    },
  ]);
  const choices = initialChoices(bottom);
  assert.deepEqual(choices, { cards: [] });
  assert.match(validateChoices(bottom, choices)[0], /at least 1/);
  choices.cards = ["A02"];
  assert.deepEqual(validateChoices(bottom, choices), []);
  assert.deepEqual(executableChoices(bottom, choices), { cards: ["A02"] });
});

test("cost variants activate only their server-issued fields", () => {
  const cast: ChoiceForm = {
    v: 1,
    fields: [],
    submit_label: "Cast",
    variants: {
      field: "cost_option",
      default: "normal",
      options: [
        {
          value: "normal",
          label: "Normal",
          fields: [
            { name: "x", label: "X", control: "integer", minimum: 0, maximum: 4 },
          ],
        },
        {
          value: "pitch",
          label: "Pitch",
          fields: [
            {
              name: "exile_card",
              label: "Exile card",
              control: "ref",
              required: true,
              options: [{ value: "A03", label: "Blue card" }],
            },
          ],
        },
      ],
    },
  };
  const choices = initialChoices(cast);
  assert.deepEqual(choices, { cost_option: "normal", x: 0 });
  const pitch = choicesWithDefaults(cast, { ...choices, cost_option: "pitch" });
  assert.deepEqual(
    activeFields(cast, pitch).map((field) => field.name),
    ["exile_card"],
  );
  assert.equal(pitch.exile_card, "A03");
  assert.deepEqual(executableChoices(cast, pitch), {
    cost_option: "pitch",
    exile_card: "A03",
  });
});

test("dependent top ordering follows only object-map choices sent to top", () => {
  const ordered = form([
    {
      name: "decisions",
      label: "Decisions",
      control: "object_map",
      minimum: 2,
      keys: ["A01", "A02"],
      options: [
        { value: "pay_life", label: "Pay life" },
        { value: "top", label: "Put on top" },
      ],
    },
    {
      name: "top_order",
      label: "Top order",
      control: "refs",
      ordered: true,
      options_from_map: "decisions",
      required_value: "top",
      minimum: 0,
      maximum: 2,
      options: [
        { value: "A01", label: "First" },
        { value: "A02", label: "Second" },
      ],
    },
  ]);
  const choices = initialChoices(ordered);
  choices.decisions = { A01: "pay_life", A02: "top" };
  const topOrder = activeFields(ordered, choices)[1];
  assert.deepEqual(topOrder.legal_refs, ["A02"]);
  assert.deepEqual(topOrder.options, [
    { value: "A02", label: "Second", available: true },
  ]);
  assert.match(validateChoices(ordered, choices)[0], /Top order requires/);
  choices.top_order = ["A02"];
  assert.deepEqual(validateChoices(ordered, choices), []);
});

test("modal target forms validate modes and group cardinality", () => {
  const target = form([
    {
      name: "targets",
      label: "Targets and modes",
      control: "targets",
      required: true,
      schema: {
        legal_modes: ["destroy", "draw"],
        min_modes: 1,
        max_modes: 1,
        mode_schemas: {
          destroy: {
            groups: [
              { id: "permanent", label: "Permanent", min: 1, max: 1, legal_refs: ["B01"] },
            ],
          },
          draw: { groups: [] },
        },
      },
    },
  ]);
  const choices = initialChoices(target);
  assert.match(validateChoices(target, choices)[0], /Choose at least 1 mode/);
  choices.modes = ["destroy"];
  assert.match(validateChoices(target, choices)[0], /Permanent requires/);
  choices.targets = { permanent: ["B01"] };
  assert.deepEqual(validateChoices(target, choices), []);
  assert.deepEqual(executableChoices(target, choices), {
    targets: { permanent: ["B01"] },
    modes: ["destroy"],
  });
});

test("optional mode pairs allow a decline or two different players", () => {
  const schema = {
    legal_modes: ["first", "second", "third"], min_modes: 0, max_modes: 2, mode_count: 0,
    legal_mode_counts: [0, 2], globally_distinct: true,
    mode_schemas: Object.fromEntries(["first", "second", "third"].map(id =>
      [id, { groups: [{ id, min: 1, max: 1, legal_refs: ["A", "B"] }] }])),
  };
  const field = { name: "targets", control: "targets", required: true, schema };
  const target = form([field]);
  const decline = initialModalChoices(target);
  assert.equal(forcedModalChoices(target), undefined);
  assert.deepEqual(validateChoices(target, decline), []);
  assert.deepEqual(executableChoices(target, decline), { targets: {}, modes: [] });
  const first = { modes: ["first"], targets: { first: ["A"] } };
  assert.match(validateChoices(target, first).join(), /0 or 2/);
  const pair = { modes: ["first", "second"], targets: { first: ["A"], second: ["B"] } };
  assert.deepEqual(validateChoices(target, pair), []);
  assert.deepEqual(executableChoices(target, pair), pair);
  assert.match(validateChoices(target, { ...pair, targets: { first: ["B"], second: ["B"] } }).join(), /different targets/);
  assert.match(validateChoices(target, { modes: [], targets: first.targets }).join(), /selected modes/);
  assert.ok(validateChoices(target, { ...pair, modes: ["first", "first"] }).length);
  const limited = form([{ ...field, schema: { ...schema,
    legal_mode_pairs: [["first", "third"], ["second", "third"]],
  } }]);
  assert.match(validateChoices(limited, pair).join(), /pair of modes/);
  assert.deepEqual(validateChoices(limited, { modes: ["third", "first"], targets: { third: ["B"], first: ["A"] } }), []);
});

test("modal clicks use printed order and retain unaffected target groups", () => {
  const schema = {
    legal_modes: ["mode_1", "mode_2", "mode_3"],
    min_modes: 2,
    max_modes: 2,
    mode_schemas: {
      mode_1: {
        groups: [{ id: "target_1", max: 1, legal_refs: ["A", "B"] }],
      },
      mode_2: { groups: [] },
      mode_3: {
        groups: [{ id: "target_3", max: 1, legal_refs: ["C", "D"] }],
      },
    },
  };
  const third = updateModalTargetSelection(schema, [], {}, "mode_3", true);
  const first = updateModalTargetSelection(
    schema,
    third.modes,
    { target_3: ["D"] },
    "mode_1",
    true,
  );

  assert.deepEqual(first, {
    modes: ["mode_1", "mode_3"],
    targets: { target_3: ["D"] },
  });
  assert.deepEqual(
    updateModalTargetSelection(
      schema,
      first.modes,
      { target_1: ["A"], target_3: ["D"] },
      "mode_1",
      false,
    ),
    { modes: ["mode_3"], targets: { target_3: ["D"] } },
  );
});

test("fully ordered server choices initialize in projected order", () => {
  const triggers = form([
    {
      name: "triggers",
      label: "Triggers",
      control: "refs",
      ordered: true,
      minimum: 2,
      maximum: 2,
      options: [
        { value: "S2", label: "Second" },
        { value: "S1", label: "First" },
      ],
    },
  ]);
  const choices = initialChoices(triggers);
  assert.deepEqual(choices.triggers, ["S2", "S1"]);
  assert.deepEqual(validateChoices(triggers, choices), []);
});

test("ordered library partitions require every legal card exactly once", () => {
  const scry = form([
    {
      name: "cards",
      label: "Cards",
      control: "ordered_partition",
      required: true,
      options: [
        { value: "A01", label: "First" },
        { value: "A02", label: "Second" },
        { value: "A03", label: "Third" },
      ],
    },
  ]);
  const choices = initialChoices(scry);
  assert.deepEqual(choices.cards, {
    top: ["A01", "A02", "A03"],
    bottom: [],
  });
  assert.deepEqual(validateChoices(scry, choices), []);

  choices.cards = { top: ["A03", "A01"], bottom: ["A02"] };
  assert.deepEqual(validateChoices(scry, choices), []);
  assert.deepEqual(executableChoices(scry, choices), {
    cards: { top: ["A03", "A01"], bottom: ["A02"] },
  });

  choices.cards = { top: ["A01"], bottom: ["A01"] };
  assert.match(validateChoices(scry, choices).join(" "), /every card|same card/);
});

test("ordered library partitions honor server-issued Surveil destinations and ordering", () => {
  const surveil = form([
    {
      name: "cards",
      label: "Cards",
      control: "ordered_partition",
      required: true,
      options: [
        { value: "A01", label: "First" },
        { value: "A02", label: "Second" },
      ],
      partitions: {
        graveyard: {
          label: "Graveyard",
          order: "graveyard_top_to_bottom",
        },
        top: { label: "Top of library", order: "top_to_bottom" },
      },
    },
  ]);
  const choices = initialChoices(surveil);
  assert.deepEqual(choices.cards, { top: ["A01", "A02"], graveyard: [] });
  choices.cards = { top: ["A02"], graveyard: ["A01"] };
  assert.deepEqual(validateChoices(surveil, choices), []);
  assert.deepEqual(executableChoices(surveil, choices), {
    cards: { top: ["A02"], graveyard: ["A01"] },
  });
});

test("ordered library partitions honor per-destination limits and permit an empty top", () => {
  const selection = form([{
    name: "cards", label: "Cards", control: "ordered_partition", required: true,
    options: ["A01", "A02", "A03"].map((value) => ({ value, label: value })),
    partitions: {
      top: { label: "Top of library", order: "top_to_bottom", minimum: 0, maximum: 1 },
      exile: { label: "Exile", order: "chosen" },
    },
  }]);
  const choices = initialChoices(selection);
  assert.deepEqual(choices.cards, { top: ["A01"], exile: ["A02", "A03"] });
  assert.deepEqual(validateChoices(selection, choices), []);
  choices.cards = { top: [], exile: ["A03", "A01", "A02"] };
  assert.deepEqual(validateChoices(selection, choices), []);
  assert.deepEqual(executableChoices(selection, choices), choices);
  choices.cards = { top: ["A01", "A02"], exile: ["A03"] };
  assert.match(validateChoices(selection, choices).join(" "), /at most 1/);
  const required = structuredClone(selection);
  const field = required.fields[0] as Record<string, any>;
  field.partitions.exile.minimum = 1;
  field.partitions.top.maximum = 3;
  assert.deepEqual(initialChoices(required).cards, { top: ["A01", "A02"], exile: ["A03"] });
});

test("mana modes preserve an exact server-issued bundle", () => {
  const mana = form([
    {
      name: "mana_output",
      label: "Mana to add",
      control: "mana_modes",
      required: true,
      options: [
        { value: { U: 1 }, label: "Add {U}" },
        { value: { B: 1 }, label: "Add {B}" },
      ],
    },
  ]);
  const choices = initialChoices(mana);
  assert.deepEqual(choices, { mana_output: { U: 1 } });
  assert.deepEqual(validateChoices(mana, choices), []);
  choices.mana_output = { G: 1 };
  assert.match(validateChoices(mana, choices)[0], /legal mana choice/);
});

test("destructive boolean choices require the exact server-issued confirmation", () => {
  const concede = form([
    {
      name: "confirm_concede",
      label: "Concede game",
      control: "boolean",
      required: true,
      legal_values: [true],
      default: true,
    },
  ]);
  const choices = initialChoices(concede);
  assert.deepEqual(choices, { confirm_concede: true });
  assert.deepEqual(validateChoices(concede, choices), []);
  choices.confirm_concede = false;
  assert.match(validateChoices(concede, choices)[0], /explicit confirmation/);
  choices.confirm_concede = "true";
  assert.match(validateChoices(concede, choices)[0], /explicit confirmation/);
});

test("assignment maps enforce server-issued conditional group minimums", () => {
  const blockers = form([
    {
      name: "blocks",
      label: "Blockers and attackers",
      control: "assignment_map",
      minimum_group_sizes: { A17: 2 },
      rows: [],
    },
  ]);
  assert.deepEqual(validateChoices(blockers, { blocks: {} }), []);
  assert.match(
    validateChoices(blockers, { blocks: { B10: "A17" } })[0],
    /at least 2 assignments/,
  );
  assert.deepEqual(
    validateChoices(blockers, {
      blocks: { B10: "A17", B11: "A17" },
    }),
    [],
  );
});

test("multi-block assignments enforce distinct edges, row capacity and menace counts", () => {
  const blockers = form([{name:"blocks",label:"Blocks",control:"assignment_map",
    rows:[{value:"B1",label:"First",maximum:2,options:[{value:"A1"},{value:"A2"},{value:"A3"}]},
      {value:"B2",label:"Second",options:[{value:"A1"}]}],minimum_group_sizes:{A1:2}}]);
  assert.deepEqual(validateChoices(blockers,{blocks:{B1:["A1","A2"],B2:"A1"}}),[]);
  assert.match(validateChoices(blockers,{blocks:{B1:["A1","A2"]}}).join(" "),/at least 2/);
  assert.match(validateChoices(blockers,{blocks:{B1:["A2","A2"]}}).join(" "),/distinct/);
  assert.match(validateChoices(blockers,{blocks:{B1:["A1","A2","A3"]}}).join(" "),/capacity/);
  assert.match(validateChoices(blockers,{blocks:{B2:["A1","A2"]}}).join(" "),/capacity|unavailable/);
});

test("Enlist assignment requires attacking sources and distinct nonattacking donors", () => {
  const enlist = form([{name:"enlist",label:"Enlist",control:"assignment_map",source_assignment:"attackers",exclude_assigned:true,distinct_options:true,
    rows:[{value:"A1",options:[{value:"A2"},{value:"A3"}]},{value:"A4",options:[{value:"A2"},{value:"A3"}]}]}]);
  assert.deepEqual(validateChoices(enlist,{attackers:{A1:"B"},enlist:{A1:"A2"}}),[]);
  assert.match(validateChoices(enlist,{attackers:{A1:"B"},enlist:{A4:"A2"}}).join(" "),/declared attacker/);
  assert.match(validateChoices(enlist,{attackers:{A1:"B",A2:"B"},enlist:{A1:"A2"}}).join(" "),/nonattacking/);
  assert.match(validateChoices(enlist,{attackers:{A1:"B",A4:"B"},enlist:{A1:"A2",A4:"A2"}}).join(" "),/twice/);
});

test("copy targets preserve defaults and validate each copy", () => {
  const copies = form([
    {
      name: "copy_targets",
      label: "Copy targets",
      control: "copy_targets",
      copy_count: 2,
      copies: [
        {
          default_targets: ["B01"],
          target_schema: {
            groups: [{ id: "target", min: 1, max: 1, legal_refs: ["B01", "C01"] }],
          },
        },
        {
          default_targets: ["B01"],
          target_schema: {
            groups: [{ id: "target", min: 1, max: 1, legal_refs: ["B01", "C01"] }],
          },
        },
      ],
    },
  ]);
  const choices = initialChoices(copies);
  assert.deepEqual(choices.copy_targets, [["B01"], ["B01"]]);
  assert.deepEqual(validateChoices(copies, choices), []);
  choices.copy_targets = [{ target: ["C01"] }, { target: [] }];
  assert.match(validateChoices(copies, choices)[0], /Copy 2/);
});

test("A nontarget allocation accepts any legal positive shares within the available total", () => {
  const action = form([{
    name: "counter_allocation", control: "quantity_map", minimum_each: 1, maximum_total: 4,
    options: [{ value: "your-creature" }, { value: "other-creature" }],
  }]);
  const empty = initialChoices(action);
  assert.deepEqual(empty, { counter_allocation: {} });
  assert.deepEqual(validateChoices(action, empty), []);
  assert.deepEqual(executableChoices(action, empty), empty);
  const legal = { counter_allocation: { "your-creature": 2, "other-creature": 1 } };
  assert.deepEqual(validateChoices(action, legal), []);
  assert.deepEqual(executableChoices(action, legal), legal);
  for (const counter_allocation of [
    { "your-creature": 2, "other-creature": 3 },
    { "your-creature": 0 },
    { "your-creature": 0.5 },
    { "your-creature": "1" },
    { "unoffered-card": 1 },
  ]) {
    assert.match(validateChoices(action, { counter_allocation }).join(), /allows up to 4/);
  }
});

test("A private discard selector follows its chosen spell target", () => {
  const choices = form([
    { name: "targets", control: "targets", schema: {
      groups: [{ id: "spell", min: 1, max: 1, legal_refs: ["one", "three"] }],
    } },
    { name: "cost_cards", label: "Discard", control: "refs", minimum: 1, maximum: 1, required: true,
      options: [{ value: "cheap" }, { value: "matching" }],
      legal_refs_by_target: { one: ["cheap"], three: ["matching"] } },
  ]);
  assert.deepEqual(activeFields(choices, { targets: {} })[1].legal_refs, []);
  const first = { targets: { spell: ["one"] }, cost_cards: ["cheap"] };
  assert.deepEqual(activeFields(choices, first)[1].legal_refs, ["cheap"]);
  assert.deepEqual(validateChoices(choices, first), []);
  const changed = { ...first, targets: { spell: ["three"] } };
  assert.deepEqual(activeFields(choices, changed)[1].options,
    [{ value: "cheap", available: false }, { value: "matching", available: true }]);
  assert.ok(validateChoices(choices, changed).some((error) => error.includes("no longer available")));
});

test("scalar options reject disabled, stale and stringified values while preserving numeric IDs", () => {
  const select = form([{ name: "amount", control: "select", required: true,
    options: [{ value: 1, available: false }, { value: 2 }, { value: "3" }] }]);
  assert.deepEqual(initialChoices(select), { amount: 2 });
  for (const amount of [1, 3, "2", 0]) assert.ok(validateChoices(select, { amount }).length > 0);
  for (const amount of [2, "3"]) {
    assert.deepEqual(validateChoices(select, { amount }), []);
    assert.deepEqual(executableChoices(select, { amount }), { amount });
  }
});

test("object and assignment maps reject stale rows and unissued options", () => {
  const map = form([{ name: "votes", control: "object_map", minimum: 1, keys: ["vote:0"],
    options: [{ value: "chaos" }, { value: "other", available: false }] }]);
  assert.deepEqual(validateChoices(map, { votes: { "vote:0": "chaos" } }), []);
  for (const votes of [{ "vote:0": "other" }, { "vote:1": "chaos" }, { "vote:0": 7 }])
    assert.match(validateChoices(map, { votes })[0], /unavailable/);
  const assignment = form([{ name: "helpers", control: "assignment_map", rows: [
    { value: "A", options: [{ value: "B", available: false }] },
  ] }]);
  for (const helpers of [{ C: "B" }, { A: "B" }]) assert.match(validateChoices(assignment, { helpers })[0], /unavailable/);
});

test("copy target groups preserve slot identity and enforce issued membership and distinctness", () => {
  const copy = { default_targets: ["old", "other"], target_schema: { groups: [
    { id: "target", min: 2, max: 2, distinct: true, legal_refs: ["A", "B"] },
  ] } };
  const field = { name: "copy_targets", control: "copy_targets", copies: [copy], may_keep_default: true };
  const copies = form([field]);
  assert.deepEqual(validateChoices(copies, initialChoices(copies)), []);
  assert.deepEqual(validateChoices(copies, { copy_targets: [{ target: ["A", "B"] }] }), []);
  for (const invalid of [{ target: ["A", "A"] }, { target: ["A", "hidden"] },
    { target: ["A", "B"], extra: [] }, ["A", "hidden"]]) {
    assert.match(validateChoices(copies, { copy_targets: [invalid] })[0], /Copy 1/);
  }
  const retained = form([{ ...field, may_retain_each_default: true }]);
  assert.match(validateChoices(retained, { copy_targets: [[{ retain: 1 }, { retain: 0 }]] })[0], /invalid retained/);
});

test("explicit different-target restrictions never apply to unrelated groups", () => {
  const group = { min: 1, max: 1, legal_refs: ["A", "B"] };
  const fields = form([{ name: "targets", control: "targets", schema: { groups: [
    { ...group, id: "a" }, { ...group, id: "b", different_from_groups: ["a"] }, { ...group, id: "c" },
  ] } }]);
  assert.deepEqual(validateChoices(fields, { targets: { a: ["A"], b: ["B"], c: ["A"] } }), []);
  assert.match(validateChoices(fields, { targets: { a: ["A"], b: ["A"], c: ["B"] } })[0], /different targets/);
});

test("counter-kind maps honor the projected stock even below the total budget", () => {
  const counters = form([{ name: "counter_amounts", control: "quantity_map", maximum_total: 3,
    options: [{ value: "shield", maximum: 2 }, { value: "oil", maximum: 1 }] }]);
  assert.deepEqual(validateChoices(counters, { counter_amounts: {} }), []);
  assert.deepEqual(validateChoices(counters, { counter_amounts: { shield: 2, oil: 1 } }), []);
  assert.ok(validateChoices(counters, { counter_amounts: { oil: 2 } }).length);
  assert.ok(validateChoices(counters, { counter_amounts: { shield: 1.5 } }).length);
});

test("repeated mode offers use distinct occurrence IDs without evicting targets at capacity", () => {
  const schema = { mode_count: 2, legal_modes: ["draw", "draw_again", "destroy"],
    mode_schemas: { draw: { groups: [] }, draw_again: { groups: [] },
      destroy: { groups: [{ id: "permanent", min: 1, max: 1, legal_refs: ["B1"] }] } } };
  const modal = form([{ name: "targets", control: "targets", schema }]);
  const prior = { modes: ["draw", "destroy"], targets: { permanent: ["B1"] } };
  assert.deepEqual(updateModalTargetSelection(schema, prior.modes, prior.targets, "draw_again", true), prior);
  assert.deepEqual(validateChoices(modal, { modes: ["draw", "draw_again"], targets: {} }), []);
  assert.ok(validateChoices(modal, { modes: ["draw"], targets: {} }).length);
  for (const mode of ["draw", "unknown"])
    assert.match(validateChoices(modal, { modes: ["draw", mode], targets: {} })[0], /issued mode/);
});

test("an exact quoted mode set seeds only the required occurrences, without selecting targets", () => {
  const ids = ["mode_2", "mode_2_repeat_2"];
  const fields = [{ name: "targets", control: "targets", schema: {
    legal_modes: ids, min_modes: 2, max_modes: 2,
    mode_schemas: Object.fromEntries(ids.map(id => [id, { groups: [
      { id: id + "_target_1", legal_refs: ["B", "C"], min: 1, max: 1 },
    ] }])),
  } }];
  const quote = { ...form([]), variants: { field: "cost_option", default: "twice",
    options: [{ value: "twice", fields }, { value: "variable", fields: [
      { ...fields[0], schema: { ...fields[0].schema, min_modes: 1 } },
    ] }] } };
  assert.deepEqual(initialChoices(quote), { cost_option: "twice", modes: ids, targets: {} });
  assert.equal(validateChoices(quote, initialChoices(quote)).length, 2);
  assert.equal(quotedModes(quote, { cost_option: "variable" }), undefined);
  assert.equal(quotedModes(form(fields), {}), undefined);
});

test("combat rows cannot overstate totals using duplicate, stale or negative assignments", () => {
  const damage = form([{ name: "assignments", label: "Combat damage", control: "damage_assignments",
    combat: { damage_sources: { A1: { power: 5, targets: ["B", "C"] } } } }]);
  const valid = { source: "A1", target: "B", amount: 5 };
  for (const assignments of [
    [valid, { ...valid, source: "stale" }],
    [{ ...valid, target: "stale" }],
    [{ ...valid, amount: 6 }, { ...valid, target: "C", amount: -1 }],
    [{ ...valid, amount: 3 }, { ...valid, amount: 2 }],
  ]) assert.ok(validateChoices(damage, { assignments }).length);
});

test("replacement changes discard inactive answers and enforce the selected roles", () => {
  const form: ChoiceForm = { v: 1, submit_label: "Choose", fields: [
    { name: "replacement", control: "select", required: true,
      options: ["copy", "name", "skip"].map(value => ({ value })) },
    { name: "replacement_objects", control: "refs", by_replacement: {
      copy: { ordered: true, minimum: 2, maximum: 2, required: true,
        options: ["one", "two"].map(value => ({ value })) },
    } },
    { name: "card_name", control: "text", by_replacement: { name: { required: true } } },
  ] };
  const initial = initialChoices(form);
  assert.deepEqual(initial, { replacement: "copy", replacement_objects: ["one", "two"] });
  assert.equal(forcedModalChoices(form), undefined);
  assert.ok(validateChoices(form, { ...initial, replacement: "name" }).length);
  const named = { ...initial, replacement: "name", card_name: "Shock" };
  assert.deepEqual(executableChoices(form, named), { replacement: "name", card_name: "Shock" });
  assert.deepEqual(executableChoices(form, { ...named, replacement: "skip" }), { replacement: "skip" });
});

test("announced mana uses the current issued quantity and rejects stale allocations", () => {
  const form: ChoiceForm = { v: 1, submit_label: "Activate", fields: [
    { name: "mana_output", control: "mana_modes", required: true, count_parameter: "x",
      allowed_colors: ["R", "G"], default: {} },
    { name: "x", control: "integer", minimum: 0, maximum: 3, required: true },
  ] };
  const valid = { x: 3, mana_output: { R: 1, G: 2 } };
  assert.deepEqual(validateChoices(form, valid), []);
  assert.equal(activeFields(form, valid)[0].total, 3);
  assert.deepEqual(validateChoices(form, { x: 0, mana_output: {} }), []);
  for (const x of ["", 1, -1, 4, 3.5]) assert.ok(validateChoices(form, { ...valid, x }).length);
  assert.equal(form.fields[0].total, undefined);
});

function attackingOffer(operation: string, keys: string[], options: string[], destinations: Decision["ctx"]["destinations"]): Decision {
  return { id: "d", cap: "a", actor: "A", kind: "semantic.choice", sim: 0, allow: ["choose"],
    ctx: { operation, destinations },
    legal_actions: [{ id: "choose", action: "choose", form: {
      v: 1, submit_label: "Choose", fields: [{ name: "attacking", control: "object_map", minimum: keys.length,
        required: true, keys, options: options.map(value => ({ value })) }],
    } }],
  };
}

test("entering attackers keep sparse keys and scoped opposing permanents", () => {
  const targets = ["B", "C", "C12", "A94"];
  for (const [operation, prefix] of [["choose_attacking_token_destinations", "mobilize"],
    ["choose_fixed_attacking_token_destinations", "attacking"],
    ["choose_redoubled_stormsinger_destinations", "stormsinger"]]) {
    const keys = [prefix + ":2", prefix + ":4"];
    const plan = enteringAttackPlan(attackingOffer(operation, keys, targets, targets));
    assert.deepEqual(plan?.slots.map(slot => slot.key), keys);
    assert.deepEqual(plan?.slots[1].targets, targets);
  }
  const offer = attackingOffer("choose_myriad_token_destinations", ["myriad:B:0", "myriad:C:1"],
    ["B", "C", "C12"], { B: ["B"], C: ["C", "C12"] });
  assert.deepEqual(enteringAttackPlan(offer)?.slots.map(slot => slot.targets), [["B"], ["C", "C12"]]);
  offer.ctx.destinations = { B: ["B"], C: ["C", "D"] };
  assert.equal(enteringAttackPlan(offer), undefined);
});

test("optional Myriad and unrelated maps never become attack gestures", () => {
  assert.equal(enteringAttackPlan(attackingOffer("choose_myriad_token_destinations",
    ["myriad:B"], ["create", "decline"], {})), undefined);
  assert.equal(enteringAttackPlan(attackingOffer("unrelated", ["attacking:0"], ["C"], ["C"])), undefined);
  const offer = attackingOffer("choose_fixed_attacking_token_destinations", ["attacking:7"], ["B"], ["B"]);
  offer.legal_actions[0].form!.fields.push({ name: "additional", control: "boolean" });
  assert.equal(enteringAttackPlan(offer), undefined);
});

test("Myriad preserves opponent-specific slots and separates optional copies from destinations", () => {
  const offer = attackingOffer("choose_myriad_token_destinations", ["myriad:D", "myriad:C"], ["create", "decline"], {});
  offer.ctx.opponents = ["C", "D"];
  const plan = myriadCopyPlan(offer);
  assert.deepEqual(plan?.choices(["D"]), { attacking: { "myriad:D": "create", "myriad:C": "decline" } });
  assert.deepEqual(plan?.choices([]), { attacking: { "myriad:D": "decline", "myriad:C": "decline" } });
  offer.ctx.opponents = ["C", "B"];
  assert.equal(myriadCopyPlan(offer), undefined);
  offer.ctx.opponents = ["C", "D"];
  offer.legal_actions[0].form!.fields[0].options = [{ value: "C" }, { value: "decline" }];
  assert.equal(myriadCopyPlan(offer), undefined);
});

test("only the selected simultaneous event and shield can delegate prevention amounts", () => {
  const form: ChoiceForm = { v: 1, submit_label: "Choose", fields: [
    { name: "replacement_event", control: "select", required: true, options: [{ value: "first" }, { value: "other" }] },
    { name: "replacement", control: "select", required: true, options: [{ value: "double" }, { value: "shield" }],
      options_by_event: { first: ["shield"], other: ["double"] } },
    { name: "prevention_allocation", control: "object_map", by_replacement: {
      shield: { control: "quantity_map", required: true, minimum_each: 1, exact_total: 3,
        options: [{ value: "hit1", maximum: 1 }, { value: "hit2", maximum: 3 }] },
    } },
  ] };
  const draft = initialChoices(form);
  assert.deepEqual(draft, { replacement_event: "first", replacement: "shield", prevention_allocation: {} });
  const allocated = { ...draft, prevention_allocation: { hit1: 1, hit2: 2 } };
  assert.deepEqual(validateChoices(form, allocated), []);
  for (const bad of [{ hit1: 2, hit2: 1 }, { hit1: "1", hit2: 2 }, { hit2: 1 }, { hidden: 3 }]) {
    assert.ok(validateChoices(form, { ...draft, prevention_allocation: bad }).length);
  }
  assert.ok(validateChoices(form, { ...allocated, replacement_event: "other" }).length);
  const switched = { replacement_event: "other", replacement: "double" };
  assert.deepEqual(executableChoices(form, { ...allocated, ...switched }), switched);
});

test("fight assignments require the issued exact count and different opponents", () => {
  const form: ChoiceForm = { v: 1, submit_label: "Pair", fields: [
    { name: "fight_pairs", control: "object_map", keys: ["T1", "T2", "T3"], minimum: 2, maximum: 2,
      distinct_options: true, options: [{ value: "B1" }, { value: "C1" }, { value: "D1" }] },
  ] };
  assert.deepEqual(validateChoices(form, { fight_pairs: { T2: "C1", T3: "B1" } }), []);
  for (const pairs of [{ T2: "C1" }, { T1: "C1", T3: "C1" }, { T1: "B1", T2: "C1", T3: "D1" }]) {
    assert.ok(validateChoices(form, { fight_pairs: pairs }).length);
  }
});
