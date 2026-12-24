import assert from "node:assert/strict";
import test from "node:test";

import {
  buildSeatManaPoolSummary,
  sanitizePublicRestrictionLabel,
} from "../src/seatManaPoolModel.ts";

test("empty or zero mana pool returns null", () => {
  assert.equal(buildSeatManaPoolSummary("A", undefined), null);
  assert.equal(buildSeatManaPoolSummary("A", {}), null);
  assert.equal(buildSeatManaPoolSummary("A", { W: 0, G: 0 }), null);
});

test("plain unrestricted step mana renders one icon per color with no indicator", () => {
  const summary = buildSeatManaPoolSummary("A", { G: 2, U: 1, C: 0 });
  assert.ok(summary);
  assert.equal(summary.hasIndicator, false);
  assert.equal(summary.ariaLabel, "Seat A mana pool: 1 blue, 2 green");
  assert.deepEqual(
    summary.colors.map((c) => ({
      color: c.color,
      amount: c.amount,
      needsIndicator: c.needsIndicator,
      ariaLabel: c.ariaLabel,
      buckets: c.buckets.length,
    })),
    [
      { color: "U", amount: 1, needsIndicator: false, ariaLabel: "1 blue mana", buckets: 1 },
      { color: "G", amount: 2, needsIndicator: false, ariaLabel: "2 green mana", buckets: 1 },
    ],
  );
  assert.equal(summary.colors[1].buckets[0].restrictionLabel, null);
  assert.equal(summary.colors[1].buckets[0].retention, "step");
  assert.equal(summary.colors[1].buckets[0].retentionLabel, "this step");
});

test("mixed same-color mana aggregates to one color pill and lists distinct buckets", () => {
  const summary = buildSeatManaPoolSummary(
    "B",
    { G: 4, R: 1 },
    [
      { color: "G", amount: 1, retention: "indefinite", snow: true },
      {
        color: "G",
        amount: 1,
        retention: "end_of_turn",
        restriction_label: "Dragon creature spells only",
        treasure: true,
      },
      {
        color: "G",
        amount: 1,
        retention: "step",
        restriction_label: "Creature spells or battlefield abilities only",
      },
      { color: "G", amount: 1, retention: "step" },
    ],
  );
  assert.ok(summary);
  assert.equal(summary.colors.length, 2);

  const red = summary.colors.find((c) => c.color === "R")!;
  assert.equal(red.amount, 1);
  assert.equal(red.needsIndicator, false);
  assert.equal(red.hasRestriction, false);
  assert.equal(red.hasNonStepRetention, false);

  const green = summary.colors.find((c) => c.color === "G")!;
  assert.equal(green.amount, 4);
  assert.equal(green.needsIndicator, true);
  assert.equal(green.hasRestriction, true);
  assert.equal(green.hasNonStepRetention, true);
  assert.equal(green.maxRetention, "indefinite");
  assert.equal(green.buckets.length, 4);
  assert.deepEqual(
    green.buckets.map((b) => ({
      amount: b.amount,
      restrictionLabel: b.restrictionLabel,
      retention: b.retention,
      retentionLabel: b.retentionLabel,
      snow: b.snow,
      treasure: b.treasure,
    })),
    [
      {
        amount: 1,
        restrictionLabel: null,
        retention: "step",
        retentionLabel: "this step",
        snow: false,
        treasure: false,
      },
      {
        amount: 1,
        restrictionLabel: "Creature spells or battlefield abilities only",
        retention: "step",
        retentionLabel: "this step",
        snow: false,
        treasure: false,
      },
      {
        amount: 1,
        restrictionLabel: "Dragon creature spells only",
        retention: "end_of_turn",
        retentionLabel: "until end of turn",
        snow: false,
        treasure: true,
      },
      {
        amount: 1,
        restrictionLabel: null,
        retention: "indefinite",
        retentionLabel: "persists across turns",
        snow: true,
        treasure: false,
      },
    ],
  );
  assert.match(green.ariaLabel, /^4 green mana:/);
  assert.match(green.ariaLabel, /Creature spells or battlefield abilities only, this step/);
  assert.match(green.ariaLabel, /Dragon creature spells only, treasure, until end of turn/);
  assert.match(green.ariaLabel, /unrestricted, snow, persists across turns/);
});

test("identical detail buckets merge their amounts and partial detail synthesizes step remainder", () => {
  const summary = buildSeatManaPoolSummary(
    "A",
    { U: 5 },
    [
      { color: "U", amount: 1, retention: "end_of_combat" },
      { color: "U", amount: 2, retention: "end_of_combat" },
    ],
  );
  assert.ok(summary);
  assert.equal(summary.colors.length, 1);
  const blue = summary.colors[0];
  assert.equal(blue.amount, 5);
  assert.equal(blue.needsIndicator, true);
  assert.equal(blue.hasRestriction, false);
  assert.equal(blue.hasNonStepRetention, true);
  assert.equal(blue.maxRetention, "end_of_combat");
  assert.deepEqual(
    blue.buckets.map((b) => [b.amount, b.retention, b.retentionLabel, b.restrictionLabel]),
    [
      [2, "step", "this step", null],
      [3, "end_of_combat", "until end of combat", null],
    ],
  );
});

test("indicator activates only for restricted mana or non-step persistence", () => {
  const snowOnly = buildSeatManaPoolSummary("A", { B: 1 }, [
    { color: "B", amount: 1, retention: "step", snow: true },
  ]);
  assert.ok(snowOnly);
  assert.equal(snowOnly.hasIndicator, false);
  assert.equal(snowOnly.colors[0].needsIndicator, false);
  assert.match(snowOnly.colors[0].ariaLabel, /snow/);

  const restrictedOnly = buildSeatManaPoolSummary("A", { B: 1 }, [
    { color: "B", amount: 1, retention: "step", restriction_label: "Artifact spells only" },
  ]);
  assert.ok(restrictedOnly);
  assert.equal(restrictedOnly.hasIndicator, true);
  assert.equal(restrictedOnly.colors[0].hasRestriction, true);
  assert.equal(restrictedOnly.colors[0].hasNonStepRetention, false);
});

test("restriction labels sanitize raw wire prefixes and delimiters", () => {
  assert.equal(sanitizePublicRestrictionLabel(undefined), null);
  assert.equal(sanitizePublicRestrictionLabel("   "), null);
  assert.equal(sanitizePublicRestrictionLabel("Dragon creature spells only"), "Dragon creature spells only");
  assert.equal(sanitizePublicRestrictionLabel("mana-spend-rule-v2|chosen_creature|dragon"), "Restricted mana");
  assert.equal(sanitizePublicRestrictionLabel("mana-cast-commander-scry-v1|[\"A\",\"o\",\"l\"]"), "Restricted mana");
  assert.equal(sanitizePublicRestrictionLabel("contains {braces}"), "Restricted mana");
  assert.equal(sanitizePublicRestrictionLabel("source_ref=sr-1"), "Restricted mana");
});
