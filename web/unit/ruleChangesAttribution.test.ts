import assert from "node:assert/strict";
import test from "node:test";
import {
  EXTERNAL_RULE_OPERATIONS,
  durationLabel,
  externalRuleChanges,
  publicSource,
  ruleLines,
  sourceHighlight,
} from "../src/table/inspection/ruleChanges.ts";

test("externalRuleChanges separates restriction/requirement/tax/prevention from layer edits", () => {
  const display = {
    changes: [
      { operation: "add_ability", value: "Flying", source: "Helm", source_ref: "A2" },
      { operation: "requirement", value: "Must attack if able", source: "War's Toll", source_ref: "A1", category: "combat", duration: "while_source_present" },
      { operation: "restriction", value: "Can't block", category: "combat", duration: "until_end_of_turn" },
      { operation: "tax", value: "Pay {2} to attack A", source: "Ghostly Prison", source_ref: "A3" },
      { operation: "prevention", value: "Prevent all combat damage", source: "Fog", source_ref: "A4" },
      { operation: "requirement", value: "   " },
    ],
  };
  assert.ok(EXTERNAL_RULE_OPERATIONS.has("requirement"));
  assert.ok(EXTERNAL_RULE_OPERATIONS.has("restriction"));
  assert.ok(EXTERNAL_RULE_OPERATIONS.has("tax"));
  assert.ok(EXTERNAL_RULE_OPERATIONS.has("prevention"));
  const modifiers = externalRuleChanges(display);
  assert.deepEqual(
    modifiers.map(row => [row.operation, row.value, row.source ?? null]),
    [
      ["requirement", "Must attack if able", "War's Toll"],
      ["restriction", "Can't block", null],
      ["tax", "Pay {2} to attack A", "Ghostly Prison"],
      ["prevention", "Prevent all combat damage", "Fog"],
    ],
  );
});

test("ruleLines ignores external restriction/requirement entries so oracle text is not marked overridden", () => {
  const display = {
    text_mode: "override",
    text: "Trample",
    changes: [
      { operation: "requirement", value: "Must attack if able", source: "War's Toll", source_ref: "A1" },
    ],
  };
  const lines = ruleLines(display, "Trample", "Trample", ["Trample"]);
  assert.equal(lines.length, 1);
  assert.equal(lines[0].text, "Trample");
  assert.equal(lines[0].change, undefined);
});

test("sourceHighlight finds exact matching rule line for external attribution", () => {
  const warsTollLines = [
    "Whenever an opponent taps a land for mana, tap all lands that player controls.",
    "If a creature an opponent controls attacks, all creatures that opponent controls attack if able.",
  ];
  assert.equal(
    sourceHighlight(
      { operation: "requirement", value: "Must attack if able", match: "attack if able" },
      warsTollLines,
    ),
    warsTollLines[1],
  );
  assert.equal(
    sourceHighlight(
      { operation: "requirement", value: "Must attack if able" },
      warsTollLines,
    ),
    warsTollLines[1],
  );

  const arrestLines = [
    "Enchant creature",
    "Enchanted creature can't attack or block, and its activated abilities can't be activated.",
  ];
  assert.equal(
    sourceHighlight(
      { operation: "restriction", value: "Can't attack or block" },
      arrestLines,
    ),
    arrestLines[1],
  );

  const prisonLines = [
    "Creatures can't attack you unless their controller pays {2} for each creature they control that's attacking you.",
  ];
  assert.equal(
    sourceHighlight(
      { operation: "tax", value: "Pay {2} to attack A" },
      prisonLines,
    ),
    prisonLines[0],
  );
});

test("publicSource refuses hidden, face-down, or mismatched sources", () => {
  const view = {
    definitions: {},
    tokenArt: {},
    state: {
      players: {
        A: {
          bf: [
            { id: "A1", n: "War's Toll" },
            { id: "A2", n: "Secret", fd: 1 },
            { id: "A3", n: "?" },
          ],
          gy: [],
          ex: [],
          cmd: [],
        },
      },
    },
  };
  assert.equal(publicSource({ source: "War's Toll", source_ref: "A1" }, view)?.n, "War's Toll");
  assert.equal(publicSource({ source: "War's Toll", source_ref: "A1" }, view)?.sourceSeat, "A");
  assert.equal(publicSource({ source: "War's Toll", source_ref: "A1" }, view)?.sourceZone, "bf");
  assert.equal(publicSource({ source: "Secret", source_ref: "A2" }, view), undefined);
  assert.equal(publicSource({ source: "?", source_ref: "A3" }, view), undefined);
  assert.equal(publicSource({ source: "Different", source_ref: "A1" }, view), undefined);
  assert.equal(publicSource({ operation: "restriction", value: "Can't block" }, view), undefined);
});

test("publicSource resolves public non-permanent graveyard/exile sources with zone metadata and highlights", () => {
  const view = {
    definitions: {
      "c1346677": { n: "Panic Attack", t: "Sorcery", m: "{2}{R}", o: "Up to three target creatures can't block this turn." },
      "27e9db49": { n: "Fog", t: "Instant", m: "{G}", o: "Prevent all combat damage that would be dealt this turn." },
    },
    tokenArt: {},
    state: {
      players: {
        A: {
          bf: [],
          gy: [{ id: "A5", cid: "c1346677", n: "Panic Attack" }],
          ex: [{ id: "A6", cid: "27e9db49", n: "Fog" }],
          cmd: [],
        },
      },
    },
  };
  const panic = publicSource({ source: "Panic Attack", source_ref: "A5" }, view);
  assert.equal(panic?.sourceSeat, "A");
  assert.equal(panic?.sourceZone, "gy");
  assert.equal(
    sourceHighlight({ operation: "restriction", value: "Can't block", match: "can't block" }, [String(panic?.o ?? "")]),
    "Up to three target creatures can't block this turn.",
  );
  const fog = publicSource({ source: "Fog", source_ref: "A6" }, view);
  assert.equal(fog?.sourceSeat, "A");
  assert.equal(fog?.sourceZone, "ex");
  assert.equal(
    sourceHighlight({ operation: "prevention", value: "Prevent all combat damage", match: "prevent" }, [String(fog?.o ?? "")]),
    "Prevent all combat damage that would be dealt this turn.",
  );
});

test("durationLabel maps engine durations to concise readable text", () => {
  assert.equal(durationLabel("until_end_of_turn"), "until end of turn");
  assert.equal(durationLabel("until_next_turn"), "until next turn");
  assert.equal(durationLabel("until_unattached"), "while attached");
  assert.equal(durationLabel("while_source_present"), "");
  assert.equal(durationLabel(undefined), "");
});
