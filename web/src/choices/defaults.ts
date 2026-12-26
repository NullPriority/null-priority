import type { ChoiceForm, JsonValue } from "../generated/protocol";
import {
  activeFields,
  activeVariants,
  copyTargetSlots,
  COUNTER_ALLOCATION_FIELD,
  DAMAGE_ALLOCATION_FIELD,
  list,
  MANA_POOL_PAYMENT_FIELD,
  orderedPartitionNames,
  quotedModes,
  record,
  resolveDependentField,
  retainTargetGroups,
  selectedTargetGroups,
  stringValue,
  type ChoiceField,
  type ChoiceValues,
} from "./fields.ts";
import { executableChoices, fieldErrors, validateChoices } from "./validate.ts";

function forcedRefs(
  options: JsonValue[],
  minimum: JsonValue | undefined,
  maximum: JsonValue | undefined,
  distinct: boolean,
  ordered: boolean,
): string[] | undefined {
  if (!options.every((value): value is string => typeof value === "string" && value.length > 0)
    || !options.length || minimum !== options.length || maximum !== options.length
    || new Set(options).size !== options.length || (options.length > 1 && (!distinct || ordered))) {
    return undefined;
  }
  return options;
}

function forcedRefField(field: ChoiceField): string[] | undefined {
  if (field.count_from !== undefined || field.options_from_map !== undefined || field.legal_refs_by_target !== undefined) {
    return undefined;
  }
  const options = list(field.options).map(record);
  if (options.some((option) => option.available === false)) return undefined;
  const refs = options.map((option) => option.value ?? null);
  if (field.legal_refs !== undefined && (
    !Array.isArray(field.legal_refs) || field.legal_refs.length !== refs.length
    || refs.some((value) => !list(field.legal_refs).includes(value))
  )) return undefined;
  return forcedRefs(refs, field.minimum, field.maximum, field.distinct === true, field.ordered === true);
}

const STATIC_TARGET_SCHEMA_KEYS = new Set([
  "groups", "legal_refs", "zones", "categories", "count", "min", "max",
  "types_any", "types_all", "types_none", "subtypes_any", "subtypes_none",
  "controller_relation", "owner_relation", "player_relation", "another", "source_exclusion",
  "distinct", "allow_reuse", "mode_count", "min_modes", "max_modes", "legal_modes", "mode_schemas",
]);
const STATIC_TARGET_GROUP_KEYS = new Set([
  "id", "label", "min", "max", "legal_refs", "distinct", "ordered", "zones", "categories",
  "allow_reuse", "different_from_groups",
]);

function forcedMode(field: ChoiceField): string | undefined {
  const schema = record(field.schema);
  const modes = list(schema.legal_modes);
  const mode = modes[0];
  return modes.length === 1 && typeof mode === "string" && mode.length > 0
    && schema.min_modes === 1 && schema.max_modes === 1
    && Object.hasOwn(record(schema.mode_schemas), mode) ? mode : undefined;
}

function forcedTargets(field: ChoiceField, mode: string | undefined): ChoiceValues | undefined {
  if (field.target_costs !== undefined) return undefined;
  const schema = record(field.schema);
  if (Object.keys(schema).some((key) => !STATIC_TARGET_SCHEMA_KEYS.has(key))) return undefined;
  if (!mode && ["mode_count", "legal_modes", "mode_schemas", "min_modes", "max_modes"].some((key) => Object.hasOwn(schema, key))) {
    return undefined;
  }
  const selectedSchema = mode ? record(record(schema.mode_schemas)[mode]) : schema;
  if (mode && Object.keys(selectedSchema).some((key) => key !== "groups")) return undefined;
  if (!Array.isArray(selectedSchema.groups) || (!mode && selectedSchema.groups.length === 0)) return undefined;
  const targets: ChoiceValues = {};
  for (const raw of selectedSchema.groups) {
    const group = record(raw);
    const { id, min, max, legal_refs, distinct, ordered, allow_reuse, different_from_groups } = group;
    if (Object.keys(group).some((key) => !STATIC_TARGET_GROUP_KEYS.has(key))
      || typeof id !== "string" || !id || Object.hasOwn(targets, id)
      || id === "__proto__" || (different_from_groups !== undefined
        && (!Array.isArray(different_from_groups) || different_from_groups.length > 0))) return undefined;
    const selected = forcedRefs(list(legal_refs), min, max, distinct === true && allow_reuse !== true, ordered === true);
    if (!selected) return undefined;
    targets[id] = selected;
  }
  return targets;
}

