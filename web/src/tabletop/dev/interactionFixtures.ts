import type { ChoiceForm, Decision, JsonValue } from "../../generated/protocol";
import { readOutcomes, type Outcome } from "../../outcomes";
import type { ProjectedView } from "../../protocol";
import { faces } from "./fixtures";

export const fixtures = {
  confirm: "Optional payment", reference: "Single reference", references: "Multiple references",
  order: "Ordered references", mana: "Mana output", storage: "Variable mana output", pool: "Mana pool", combat: "Combat damage",
  targets: "Target selection", modes: "Repeated modes", scry: "Private piles",
  allocation: "Damage allocation", copies: "Copy targets", retarget: "Copy target groups", number: "Large integer", options: "Scalar options",
  objects: "Object decisions", quantities: "Counter distribution", assignments: "Unique assignments",
  vote: "Public vote", secret: "Secret numbers", dice: "Dice", coin: "Coin flip",
};
export type Fixture = keyof typeof fixtures;
export const phases = ["Normal", "Empty", "Overflow", "Rejected", "Reconnect", "Waiting", "Completed"] as const;
export type Phase = typeof phases[number];
export const exactNumber = "9007199254740993";
const group = (refs: string[]) => ({ id: "target", min: 2, max: 2, legal_refs: refs });

