import { test } from "node:test";
import assert from "node:assert/strict";
import { assessBracket, bracketNames } from "../src/commanderBracket.ts";
import policy from "../../server/commander-brackets.json" with { type: "json" };

const card = (name: string) => ({board:"mainboard" as const,name,quantity:1});
const scan = (...names: string[]) => assessBracket(names.map(card));
const ordinary = ["Entomb", "Mana Drain", "Demonic Tutor", "Griselbrand", "Displacer Kitten", "Sylvan Primordial", "Rhystic Study"];
const fast = ["Mox Opal", "Mox Amber", "Gemstone Caverns", "Gaea’s Cradle"];

test("December 14, 2026 list uses only designated permanent fast mana", () => {
  assert.equal(new Set(Object.values(policy.gameChangers).flat()).size, 59);
  assert.equal(policy.gameChangers["Permanent Fast Mana"].length, 12);
  assert.equal(bracketNames[5], "Unlimited");
  assert.equal(scan("Sol Ring", "Biorhythm", "Panoptic Mirror", "Coalition Victory", "Consecrated Sphinx").total, 0);
  assert.equal(scan("Mana Drain", "Jeska's Will", "Smothering Tithe").fastCount, 0);
  assert.equal(scan(" Tergrid, God of Fright // Tergrid’s Lantern ").total, 1);
});

test("both caps include their boundary and fast mana counts once", () => {
  assert.equal(scan(...ordinary.slice(0,3)).minimum, 3);
  assert.equal(scan(...ordinary.slice(0,4)).minimum, 4);
  assert.equal(scan(...ordinary.slice(0,6)).minimum, 4);
  assert.equal(scan(...ordinary).minimum, 5);
  assert.equal(scan("Mana Vault").minimum, 4);
  const six = scan(...fast.slice(0,3), ...ordinary.slice(0,3));
  assert.deepEqual([six.total,six.fastCount,six.minimum], [6,3,4]);
  assert.equal(scan(...fast).minimum, 5);
});

test("includes commanders and counts copies, excludes accessories", () => {
  const deck = assessBracket([{...card("Griselbrand"),board:"commander"}, {...card("Swamp"),quantity:99},
    {...card("Mox Amber"),board:"maybeboard"}, {...card("Mana Vault"),board:"sideboard"},
    {...card("Sol Ring"),board:"tokens"}, {...card("Mox Opal"),quantity:0}]);
  assert.deepEqual([deck.partial,deck.total,deck.minimum], [false,1,3]);
  assert.equal(assessBracket([{...card("Entomb"),quantity:4}]).minimum, 4);
  assert.equal(scan("Griselbrand").partial,true);
});

test("review cues are separate from count limits, even for a late or conditional combo", () => {
  const oracle = scan("Thassa’s Oracle", "Tainted Pact");
  assert.deepEqual([oracle.minimum,oracle.review], [3,4]);
  assert.equal(scan("Time Warp").review, 1);
  assert.equal(scan("Time Warp", "Temporal Manipulation").review, 4);
  assert.equal(scan("Time Stretch").review, 4);
  assert.equal(scan("Time Warp", "Panoptic Mirror").review, 4);
  assert.equal(scan("Walking Ballista", "Heliod, Sun-Crowned").review, 4);
  assert.equal(scan("Underworld Breach", "Brain Freeze", "Lotus Petal").review, 1);
  assert.equal(scan("Blood Moon").review, 5);
  assert.equal(scan("Strip Mine").review, 1);
});
