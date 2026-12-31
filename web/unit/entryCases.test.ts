import test from "node:test";
import assert from "node:assert/strict";
import { entryCases } from "../src/tabletop/dev/entryCases.ts";
import { arrivalStyles, entries, styleLanding } from "../src/tabletop/arrivalAppearance.ts";
import { landingFor } from "../src/tabletop/motion/landingWeight.ts";

test("entry examples cover the available presets and compare the same legend in both roles", () => {
  assert.equal(new Set(entryCases.map(row => row.id)).size, entryCases.length);
  assert.deepEqual(new Set(entryCases.map(row => row.arrival)), new Set(arrivalStyles));
  const natural = entryCases.filter(row => row.group === "Card colors" || row.key.startsWith("mix-"));
  for (const row of entryCases.filter(row => row.commander)) {
    assert.ok(natural.some(baseline => baseline.card === row.card && !baseline.commander));
  }
  assert.ok(entryCases.filter(row => row.group === "Entry styles").every(row => row.card === "Grizzly Bears"));
});

test("mana weight increases through ten, commander weight stays fixed and appearance preserves both", () => {
  const weight = entryCases.filter(row => row.group === "Mana value").map(({ key }) => Number(key.slice(5)));
  const land = (mv: number, cmd = false) =>
    landingFor({ definitions: {} } as Parameters<typeof landingFor>[0], { id: "card", n: "Legend", mv, colors: ["G"], cmd }, false);
  assert.deepEqual(weight, [0, 1, 3, 5, 7, 10, 12]);
  for (const [index, mv] of weight.entries()) {
    if (index && mv <= 10) assert.ok(land(mv).shake > land(weight[index - 1]).shake);
    assert.equal(land(mv, true).shake, land(0, true).shake);
    for (const style of arrivalStyles) {
      const original = land(mv);
      const changed = styleLanding(original, style);
      assert.equal(changed.shake, original.shake);
      assert.equal(changed.power, original.power);
      assert.deepEqual(changed.mana, style === "neutral" ? ["G"] : entries[style].mana);
    }
  }
  assert.equal(land(10).shake, land(12).shake);
  assert.equal(land(10).power, land(12).power);
});
