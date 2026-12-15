import { list, record, type ChoiceField, type ChoiceValues } from "../../choices";
import type { ChoiceForm, Decision, JsonValue, LegalAction } from "../../generated/protocol";

type ChoiceIdentity = Pick<Decision, "kind" | "ctx">;

export function usesCardChoiceGrid(field: ChoiceField, decision: ChoiceIdentity | null | undefined, meridian: boolean) {
  const name = field.name;
  const selectsCard = ["ref", "select", "refs"].includes(String(field.control));
  if (!selectsCard) return false;
  if (meridian && field.control === "refs" && name === "objects" && decision?.ctx.operation === "choose_untap_lands") return true;
  if (decision?.kind === "state.legend" && name === "card") return true;
  if (name === "search_card" || name === "search_cards") return true;
  const choosingHandCards = decision?.kind === "mulligan.bottom" || decision?.kind === "cleanup.discard";
  return field.control === "refs" && (name === "cost_cards" || (choosingHandCards && name === "cards"));
}

export function contextualCardChoiceShape(action: LegalAction, decision: ChoiceIdentity | null | undefined) {
  if (!action.form || !action.form.fields.some(field => usesCardChoiceGrid(field, decision, true))) return action;
  // Keep the choice open through candidate grants and revocations. A new form
  // version, field, cost or other instruction still starts a new choice.
  const fields = action.form.fields.map(field => {
    if (!usesCardChoiceGrid(field, decision, true)) return field;
    const { options: _, legal_refs: __, ...shape } = field;
    return shape;
  });
  return { ...action, form: { ...action.form, fields } };
}

export function retainAvailableCardChoices(
  form: ChoiceForm, decision: ChoiceIdentity, values: ChoiceValues,
): ChoiceValues {
  let retained = values;
  for (const field of form.fields) {
    if (!usesCardChoiceGrid(field, decision, true)) continue;
    const name = String(field.name);
    const selected = values[name];
    if (selected === undefined || selected === "") continue;
    const available = new Set(list(field.options).map(record).filter(option => option.available !== false).map(option => option.value));
    const legal = Array.isArray(field.legal_refs) ? new Set(field.legal_refs) : null;
    const allowed = (value: JsonValue) => typeof value === "string" && available.has(value) && (!legal || legal.has(value));
    if (Array.isArray(selected)) {
      const remaining = selected.filter(allowed);
      if (remaining.length !== selected.length) retained = { ...retained, [name]: remaining };
    } else if (!allowed(selected)) {
      retained = { ...retained, [name]: "" };
    }
  }
  return retained;
}