function request(id: Fixture, cards: { id: string; n: string }[]): Decision {
  function issue(operation: string, prompt: string, fields: ChoiceForm["fields"], ctx: Record<string, JsonValue> = {}): Decision {
    return {
      id: "fixture-" + id, actor: id === "vote" ? "B" : "A", kind: "semantic.choice",
      cap: "local-preview", allow: ["choose"], sim: id === "secret" ? 1 : 0,
      ctx: { operation, prompt, ...ctx },
      legal_actions: [{ id: "choose", action: "choose", form: { v: 1, submit_label: "Confirm", fields } }],
    };
  }
  const copyCount = cards.length > 3 ? cards.length : 1;
  const targets = { name: "targets", control: "targets", label: "Targets", required: true };
  switch (id) {
    case "confirm":
      return issue("offer_optional_mana_payment", "Pay the offered cost?", [{
        name: "pay", control: "boolean", label: "Payment", required: true, legal_values: [true, false],
      }]);
    case "reference":
      return issue("choose_own_graveyard_return", "Choose a graveyard card or decline.", [{
        name: "card", control: "ref", label: "Graveyard", required: false,
        options: cards.map(({ id, n }) => ({ value: id, label: n })),
      }]);
    case "references":
      return issue("choose_objects", "Choose up to two permanents.", [{
        name: "objects", control: "refs", label: "Permanents", minimum: 0, maximum: 2, distinct: true,
        options: cards.map(({ id, n }) => ({ value: id, label: n })),
      }]);
    case "order":
      return issue("order", "Order cards from top to bottom.", [{
        name: "cards", control: "refs", label: "Library order", minimum: cards.length,
        maximum: cards.length, distinct: true, ordered: true, order: "top_to_bottom", required: true,
        options: cards.map(({ id, n }) => ({ value: id, label: n })),
      }]);
    case "mana":
      return issue("choose_mana", "Choose how to produce three mana.", [{
        name: "mana", control: "mana_modes", required: true, label: "Mana to add",
        allowed_colors: ["W", "U", "B", "R", "G"], total: 3, single_color: false,
      }]);
    case "storage":
      return issue("variable_mana", "Announce X and split the mana.", [
        { name: "x", control: "integer", required: true, label: "X", minimum: 0, maximum: 3 },
        { name: "mana_output", control: "mana_modes", required: true, label: "Mana to add",
          allowed_colors: ["R", "G"], count_parameter: "x", default: {}, single_color: false },
      ]);
    case "pool":
      return issue("offer_optional_mana_payment", "Choose the mana lots to spend.", [{
        name: "mana_pool_payment", control: "mana_pool_payment", required: false, label: "Mana pool",
        rows: cards.map(({ id }, i) => ({ id: "lot-" + id, color: i % 2 ? "G" : "U", maximum: 2,
          label: (i % 2 ? "G" : "U") + " · Source " + (i + 1) })),
      }]);
    case "combat": {
      const decision = issue("damage", "Assign combat damage.", [{
        name: "assignments", control: "damage_assignments", required: true, label: "Combat damage",
        combat: { damage_sources: Object.fromEntries(cards.slice(0, cards.length > 3 ? cards.length : 1)
          .map(({ id }) => [id, { power: 5, targets: ["B", "C"] }])) },
      }]);
      decision.kind = "combat.damage";
      decision.legal_actions[0].id = decision.legal_actions[0].action = "assign_damage";
      decision.allow = ["assign_damage"];
      return decision;
    }
    case "scry":
      return issue("scry", "Scry " + cards.length, [{
        name: "cards", control: "ordered_partition", required: true, label: "Cards",
        options: cards.map(({ id, n }) => ({ value: id, label: n })),
        partitions: {
          top: { label: "Top of library", order: "top_to_bottom" },
          bottom: { label: "Bottom of library", order: "bottom_to_top" },
        },
      }], { preview_cards: cards });
    case "modes": {
      const legal_modes = ["mode_1", "mode_1_repeat_2", "mode_2", "mode_2_repeat_2"];
      return issue("choose_modes", "Choose two modes. You may repeat a mode.", [{
        ...targets, label: "Modes", schema: {
          mode_count: 2, min_modes: 2, max_modes: 2, legal_modes,
          mode_labels: { mode_1: "Draw", mode_1_repeat_2: "Draw again", mode_2: "Scry", mode_2_repeat_2: "Scry again" },
          mode_schemas: Object.fromEntries(legal_modes.map(mode => [mode, { groups: [] }])),
        },
      }]);
    }
    case "allocation":
      return issue("divide_damage", "Divide damage between two players.", [
        { name: "x", control: "integer", label: "X", minimum: 4, maximum: 7, required: true },
        { ...targets, schema: {
          groups: [{ ...group(["B", "D"]), categories: ["player"] }],
          damage_allocation: { schema_version: 2, amount: { kind: "x", increment: 0, double_from: null } },
        } },
      ]);
    case "objects":
      return issue("choose_permanent_actions", "Choose the fate of at least two permanents.", [{
        name: "choices", label: "Permanent actions", control: "object_map", required: true, minimum: 2,
        keys: cards.map(card => card.id),
        options: [{ value: "keep", label: "Keep" }, { value: "sacrifice", label: "Sacrifice" }],
      }]);
    case "quantities":
      return issue("pay_counter_cost", "Remove exactly three counters.", [{
        name: "counters", label: "Remove counters", control: "quantity_map", required: true,
        minimum_each: 1, maximum_each: 2, exact_total: 3,
        options: cards.map(card => ({ value: card.id, label: card.n })),
      }]);
    case "assignments":
      return issue("assign_objects", "Assign a different helper to each selected creature.", [{
        name: "helpers", label: "Helpers", control: "assignment_map", required: false,
        allow_none: true, distinct_options: true, rows: cards.map(({ id, n }) => ({
          value: id, label: n, options: [{ value: "B1", label: "Scout" }, { value: "B2", label: "Guide" }],
        })),
      }]);
    case "retarget":
      return issue("choose_copy_targets", "Choose two targets for the copy.", [{
        name: "copy_targets", control: "copy_targets", label: "Targets for copy", required: true,
        copy_count: 1, copies: [{ target_schema: {
          groups: [{ ...group(cards.map(card => card.id)), distinct: true }],
        } }],
      }]);
    case "copies":
      return issue("choose_copy_targets", cards.length > 3 ? "Review targets for each copy." : "Choose new targets for the copy.", [{
        name: "copy_targets", control: "copy_targets", label: "Targets for copy", required: true,
        copy_count: copyCount, may_retain_each_default: true,
        copies: Array.from({ length: copyCount }, () => ({
          default_targets: ["A17", "A18"], default_target_groups: { target: ["A17", "A18"] },
          target_schema: { groups: [group(["A17", "A19"])] },
        })),
      }]);
    case "vote":
      return issue("public_planar_vote", "Vote for planeswalk or chaos.", [{
        name: "choice", label: "Vote", control: "select", required: true,
        options: [{ value: "planeswalk", label: "Planeswalk" }, { value: "chaos", label: "Chaos" }],
      }], { choices: [{ player: "A", choice: "chaos" }] });
    case "secret":
      return issue("secret_number_extremes", "Secretly choose a whole number 0 or greater.", [
        { name: "number", label: "Number", control: "text", required: true },
      ]);
    case "options":
      return issue("choose_option", "Choose one option.", [{
        name: "option", label: "Inscription", control: "select", required: true,
        options: cards.length > 3 ? Array.from({ length: 1024 }, (_, index) => ({
          value: "rune:" + (index + 1), label: "Rune " + (index + 1),
        })) : [{ value: "2", label: "Second mark" }, { value: 2, label: "Two charges" },
          { value: "skip", label: "Skip" }],
      }]);
    case "number":
      return issue("choose_number", "Choose a number.", [
        { name: "number", label: "Quantity", control: "integer", required: true, minimum: 0, maximum: 1000000000 },
      ]);
    default:
      return issue("choose_targets", "Choose up to two targets.", [{
        ...targets, schema: { groups: [{ ...group(cards.map(card => card.id)), min: 0, distinct: true }] },
      }]);
  }
}