function forcedField(field: ChoiceField): JsonValue | undefined {
  if (field.required !== true) return undefined;
  if (field.control === "refs") return forcedRefField(field);
  if (field.control === "boolean") {
    const values = list(field.legal_values);
    return values.length === 1 && typeof values[0] === "boolean" ? values[0] : undefined;
  }
  if (field.control === "integer") {
    return typeof field.minimum === "number" && Number.isSafeInteger(field.minimum)
      && field.maximum === field.minimum ? field.minimum : undefined;
  }
  if (field.control !== "select" && field.control !== "ref") return undefined;
  const options = list(field.options).map(record);
  if (options.length !== 1 || options[0].available === false) return undefined;
  const value = options[0].value;
  if (typeof value === "string" && value.length > 0) return value;
  return field.control === "select" && typeof value === "number" && Number.isFinite(value) ? value : undefined;
}

/** A validated, uniquely forced response for an already-authorized mandatory modal. */
export function forcedModalChoices(form: ChoiceForm): ChoiceValues | undefined {
  if (form.v !== 1 || form.variants !== undefined || form.fields.length === 0) return undefined;
  const values: ChoiceValues = {};
  for (const field of form.fields) {
    const name = field.name;
    if (typeof name !== "string" || !name || name === "__proto__" || Object.hasOwn(values, name)
      || /(?:^|_)(?:pay|payment|cost|decline|concede)(?:_|$)/i.test(name)) return undefined;
    const targetField = field.control === "targets" && field.required === true;
    const mode = targetField ? forcedMode(field) : undefined;
    if (mode && Object.hasOwn(values, "modes")) return undefined;
    const value = targetField ? forcedTargets(field, mode) : forcedField(field);
    if (value === undefined || (typeof value === "string" && /^(?:accept|decline|skip|stop|concede|pay|none)$/i.test(value))) {
      return undefined;
    }
    values[name] = value;
    if (mode) values.modes = [mode];
  }
  return validateChoices(form, values).length === 0 ? executableChoices(form, values) : undefined;
}

export function initialModalChoices(form: ChoiceForm): ChoiceValues {
  const values = initialChoices(form);
  for (const field of activeFields(form, values)) {
    if (field.control !== "targets" || field.required !== true || field.default !== undefined) continue;
    const mode = forcedMode(field);
    if (mode && values.modes === undefined) values.modes = [mode];
    const targets = forcedTargets(field, mode);
    if (targets) values[stringValue(field.name)] = targets;
  }
  return values;
}

function initialField(field: ChoiceField): JsonValue | undefined {
  if (field.default !== undefined) return structuredClone(field.default);
  const control = stringValue(field.control);
  if (control === "boolean") {
    const legal = list(field.legal_values).filter(
      (candidate): candidate is boolean => typeof candidate === "boolean",
    );
    return legal.length ? legal[0] : false;
  }
  if (control === "integer") return Number(field.minimum ?? 0);
  if (control === "mana_modes") {
    return structuredClone(record(list(field.options)[0]).value ?? {});
  }
  if (control === "refs") {
    const forced = field.required === true ? forcedRefField(field) : undefined;
    if (forced?.length === 1 && fieldErrors(field, { [stringValue(field.name)]: forced }, []).length === 0) {
      return forced;
    }
    const options = list(field.options).map((option) => record(option).value ?? "");
    if (
      field.ordered
      && Number(field.minimum) === options.length
      && Number(field.maximum) === options.length
    ) return options;
    return [];
  }
  if (control === "ordered_partition") {
    const [primary, secondary] = orderedPartitionNames(field);
    const options = list(field.options).map((option) =>
      stringValue(record(option).value),
    );
    const primaryRule = record(record(field.partitions)[primary]);
    const secondaryRule = record(record(field.partitions)[secondary]);
    const primaryCount = Math.max(0, Math.min(
      options.length - Number(secondaryRule.minimum ?? 0),
      Number(primaryRule.maximum ?? options.length),
    ));
    return {
      [primary]: options.slice(0, primaryCount),
      [secondary]: options.slice(primaryCount),
    };
  }
  if (control === "copy_targets") {
    const copies = list(field.copies).map((copy) => field.may_retain_each_default
      ? copyTargetSlots(record(copy)).map((slot) => ({ retain: slot.index }))
      : structuredClone(record(copy).default_targets ?? []));
    return field.single_copy ? copies[0] ?? [] : copies;
  }
  if (control === "damage_assignments") {
    const sources = record(record(field.combat).damage_sources);
    return Object.entries(sources).flatMap(([source, raw]) => {
      const sourceData = record(raw);
      const target = list(sourceData.targets)[0];
      const power = Number(sourceData.power ?? 0);
      return target !== undefined && power > 0 ? [{ source, target, amount: power }] : [];
    });
  }
  if (["object_map", "quantity_map", "assignment_map", "targets"].includes(control)) return {};
  if (control === "select" && field.required) {
    return list(field.options).map(record).find(option => option.available !== false)?.value;
  }
  if (control === "ref" && field.required) {
    return record(list(field.options)[0]).value;
  }
  if (control === "text") return "";
  return undefined;
}

