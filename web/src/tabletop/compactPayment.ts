import { activeFields, activeVariants, list, record, type ChoiceValues } from "../choices.ts";
import type { LegalAction } from "../generated/protocol.ts";
import { manaCostOptionLabels } from "../tablePresentation.ts";

// A fixed-price second face keeps its explicit payment confirmation.
export function isFacePayment(action: LegalAction) {
  if (action.action !== "cast" || typeof action.face !== "string" || !action.form || action.form.fields.length)
    return false;
  const prices = Array.isArray(action.cost_options) ? action.cost_options : [];
  const cost = record(prices[0]);
  const variants = list(action.form.variants?.options);
  return (
    prices.length === 1 &&
    cost.kind === "alternate" &&
    Boolean(cost.requirements) &&
    Object.keys(cost).every((key) => ["requirements", "kind", "id", "label"].includes(key)) &&
    variants.length <= 1 &&
    !list(record(variants[0]).fields).length
  );
}
// Use a small dock for simple prices and confirmed alternative faces.
// A single alternative that needs targets, X, or an extra cost uses the full form.
export function isCompactPayment(action: LegalAction | undefined, values: ChoiceValues) {
  if (action?.action !== "cast" || action.form?.v !== 1) return false;
  const form = action.form;
  const variants = activeVariants(form, values);
  const field = String(variants.field || "cost_option");
  const options = list(variants.options);
  if (options.length <= 1) {
    const fields = activeFields(form, values);
    return fields.length === 1 && fields[0].name === "x" && fields[0].control === "integer";
  }
  if (options.length > 4) return false;
  const prices = manaCostOptionLabels(action);
  return options.every((raw) => {
    const key = record(raw).value;
    return (
      typeof key === "string" &&
      Object.hasOwn(prices, key) &&
      activeFields(form, { ...values, [field]: key }).length === 0
    );
  });
}