// Independent synthetic snapshots. A submitted answer never determines a result.
export const adjustable = new Set<Fixture>([
  "references", "reference", "order", "pool", "combat", "targets", "objects", "quantities", "assignments", "dice",
]);
export const sizes = [1, 7, 8, 9, 65, 500, 2000] as const;
export function projectFixture(id: Fixture, phase: Phase, spectator: boolean, size: typeof sizes[number] = 65) {
  const completed = phase === "Completed" || id === "dice" || id === "coin";
  const count = phase === "Overflow" ? (adjustable.has(id) ? size : 65) : phase === "Completed" ? 1 : 3;
  const cards = Array.from({ length: count }, (_, i) => ({
    id: "A" + (17 + i), n: faces[(i + 7) % faces.length].name,
  }));
  const decision = completed || spectator || phase === "Waiting" || phase === "Empty" ? null : request(id, cards);
  const view: ProjectedView = {
    principal: spectator ? "spectator" : "pilot:" + (id === "vote" ? "B" : "A"),
    state: { players: { A: {}, B: {}, C: {}, D: {} } }, definitions: {}, decision,
    viewHash: "local", viewRevision: 8, packetNumber: 1, events: [],
  };
  const results: Outcome[] = [];
  if (completed && phase !== "Empty" && phase !== "Waiting") {
    const base = { event_id: phase === "Reconnect" ? 2 : 1, revision: 8, group: "sample", actor: "A", stage: "committed", audience: "public" } as const;
    if (id === "dice") {
      results.push(phase === "Completed"
        ? { ...base, kind: "die", sides: 20, natural: 20, modifier: 3, effective: 23, payment: { delta: 1, life_paid: 1 } }
        : { ...base, kind: "die", sides: 20, effective: 22 });
      for (let i = 1; i < count; i++) {
        const natural = (i * 7) % 20 + 1;
        results.push({ ...base, event_id: i + base.event_id, kind: "die", sides: 20, natural, effective: i === 1 ? natural - 2 : natural, ...(i === 1 ? { modifier: -2 } : {}) });
      }
      if (phase === "Reconnect") {
        results.unshift({ ...base, kind: "coin", event_id: 1, group: "prior", won: true });
        results.push(results[2]);
      }
    }
    if (id === "coin") results.push({ ...base, kind: "coin", won: true });
    if (id === "vote") results.push({ ...base, kind: "public_vote", ballots: [["A", "chaos"], ["B", "planeswalk"],
      ["C", "planeswalk"], ["D", "chaos"]], tally: { chaos: 2, planeswalk: 2 }, outcome: "chaos" });
    if (id === "secret") results.push({ ...base, kind: "secret_numbers", choices: [["A", "0"], ["B", exactNumber], ["C", "3"], ["D", "0"]] });
  }
  const rows = results.map(result => ({ id: result.event_id, result_v1: result }));
  const labels = new Map(cards.map(card => [card.id, card.n]));
  return { view, results: readOutcomes(rows), labelFor: (ref: string) => /^[A-D]$/.test(ref) ? "Seat " + ref : labels.get(ref) ?? ref };
}
