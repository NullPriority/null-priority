import type { LegalAction } from "../generated/protocol";
import { isJsonRecord } from "../jsonRecord.ts";
import { activeFields, list, record, type ChoiceValues } from "./fields.ts";
import { forcedModalChoices, initialChoices } from "./defaults.ts";
import { prepareChoicesForSubmission } from "./validate.ts";

function ordinaryCost(action: LegalAction): boolean {
  const variants = action.form?.variants;
  if (!variants) return action.cost_options === undefined;
  const options = list(variants.options);
  const normal = record(options[0]);
  if (variants.field !== "cost_option" || variants.when !== undefined || variants.required === true
    || (variants.default !== undefined && variants.default !== "normal") || options.length !== 1
    || normal.value !== "normal" || normal.available === false || !Array.isArray(normal.fields)) return false;
  if (!Array.isArray(action.cost_options) || action.cost_options.length !== 1) return false;
  const cost = record(action.cost_options[0]);
  return cost.id === "normal" && cost.available !== false && !cost.additional_life && !cost.snow && cost.target_costs === undefined;
}

function fixedActivation(action: LegalAction, manualMana: boolean): boolean {
  if (action.cost_options !== undefined || action.form?.variants !== undefined) return false;
  const cost = action.cost_summary;
  if (cost === undefined) return true;
  if (!isJsonRecord(cost)) return false;
  return Object.entries(cost).every(([key, value]) => {
    if (key === "tap" || key === "sac_self") return value === 1 || value === true;
    if (key === "loyalty") return Number.isSafeInteger(value);
    return key === "m" && !manualMana && isJsonRecord(value)
      && Object.entries(value).every(([symbol, amount]) => /^(GENERIC|[WUBRGC])$/.test(symbol)
        && typeof amount === "number" && Number.isSafeInteger(amount) && amount >= 0);
  });
}

/** Only a player choosing this exact offer can take this shortcut. */
export function quickActionChoices(
  action: LegalAction, manualMana: boolean, inlineAbility: boolean,
): ChoiceValues | undefined {
  const form = action.form;
  if ((action.auto_pay !== undefined && action.auto_pay !== true) || action.target_costs !== undefined) return;
  if (action.action === "cast") {
    if (manualMana || !form || !ordinaryCost(action)) return;
  } else if (action.action === "activate") {
    if (!inlineAbility || !fixedActivation(action, manualMana)) return;
    if (!form) return action.target_schema === undefined && action.choice_schema === undefined ? {} : undefined;
  } else return;

  if (form.v !== 1) return;
  const values = initialChoices(form);
  const fields = activeFields(form, values);
  if (fields.length !== 1 || values.modes !== undefined) return;
  const field = fields[0];
  if (field.name !== "targets" || field.control !== "targets" || field.required !== true || field.available === false) return;
  const schema = record(field.schema);
  const groups = list(schema.groups);
  const group = record(groups[0]);
  const refs = list(group.legal_refs);
  if (groups.length !== 1 || group.min !== 1 || group.max !== 1 || refs.length !== 1
    || [schema.count, schema.min, schema.max].some(count => count !== undefined && count !== 1)
    || (schema.legal_refs !== undefined && (list(schema.legal_refs).length !== 1 || list(schema.legal_refs)[0] !== refs[0]))) return;
  // Reuse the static target proof without letting it fill in any other field.
  // The complete original form still validates and serializes the cost branch.
  const forced = forcedModalChoices({ v: form.v, fields: [field], submit_label: form.submit_label });
  if (!forced || forced.modes !== undefined) return;
  return prepareChoicesForSubmission(form, { ...values, ...forced }).choices;
}
