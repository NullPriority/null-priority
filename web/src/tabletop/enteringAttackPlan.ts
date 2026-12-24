import type { Decision, JsonValue } from "../generated/protocol";

const operations = new Set([
  "choose_attacking_token_destinations", "choose_fixed_attacking_token_destinations",
  "choose_redoubled_stormsinger_destinations", "choose_myriad_token_destinations",
]);

function strings(values: JsonValue | undefined): values is string[] {
  return Array.isArray(values) && values.length > 0 && values.every(item => typeof item === "string" && item.length > 0)
    && new Set(values).size === values.length;
}

// Myriad asks which copies to create before issuing destinations. Only the
// explicit create/decline map belongs here. Legacy maps can include defenders.
export function myriadCopyPlan(decision: Decision | null | undefined) {
  if (decision?.kind !== "semantic.choice" || decision.ctx.operation !== "choose_myriad_token_destinations"
    || decision.legal_actions.length !== 1 || !strings(decision.ctx.opponents)) return;
  const action = decision.legal_actions[0];
  const form = action.form;
  if (!form || form.v !== 1 || form.variants || form.fields.length !== 1 || action.action !== "choose") return;
  const field = form.fields[0];
  if (field.control !== "object_map" || field.name !== "attacking" || !strings(field.keys)
    || field.minimum !== field.keys.length || !Array.isArray(field.options) || field.options.length !== 2) return;
  const values = field.options.flatMap(row => row && typeof row === "object" && !Array.isArray(row)
    && row.available !== false ? [row.value] : []);
  if (!values.includes("create") || !values.includes("decline")) return;
  const refs = decision.ctx.opponents;
  const slots = new Map(refs.map(seat => ["myriad:" + seat, seat]));
  if (slots.size !== field.keys.length || !field.keys.every(key => slots.has(key))) return;
  return { refs, action, form, choices(selected: readonly string[]) {
    return { attacking: Object.fromEntries(Array.from(slots, ([key, seat]) =>
      [key, selected.includes(seat) ? "create" : "decline"])) };
  } };
}

// These are issued response slots, not card identities. Some tokens already
// have fixed destinations, so an ordinal must never be used as a response key.
export function enteringAttackPlan(decision: Decision | null | undefined) {
  if (decision?.kind !== "semantic.choice" || decision.legal_actions.length !== 1
    || !operations.has(String(decision.ctx.operation))) return;
  const action = decision.legal_actions[0];
  const form = action.form;
  if (!form || form.v !== 1 || form.variants || form.fields.length !== 1 || action.action !== "choose") return;
  const field = form.fields[0];
  if (field.control !== "object_map" || field.name !== "attacking" || !strings(field.keys)
    || field.minimum !== field.keys.length || !Array.isArray(field.options)) return;
  const options = field.options.flatMap(row => row && typeof row === "object" && !Array.isArray(row)
    && row.available !== false ? [row.value] : []);
  if (!strings(options)) return;
  const allowed = new Set(options);
  const destinations = decision.ctx.destinations;
  const slots: { key: string; ref: string; targets: string[] }[] = [];
  for (const key of field.keys) {
    let targets = destinations;
    if (decision.ctx.operation === "choose_myriad_token_destinations") {
      const match = /^myriad:([^:]+):\d+$/.exec(key);
      if (!match || !destinations || typeof destinations !== "object" || Array.isArray(destinations)) return;
      targets = destinations[match[1]];
    }
    if (!strings(targets) || targets.some(target => !allowed.has(target))) return;
    slots.push({ key, ref: "pending-attack-" + slots.length, targets });
  }
  return { action, form, slots };
}