export function choicesWithDefaults(
  form: ChoiceForm,
  current: ChoiceValues,
): ChoiceValues {
  const values: ChoiceValues = structuredClone(current);
  delete values[DAMAGE_ALLOCATION_FIELD];
  delete values[COUNTER_ALLOCATION_FIELD];
  const variants = record(form.variants);
  if (list(variants.options).length && values[stringValue(variants.field || "cost_option")] === undefined) {
    const selector = stringValue(variants.field || "cost_option");
    values[selector] = variants.default ?? record(list(variants.options)[0]).value ?? "";
  }
  const fixed = quotedModes(form, values);
  if (fixed) values.modes = fixed;
  if (form.fields.some(field => field.by_replacement || field.options_by_event)) {
    for (const key of ["replacement_event", "replacement"]) {
      const selector = form.fields.find(field => field.name === key);
      if (!selector || values[key] !== undefined) continue;
      const first = initialField(resolveDependentField(selector, values));
      if (first !== undefined) values[key] = first;
    }
  }
  for (const field of activeFields(form, values)) {
    const name = stringValue(field.name);
    if (!name) continue;
    const initial = initialField(field);
    if (initial !== undefined) values[name] = initial;
  }
  return values;
}

export function initialChoices(form: ChoiceForm): ChoiceValues {
  return choicesWithDefaults(form, {});
}

export function restoreCastChoices(form: ChoiceForm, previous: ChoiceValues): ChoiceValues {
  const values = { ...previous };
  // Mana activation can change which mana in the pool is available to spend.
  delete values[MANA_POOL_PAYMENT_FIELD];
  const variants = activeVariants(form, values);
  const options = list(variants.options).map(record);
  const selector = stringValue(variants.field || "cost_option");
  if (options.length && !options.some((option) => option.value === values[selector])) {
    values[selector] = variants.default ?? options[0].value;
  }
  for (const field of activeFields(form, values)) {
    const name = stringValue(field.name);
    if (field.control === "refs" && Array.isArray(values[name])) {
      const permitted = field.legal_refs === undefined
        ? list(field.options).map((option) => record(option).value)
        : list(field.legal_refs);
      values[name] = list(values[name]).filter((candidate) => permitted.includes(candidate));
    }
    if (field.control !== "targets") continue;
    const schema = record(field.schema);
    if (Array.isArray(schema.legal_modes)) {
      values.modes = quotedModes(form, values) ?? list(values.modes).filter((mode) => list(schema.legal_modes).includes(mode));
    }
    const existing = record(values[name]);
    values[name] = retainTargetGroups(selectedTargetGroups(field, values), existing);
    if (JSON.stringify(existing) !== JSON.stringify(values[name])) delete values[DAMAGE_ALLOCATION_FIELD];
  }
  const retained = executableChoices(form, values);
  return { ...choicesWithDefaults(form, retained), ...retained };
}
