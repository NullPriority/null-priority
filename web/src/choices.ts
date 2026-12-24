import type { ChoiceForm, JsonValue } from "./generated/protocol";
import { nativeReferenceSelectionIssues, type ReferenceSelectionIssue } from "./nativeBrowserRules.ts";

export type ChoiceValues = Record<string, JsonValue>;
export type ChoiceField = Record<string, JsonValue>;
export const DAMAGE_ALLOCATION_FIELD = "damage_allocation";
const COUNTER_ALLOCATION_FIELD = "target_counter_allocation";
export const MANA_POOL_PAYMENT_FIELD = "mana_pool_payment";

export function record(value: JsonValue | undefined): Record<string, JsonValue> {
  return value && !Array.isArray(value) && typeof value === "object" ? value : {};
}

export function list(value: JsonValue | undefined): JsonValue[] {
  return Array.isArray(value) ? value : [];
}

function stringValue(value: JsonValue | undefined): string {
  return value === undefined || value === null ? "" : String(value);
}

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

export function orderedPartitionNames(field: ChoiceField): string[] {
  const groups = Object.entries(record(field.partitions));
  if (groups.length !== 2) return ["top", "bottom"];
  return groups
    .sort(([, left], [, right]) => {
      const leftIsLibraryTop = record(left).order === "top_to_bottom";
      const rightIsLibraryTop = record(right).order === "top_to_bottom";
      return Number(rightIsLibraryTop) - Number(leftIsLibraryTop);
    })
    .map(([name]) => name);
}

export function fixedDamageSource(field: ChoiceField, source: string): boolean {
  const combat = record(field.combat);
  const row = record(record(combat.damage_sources)[source]);
  if (!Number.isSafeInteger(row.power) || Number(row.power) < 0 || !Array.isArray(row.targets)) return false;
  if (row.power === 0 || !row.targets.length) return true;
  if (Array.isArray(field.default) && (field.fixed_damage === true || list(combat.fixed_sources).includes(source))) return true;
  return row.targets.length === 1 && row.allowed_totals === undefined && !row.as_unblocked_recipient;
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

export function activeVariants(form: ChoiceForm, values: ChoiceValues): Record<string, JsonValue> {
  const variants = record(form.variants);
  const when = record(variants.when);
  if (Object.keys(when).length && values[stringValue(when.field)] !== when.value) return {};
  return variants;
}

export function activeFields(form: ChoiceForm, values: ChoiceValues): ChoiceField[] {
  const fields = form.fields.map(field => record(field)).flatMap(field => {
    if (!field.by_replacement) return [field];
    const branches = record(field.by_replacement);
    const key = stringValue(values.replacement);
    return Object.hasOwn(branches, key) ? [{ ...field, ...record(branches[key]) }] : [];
  });
  const variants = activeVariants(form, values);
  const options = list(variants.options);
  if (!options.length) return fields.map((field) => resolveDependentField(field, values));
  const selector = stringValue(variants.field || "cost_option");
  const selected = stringValue(values[selector] ?? variants.default);
  const variant = options
    .map((option) => record(option))
    .find((option) => stringValue(option.value) === selected);
  return [...fields, ...list(variant?.fields).map((field) => record(field))]
    .map((field) => resolveDependentField(field, values));
}

function selectedTargetPrice(field: ChoiceField, values: ChoiceValues): ChoiceField | null | undefined {
  const costs = record(field.target_costs);
  if (!Object.keys(costs).length) return undefined;
  const selectedTargets = Object.values(record(values[stringValue(field.name)]))
    .flatMap((refs) => list(refs).map(String));
  const targets = new Set(selectedTargets);
  const adjustments = list(costs.clauses).map(record).flatMap((clause) => {
    const eligible = new Set(list(clause.any_target_refs).map(String));
    const matched = [...targets].filter((ref) => eligible.has(ref)).length;
    const count = clause.counted_targets === "all" ? targets.size
      : clause.counted_targets === "creatures" ? matched : Number(matched > 0);
    return count ? [{ component_id: String(clause.component_id), generic: Number(clause.generic ?? 0) * count }] : [];
  }).sort((left, right) => left.component_id.localeCompare(right.component_id));
  const components = adjustments.map((value) => value.component_id).sort();
  const modes = list(values.modes).map(String).sort();
  const same = (left: string[], right: string[]) => left.length === right.length
    && left.every((value, index) => value === right[index]);
  const price = list(costs.prices).map(record).find((row) =>
    (row.target_count === undefined || Number(row.target_count) === selectedTargets.length)
    && same(list(row.components).map(String).sort(), components)
    && same(list(row.modes).map(String).sort(), modes)
    && (row.generic_adjustments === undefined || (() => {
      const expected = list(row.generic_adjustments).map(record)
        .sort((left, right) => String(left.component_id).localeCompare(String(right.component_id)));
      return expected.length === adjustments.length && expected.every((value, index) =>
        String(value.component_id) === adjustments[index].component_id
        && Number(value.generic) === adjustments[index].generic);
    })()));
  if (price?.maximum_x !== undefined && Number(values.x ?? 0) > Number(price.maximum_x)) return null;
  return price ?? null;
}

export function selectedTargetCostLabel(field: ChoiceField, values: ChoiceValues): string | undefined {
  const price = selectedTargetPrice(field, values);
  return price === undefined ? undefined : price === null
    ? "No payable cost for these targets and modes." : String(price.label);
}

function resolveDependentField(field: ChoiceField, values: ChoiceValues): ChoiceField {
  if (field.options_by_event) {
    const allowed = list(record(field.options_by_event)[stringValue(values.replacement_event)]);
    return { ...field, options: list(field.options).filter(option => allowed.includes(record(option).value)) };
  }
  if (field.control === "mana_modes" && field.count_parameter === "x" && field.total === undefined) {
    const total = values.x;
    if (typeof total === "number" && Number.isSafeInteger(total) && total >= 0) return { ...field, total };
  }
  if (stringValue(field.control) === "targets") {
    const schema = record(field.schema);
    const allocation = record(schema[DAMAGE_ALLOCATION_FIELD]);
    const damageMaximum = allocation.schema_version === 2 ? damageAllocationTotal(allocation, values) : undefined;
    const bounds = record(schema.x_bounds_by_ref);
    const announcedX = Number(values.x ?? 0);
    const groups = list(schema.groups).map((rawGroup) => {
      let group = record(rawGroup);
      if (schema.x_bounds_by_ref !== undefined && (schema.x_bound_group ?? "target") === group.id) {
        const legalRefs = list(group.legal_refs).filter((ref) => {
          const limit = record(bounds[String(ref)]);
          return Number.isInteger(announcedX)
            && announcedX >= Number(limit.minimum) && announcedX <= Number(limit.maximum);
        });
        group = { ...group, legal_refs: legalRefs };
      }
      if (damageMaximum !== undefined) {
        return { ...group, max: Math.min(Number(group.max ?? 0), damageMaximum) };
      }
      const exact = stringValue(group.count_from);
      const source = exact || stringValue(group.maximum_from);
      if (!source) return group;
      const count = Number(values[source] ?? 0);
      if (!Number.isInteger(count) || count < 0) return group;
      return { ...group, min: exact ? count : 0, max: count };
    });
    field = { ...field, schema: { ...schema, groups } };
  }
  if (field.legal_refs_by_target !== undefined) {
    const targets = Object.values(record(values.targets)).flatMap(list);
    const choices = record(field.legal_refs_by_target);
    const refs = targets.length === 1 ? list(choices[stringValue(targets[0])]) : [];
    const eligible = new Set(refs);
    const selected = new Set(list(values[stringValue(field.name)]));
    field = {
      ...field,
      legal_refs: refs,
      options: list(field.options).map(record).filter((option) =>
        eligible.has(option.value) || selected.has(option.value),
      ).map((option) => ({ ...option, available: eligible.has(option.value) })),
    };
  }
  const countFrom = stringValue(field.count_from);
  if (countFrom) {
    const count = Number(values[countFrom] ?? 0);
    if (!Number.isInteger(count) || count < 0) return field;
    field = { ...field, minimum: count, maximum: count, required: count > 0 };
  }
  const source = stringValue(field.options_from_map);
  if (!source) return field;
  const requiredValue = stringValue(field.required_value);
  const refs = Object.entries(record(values[source]))
    .filter(([, value]) => stringValue(value) === requiredValue)
    .map(([ref]) => ref);
  const wanted = new Set(refs);
  const selected = new Set(list(values[stringValue(field.name)]).map(String));
  return {
    ...field,
    required: refs.length > 0,
    minimum: refs.length,
    maximum: refs.length,
    legal_refs: refs,
    options: list(field.options)
      .map((rawOption) => {
        const option = record(rawOption);
        return {
          ...option,
          available: wanted.has(stringValue(option.value)),
        } as ChoiceField;
      })
      .filter((option) =>
        Boolean(option.available) || selected.has(stringValue(option.value)),
      ),
  };
}

// A price can constrain the spell to one exact list of mode occurrences.
// Preserve the issued IDs verbatim. Free mode choices stay explicit.
export function quotedModes(form: ChoiceForm, values: ChoiceValues): string[] | undefined {
  const variants = activeVariants(form, values);
  if (variants.field !== "cost_option") return;
  const cost = values.cost_option ?? variants.default;
  const quote = list(variants.options).map(record).find(row => row.value === cost);
  const targets = list(quote?.fields).map(record).filter(row => row.control === "targets");
  if (targets.length !== 1) return;
  const schema = record(targets[0].schema);
  const modes = list(schema.legal_modes);
  if (!modes.length || modes.length !== (schema.min_modes ?? schema.mode_count) ||
      modes.length !== (schema.max_modes ?? schema.mode_count) || new Set(modes).size !== modes.length ||
      !modes.every((mode): mode is string => typeof mode === "string" && !!mode &&
        Object.hasOwn(record(schema.mode_schemas), mode))) return;
  return modes;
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

function selectedTargetGroups(field: ChoiceField, values: ChoiceValues): ChoiceField[] {
  const schema = record(field.schema);
  const modeSchemas = record(schema.mode_schemas);
  if (Object.keys(modeSchemas).length) {
    return list(values.modes).flatMap((mode) =>
      list(record(modeSchemas[String(mode)]).groups).map((group) => record(group)),
    );
  }
  return list(schema.groups).map((group) => record(group));
}

function damageAllocationTotal(spec: ChoiceField, values: ChoiceValues): number | undefined {
  const total = spec.total;
  if (spec.schema_version === 1 || spec.schema_version === 2 && total !== undefined) {
    const minimum = spec.schema_version === 1 ? 1 : 0;
    return typeof total === "number" && Number.isSafeInteger(total) && total >= minimum ? total : undefined;
  }
  const amount = record(spec.amount);
  const x = values.x ?? 0;
  if (spec.schema_version !== 2 || amount.kind !== "x"
      || typeof x !== "number" || !Number.isSafeInteger(x) || x < 0
      || (amount.increment !== 0 && amount.increment !== 1)
      || (amount.double_from !== null && amount.double_from !== 6)) return undefined;
  const computed = amount.double_from === 6 && x >= 6 ? 2 * x : x + amount.increment;
  return Number.isSafeInteger(computed) ? computed : undefined;
}

export function selectedTargetAllocation(field: ChoiceField, values: ChoiceValues) {
  const schema = record(field.schema);
  const counters = schema[COUNTER_ALLOCATION_FIELD] !== undefined;
  const name = counters ? COUNTER_ALLOCATION_FIELD : DAMAGE_ALLOCATION_FIELD;
  const total = damageAllocationTotal(record(schema[name]), values);
  if (total === undefined) return null;
  const targets = record(values[stringValue(field.name || "targets")]);
  const refs = selectedTargetGroups(field, values).flatMap((group) =>
    list(targets[stringValue(group.id || "target")]).map(String),
  );
  const shares = values[name] === undefined
    ? Object.fromEntries(refs.map((ref, index) => [ref, index === 0 ? total - refs.length + 1 : 1]))
    : record(values[name]);
  return { name, counters, total, refs, shares };
}

export function updateModalTargetSelection(
  schema: ChoiceField,
  modes: string[],
  targets: ChoiceField,
  mode: string,
  checked: boolean,
): { modes: string[]; targets: ChoiceField } {
  const legalModes = list(schema.legal_modes).map(String);
  const maximum = Number(schema.max_modes ?? schema.mode_count ?? 1);
  let next = checked
    ? [...modes.filter((candidate) => candidate !== mode), mode]
    : modes.filter((candidate) => candidate !== mode);
  if (next.length > maximum) {
    // Do not evict a previously targeted mode when the selection is full.
    next = maximum === 1 ? [mode] : [...modes];
  }
  const printedOrder = new Map(legalModes.map((candidate, index) => [candidate, index]));
  next.sort((left, right) =>
    (printedOrder.get(left) ?? legalModes.length)
    - (printedOrder.get(right) ?? legalModes.length));

  const modeSchemas = record(schema.mode_schemas);
  const groups = next.flatMap((selectedMode) =>
    list(record(modeSchemas[selectedMode]).groups).map((group) => record(group)));
  return { modes: next, targets: retainTargetGroups(groups, targets) };
}

function retainTargetGroups(groups: ChoiceField[], targets: ChoiceField): ChoiceField {
  const retained: ChoiceField = {};
  for (const group of groups) {
    const groupId = stringValue(group.id || "target");
    const legalRefs = group.legal_refs === undefined
      ? null
      : new Set(list(group.legal_refs).map(String));
    const selected = list(targets[groupId])
      .map(String)
      .filter((ref) => legalRefs === null || legalRefs.has(ref))
      .slice(0, Number(group.max ?? 1));
    if (selected.length) retained[groupId] = selected;
  }
  return retained;
}

export function copyTargetGroups(copy: ChoiceField): ChoiceField[] {
  const schema = record(copy.target_schema);
  const modeSchemas = record(schema.mode_schemas);
  if (Object.keys(modeSchemas).length) {
    return list(copy.modes).flatMap((mode) =>
      list(record(modeSchemas[String(mode)]).groups).map((group) => record(group)),
    );
  }
  return list(schema.groups).map((group) => record(group));
}

export interface CopyTargetSlot {
  index: number;
  original: string;
  group: ChoiceField;
}

export function copyTargetSlots(copy: ChoiceField): CopyTargetSlot[] {
  const groups = copyTargetGroups(copy);
  const defaults = list(copy.default_targets).map(String);
  const grouped = record(copy.default_target_groups);
  const result: CopyTargetSlot[] = [];
  let offset = 0;
  for (const group of groups) {
    const id = stringValue(group.id || "target");
    const refs = Object.hasOwn(grouped, id) ? list(grouped[id]).map(String)
      : groups.length === 1 ? defaults
      : defaults.slice(offset, offset + Number(group.min ?? 0));
    refs.forEach((original) => result.push({ index: result.length, original, group }));
    offset += refs.length;
  }
  return result;
}

function copiedSlotErrors(copy: ChoiceField, submitted: JsonValue | undefined, copyIndex: number): string[] {
  const slots = copyTargetSlots(copy);
  const selected = list(submitted);
  const errors: string[] = [];
  if (!Array.isArray(submitted) || selected.length !== slots.length) {
    return [`Copy ${copyIndex + 1} must retain its original target count.`];
  }
  slots.forEach((slot, position) => {
    const choice = record(selected[position]);
    if (Object.hasOwn(choice, "retain")) {
      const retained = slots[Number(choice.retain)];
      if (choice.retain !== position || !retained
          || retained.group.id !== slot.group.id || Object.keys(choice).length !== 1) {
        errors.push(`Copy ${copyIndex + 1} has an invalid retained target.`);
      }
      return;
    }
    const raw = selected[position];
    if (typeof raw === "string" && raw === slot.original) return;
    const ref = typeof raw === "string" ? raw : choice.ref;
    if (typeof ref !== "string" || !list(slot.group.legal_refs).includes(ref)
        || Object.keys(choice).some(key => key !== "ref" && key !== "group")
        || (choice.group !== undefined && choice.group !== slot.group.id)) {
      errors.push(`Copy ${copyIndex + 1} requires a legal new target.`);
    }
  });
  return errors;
}

function refsForCopyGroup(
  rawTargets: JsonValue | undefined,
  group: ChoiceField,
  groupCount: number,
): string[] {
  if (Array.isArray(rawTargets)) {
    if (groupCount === 1) return rawTargets.map(String);
    const legal = new Set(list(group.legal_refs).map(String));
    return rawTargets.map(String).filter((ref) => legal.has(ref));
  }
  return list(record(rawTargets)[stringValue(group.id || "target")]).map(String);
}

// Check only constraints explicitly present in the offer. Never mint new
// targets, or revalidate the current legality of an issued retained slot.
function targetRelations(groups: ChoiceField[], refs: Map<string, string[]>, global: boolean) {
  const used = new Set<string>();
  for (const group of groups) {
    const chosen = refs.get(stringValue(group.id || "target")) ?? [];
    if (group.distinct === true && group.allow_reuse !== true && new Set(chosen).size !== chosen.length)
      return "requires distinct targets within a group.";
    if (global && chosen.some(ref => used.has(ref)) || list(group.different_from_groups).some(other =>
      chosen.some(ref => refs.get(stringValue(other))?.includes(ref))))
      return "requires different targets across groups.";
    for (const ref of chosen) used.add(ref);
  }
}

function copyGroupErrors(copy: ChoiceField, submitted: JsonValue | undefined, index: number, keep: boolean) {
  const groups = copyTargetGroups(copy);
  const prefix = "Copy " + (index + 1);
  const errors: string[] = [];
  const selected = new Map<string, string[]>();
  const known = new Set(groups.map(group => stringValue(group.id || "target")));
  const flat = Array.isArray(submitted);
  const unchanged = keep && flat && Array.isArray(copy.default_targets)
    && submitted.length === copy.default_targets.length && submitted.every((ref, i) => ref === list(copy.default_targets)[i]);
  if (!flat && (!submitted || typeof submitted !== "object" ||
      Object.entries(submitted).some(([key, refs]) => !known.has(key) || !Array.isArray(refs))))
    return [prefix + " has an unknown or malformed target group."];
  if (unchanged) return errors;
  if (flat && submitted.some(ref => typeof ref !== "string" ||
    !groups.some(group => list(group.legal_refs).includes(ref)))) return [prefix + " contains an unavailable target."];
  for (const group of groups) {
    const id = stringValue(group.id || "target");
    const refs = refsForCopyGroup(submitted, group, groups.length);
    const min = Number(group.min ?? 1);
    const max = Number(group.max ?? 1);
    if (refs.length < min || refs.length > max)
      errors.push(prefix + " " + stringValue(group.label || id) + " requires between " + min + " and " + max + " target(s).");
    if (!flat && list(record(submitted)[id]).some(ref => typeof ref !== "string" ||
      !list(group.legal_refs).includes(ref))) errors.push(prefix + " contains an unavailable target.");
    selected.set(id, refs);
  }
  const conflict = targetRelations(groups, selected, record(copy.target_schema).globally_distinct === true);
  if (conflict) errors.push(prefix + " " + conflict);
  return errors;
}

function fieldErrors(field: ChoiceField, values: ChoiceValues, compatibility: string[]): string[] {
  const name = stringValue(field.name);
  const label = stringValue(field.label || name);
  const control = stringValue(field.control);
  const value = values[name];
  const required = Boolean(field.required);
  const errors: string[] = [];
  if (["text", "select", "ref"].includes(control)) {
    if (required && (value === undefined || value === null || value === "")) {
      errors.push(`${label} is required.`);
    } else if (control === "select" && value !== undefined && value !== null &&
      !list(field.options).some(raw => record(raw).available !== false && record(raw).value === value)) {
      errors.push(`${label} requires an available option.`);
    }
  } else if (control === "boolean") {
    const legal = list(field.legal_values).filter(
      (candidate): candidate is boolean => typeof candidate === "boolean",
    );
    if (required && value === undefined) {
      errors.push(`${label} is required.`);
    } else if (typeof value !== "boolean" || (legal.length && !legal.includes(value))) {
      errors.push(`${label} requires explicit confirmation.`);
    }
  } else if (control === MANA_POOL_PAYMENT_FIELD) {
    if (value !== undefined) {
      const limits = new Map(list(field.rows).map(record).map((row) => [String(row.id), Number(row.maximum)]));
      if (!value || Array.isArray(value) || typeof value !== "object"
        || Object.entries(value).some(([id, amount]) => typeof amount !== "number"
          || !Number.isInteger(amount) || amount <= 0 || amount > (limits.get(id) ?? 0))) {
        errors.push(`${label} requires positive quantities from your current pool.`);
      }
    }
  } else if (control === "mana_modes") {
    if (field.allowed_colors !== undefined) {
      const colors = list(field.allowed_colors);
      const total = field.total;
      const allocation = record(value);
      const amounts = Object.values(allocation);
      const valid = Array.isArray(field.allowed_colors) && colors.length > 0
        && colors.every((color) => typeof color === "string" && /^[WUBRGC]$/.test(color))
        && typeof total === "number" && Number.isSafeInteger(total) && total >= 0
        && value !== null && typeof value === "object" && !Array.isArray(value)
        && Object.keys(allocation).every((color) => colors.includes(color))
        && amounts.every((amount) => typeof amount === "number" && Number.isInteger(amount) && amount >= 0)
        && amounts.reduce<number>((sum, amount) => sum + Number(amount), 0) === total
        && (!field.single_color || amounts.filter((amount) => Number(amount) > 0).length <= 1);
      if (!valid) errors.push(`${label} requires a legal mana allocation.`);
    } else {
      const serialized = JSON.stringify(value ?? {});
      const legal = new Set(
        list(field.options).map((option) =>
          JSON.stringify(record(option).value ?? {}),
        ),
      );
      if (required && !legal.has(serialized)) {
        errors.push(`${label} requires a legal mana choice.`);
      }
    }
  } else if (control === "integer") {
    const number = Number(value);
    if (value === "" || !Number.isSafeInteger(number)) errors.push(`${label} must be an integer.`);
    if (field.minimum !== undefined && number < Number(field.minimum)) {
      errors.push(`${label} must be at least ${field.minimum}.`);
    }
    if (field.maximum !== undefined && number > Number(field.maximum)) {
      errors.push(`${label} must be at most ${field.maximum}.`);
    }
  } else if (control === "refs") {
    const selected = list(value).map(String);
    const count = selected.length;
    const cardinalities = list(field.allowed_cardinalities);
    const validCardinalities = Array.isArray(field.allowed_cardinalities)
      && cardinalities.every((size) => typeof size === "number" && Number.isInteger(size) && size >= 0);
    const allowedSizes = field.allowed_cardinalities === undefined
      ? undefined : validCardinalities ? cardinalities.map(Number) : [];
    const minimum = Number(field.minimum);
    const maximum = Number(field.maximum);
    const legalValues = field.legal_refs === undefined
      ? list(field.options).map((option) => record(option).value)
      : list(field.legal_refs);
    const legal = legalValues.map(stringValue);
    const maximal = list(field.maximal_refs).map(String);
    const subsets = list(field.subset_maxima).map(record).map((group) => ({
      refs: list(group.refs).map(String), maximum: Number(group.maximum),
    }));
    let issues = nativeReferenceSelectionIssues(
      selected, legal, maximal, Boolean(field.distinct), minimum, maximum, allowedSizes, subsets,
    );
    if (!issues) {
      const legalRefs = new Set(legal);
      const limits = subsets.map(({ refs, maximum }) => ({ refs: new Set(refs), maximum }));
      const fitsSubsets = (refs: string[]) => limits.every((group) =>
        refs.filter((ref) => group.refs.has(ref)).length <= group.maximum,
      );
      const checks: [boolean, ReferenceSelectionIssue][] = [
        [allowedSizes !== undefined && !allowedSizes.includes(count), "cardinality"],
        [Boolean(field.distinct) && new Set(selected).size !== count, "distinct"],
        [count < minimum, "minimum"],
        [count > maximum, "maximum"],
        [selected.some((ref) => !legalRefs.has(ref)), "unavailable"],
        [!fitsSubsets(selected), "subset"],
        [maximal.some((ref) => !selected.includes(ref) && fitsSubsets([...selected, ref])), "maximal"],
      ];
      issues = checks.filter(([applies]) => applies).map(([, issue]) => issue);
    }
    for (const issue of issues) {
      switch (issue) {
        case "cardinality": errors.push(`${label} requires ${cardinalities.join(" or ")} selection(s).`); break;
        case "distinct": errors.push(`${label} requires distinct selections.`); break;
        case "minimum": errors.push(`${label} requires at least ${field.minimum} selection(s).`); break;
        case "maximum": errors.push(`${label} allows at most ${field.maximum} selection(s).`); break;
        case "unavailable": errors.push(`${label} contains a selection that is no longer available.`); break;
        case "subset": errors.push(`${label} exceeds an applicable selection limit.`); break;
        case "maximal": errors.push(`${label} must include another eligible permanent while a selection slot remains.`); break;
      }
    }
  } else if (control === "ordered_partition") {
    const partition = record(value);
    const groups = orderedPartitionNames(field);
    const selected = groups.flatMap((group) =>
      list(partition[group]).map(String),
    );
    const legal = list(field.options).map((option) =>
      stringValue(record(option).value),
    );
    if (selected.length !== legal.length) {
      errors.push(`${label} must place every card in one destination group.`);
    }
    if (new Set(selected).size !== selected.length) {
      errors.push(`${label} cannot place the same card twice.`);
    }
    const legalSet = new Set(legal);
    if (selected.some((ref) => !legalSet.has(ref))) {
      errors.push(`${label} contains a card that is no longer available.`);
    }
    for (const group of groups) {
      const rule = record(record(field.partitions)[group]);
      const count = list(partition[group]).length;
      if (rule.minimum !== undefined && count < Number(rule.minimum)) {
        errors.push(`${String(rule.label ?? group)} requires at least ${rule.minimum} card(s).`);
      }
      if (rule.maximum !== undefined && count > Number(rule.maximum)) {
        errors.push(`${String(rule.label ?? group)} allows at most ${rule.maximum} card(s).`);
      }
    }
  } else if (control === "quantity_map") {
    const amounts = Object.entries(record(value));
    const refs = new Map(list(field.options).map(record).filter(option => option.available !== false)
      .map(option => [stringValue(option.value), option.maximum]));
    const exact = field.exact_total;
    const budget = Number(exact ?? field.maximum_total);
    const total = amounts.reduce((sum, [, amount]) => sum + Number(amount), 0);
    const eachMaximum = Number(field.maximum_each ?? budget);
    const valid = value !== null && typeof value === "object" && !Array.isArray(value)
      && amounts.every(([ref, amount]) => refs.has(ref) && typeof amount === "number"
        && Number.isSafeInteger(amount) && amount >= Number(field.minimum_each ?? 0)
        && amount <= Math.min(eachMaximum, Number(refs.get(ref) ?? budget)))
      && Number.isSafeInteger(total) && (exact === undefined ? total <= budget : total === budget);
    if (!valid) errors.push(exact === undefined
      ? `${label} allows up to ${budget} in total.`
      : `${label} requires a total of ${budget}.`);
  } else if (control === "object_map") {
    const entries = Object.entries(record(value));
    const count = entries.length;
    const keys = new Set(list(field.keys).map(String));
    const options = new Set(list(field.options).map(record).filter(row => row.available !== false).map(row => row.value));
    if ((value !== undefined && (!value || typeof value !== "object" || Array.isArray(value))) ||
        entries.some(([key, selected]) => !keys.has(key) || !options.has(selected))) {
      errors.push(label + " contains an unavailable row or choice.");
    }
    if (field.minimum !== undefined && count < Number(field.minimum)) {
      errors.push(`${label} requires ${field.minimum} choice(s).`);
    }
    if (field.maximum !== undefined && count > Number(field.maximum)) {
      errors.push(label + " allows at most " + field.maximum + " choice(s).");
    }
    if (field.distinct_options && new Set(entries.map(([, selected]) => selected)).size !== count) {
      errors.push(label + " requires different choices.");
    }
  } else if (control === "assignment_map") {
    const selected = record(value);
    const sourceAssignment = record(values[stringValue(field.source_assignment)]);
    const rows = list(field.rows);
    const issued = new Set(rows.map(raw => stringValue(record(raw).value)));
    if (rows.length && Object.keys(selected).some(ref => !issued.has(ref))) errors.push(label + " contains an unavailable row.");
    const enlistUsed = new Set<string>();
    for (const rawRow of list(field.rows)) {
      const row = record(rawRow);
      const entry = selected[stringValue(row.value)];
      const refs = entry === undefined ? [] : Array.isArray(entry) ? entry.map(stringValue) : [stringValue(entry)];
      if (refs.length && field.source_assignment && !sourceAssignment[stringValue(row.value)]) errors.push(`${label} requires a declared attacker.`);
      if (field.exclude_assigned && refs.some((ref) => Object.hasOwn(sourceAssignment, ref))) errors.push(`${label} requires nonattacking creatures.`);
      if (field.distinct_options) {
        for (const ref of refs) {
          if (enlistUsed.has(ref)) errors.push(`${label} cannot tap the same creature twice.`);
          enlistUsed.add(ref);
        }
      }
      if (refs.length > Number(row.maximum ?? 1) || new Set(refs).size !== refs.length) {
        errors.push(`${label} requires distinct choices within each row's capacity.`);
      }
      const legal = new Set(list(row.options).map(record).filter(option => option.available !== false).map(option => stringValue(option.value)));
      if (refs.some((ref) => !legal.has(ref))) errors.push(`${label} contains an unavailable choice.`);
    }
    for (const [group, rawMinimum] of Object.entries(
      record(field.minimum_group_sizes),
    )) {
      const minimum = Number(rawMinimum);
      const count = Object.values(selected).filter((entry) => (Array.isArray(entry) ? entry.map(stringValue) : [stringValue(entry)]).includes(group)).length;
      if (count > 0 && count < minimum) {
        errors.push(
          `${label} requires either no assignments or at least ${minimum} assignments to ${group}.`,
        );
      }
    }
  } else if (control === "targets") {
    const schema = record(field.schema);
    const modes = list(values.modes);
    const minimumModes = schema.min_modes ?? schema.mode_count;
    const maximumModes = schema.max_modes ?? schema.mode_count;
    if (minimumModes !== undefined && modes.length < Number(minimumModes)) {
      errors.push(`Choose at least ${minimumModes} mode(s).`);
    }
    if (maximumModes !== undefined && modes.length > Number(maximumModes)) {
      errors.push(`Choose at most ${maximumModes} mode(s).`);
    }
    if (Array.isArray(schema.legal_modes) &&
        (modes.some(mode => !list(schema.legal_modes).includes(mode)) || new Set(modes).size !== modes.length)) {
      errors.push("Choose each issued mode occurrence at most once.");
    }
    const targets = record(value);
    const targetGroups = selectedTargetGroups(field, values);
    if (selectedTargetPrice(field, values) === null) {
      errors.push("These targets and modes do not have a currently payable casting cost.");
    }
    for (const group of targetGroups) {
      const groupId = stringValue(group.id || "target");
      const selected = list(targets[groupId]);
      const count = selected.length;
      const label = stringValue(group.label || "Targets");
      const minimum = Number(group.min ?? 1);
      const maximum = Number(group.max ?? 1);
      if (count < minimum || count > maximum) {
        errors.push(minimum === maximum
          ? `${label} requires exactly ${minimum} ${minimum === 1 ? "target" : "targets"}.`
          : `${label} requires between ${minimum} and ${maximum} targets.`);
      }
      if (Array.isArray(group.legal_refs) && selected.some((ref) => !list(group.legal_refs).includes(ref))) {
        const boundsApply = schema.x_bounds_by_ref !== undefined && (schema.x_bound_group ?? "target") === groupId;
        errors.push(boundsApply
          ? "Choose an X within the offered range for each target."
          : `${label} changed. Choose from the current targets.`);
      }
    }
    const selectedById = new Map(targetGroups.map(group => {
      const id = stringValue(group.id || "target");
      return [id, list(targets[id]).map(String)];
    }));
    const conflict = targetRelations(targetGroups, selectedById, schema.globally_distinct === true);
    if (conflict) errors.push(label + " " + conflict);
    const selectedRefs = targetGroups.flatMap((group) => list(targets[stringValue(group.id || "target")]));
    const modeSchemas = record(schema.mode_schemas);
    const requirements = [
      record(schema.target_choice_requirement),
      ...modes.map((mode) => record(record(modeSchemas[String(mode)]).target_choice_requirement)),
      ...list(schema.combined_target_choice_requirements).map(record).filter((requirement) => {
        const requiredModes = list(requirement.modes);
        return requiredModes.length === modes.length && requiredModes.every((mode) => modes.includes(mode));
      }),
    ];
    const missingFlagbearer = requirements.some((requirement) => {
      if (requirement.kind !== "flagbearer" || list(requirement.legal_refs).some((ref) => selectedRefs.includes(ref))) {
        return false;
      }
      if (requirement.when_target_counts === undefined) return true;
      return list(requirement.when_target_counts).some((condition) =>
        Object.entries(record(condition)).every(([group, rawRange]) => {
          const range = list(rawRange);
          const count = list(targets[group]).length;
          return range.length === 2 && count >= Number(range[0]) && count <= Number(range[1]);
        }),
      );
    });
    if (missingFlagbearer) errors.push("Choose at least one Flagbearer as a target.");
    const allocation = selectedTargetAllocation(field, values);
    if (allocation) {
      const { counters, refs, shares, total } = allocation;
      const amounts = refs.map((ref) => shares[ref]);
      if (Object.keys(shares).length !== refs.length
          || amounts.some((amount) => typeof amount !== "number" || !Number.isSafeInteger(amount) || amount < 1)
          || amounts.reduce<number>((sum, amount) => sum + Number(amount), 0) !== (refs.length ? total : 0)) {
        errors.push(counters ? "Assign at least one counter to each chosen target and use all three counters."
          : `Assign at least 1 damage to each chosen target and use exactly ${total} damage.`);
      }
    }
  } else if (control === "copy_targets") {
    const copies = list(field.copies).map(record);
    const submitted = field.single_copy ? [value] : list(value);
    if (submitted.length !== Number(field.copy_count ?? copies.length)) {
      errors.push(`${label} requires one target selection per copy.`);
    }
    copies.forEach((copy, index) => {
      if (field.may_retain_each_default) {
        errors.push(...copiedSlotErrors(copy, submitted[index], index));
        return;
      }
      errors.push(...copyGroupErrors(copy, submitted[index], index, field.may_keep_default === true));
    });
  } else if (control === "damage_assignments") {
    const sources = record(record(field.combat).damage_sources);
    if (!Array.isArray(value)) return [label + " requires a damage assignment list."];
    const totals = new Map<string, number>();
    const recipients = new Map<string, Set<string>>();
    for (const { source, target, amount } of value.map(record)) {
      if (typeof source !== "string" || typeof target !== "string" || !Object.hasOwn(sources, source)
        || !list(record(sources[source]).targets).includes(target) || typeof amount !== "number"
        || !Number.isSafeInteger(amount) || amount <= 0 || recipients.get(source)?.has(target)) {
        return [label + " requires one positive amount per assigned source and recipient."];
      }
      if (!recipients.has(source)) recipients.set(source, new Set());
      recipients.get(source)!.add(target);
      totals.set(source, (totals.get(source) ?? 0) + amount);
    }
    for (const [source, rawSource] of Object.entries(sources)) {
      const required = list(record(rawSource).targets).length ? Number(record(rawSource).power ?? 0) : 0;
      const assigned = totals.get(source) ?? 0;
      const allowedTotals = list(record(rawSource).allowed_totals).map(Number);
      if (allowedTotals.length ? !allowedTotals.includes(assigned) : assigned !== required) {
        errors.push(allowedTotals.length ? `${source} must assign ${allowedTotals.join(" or ")} damage.`
          : `${source} must assign exactly ${required} damage.`);
      }
    }
  } else if (required) {
    const message = `Update Null Priority to complete ${stringValue(field.label || "this choice")}. A required control uses a newer format.`;
    errors.push(message);
    compatibility.push(message);
  }
  return errors;
}

function inspectChoices(form: ChoiceForm, values: ChoiceValues): { errors: string[]; compatibility: string[] } {
  if (form.v !== 1) {
    const compatibility = ["Update Null Priority to use this version of the action form."];
    return { errors: compatibility, compatibility };
  }
  const compatibility: string[] = [];
  const errors = activeFields(form, values).flatMap((field) => fieldErrors(field, values, compatibility));
  return { errors, compatibility };
}

export function validateChoices(form: ChoiceForm, values: ChoiceValues): string[] {
  return inspectChoices(form, values).errors;
}

export function choiceCompatibilityErrors(form: ChoiceForm | undefined, values: ChoiceValues): string[] {
  return form ? inspectChoices(form, values).compatibility : [];
}

export function executableChoices(form: ChoiceForm, values: ChoiceValues): ChoiceValues {
  const permitted = new Set<string>();
  const result: ChoiceValues = {};
  for (const field of activeFields(form, values)) {
    const name = stringValue(field.name);
    if (name) permitted.add(name);
    if (field.control === "targets") {
      permitted.add("modes");
      const allocation = selectedTargetAllocation(field, values);
      if (allocation) result[allocation.name] = structuredClone(allocation.shares);
    }
  }
  const variants = activeVariants(form, values);
  if (list(variants.options).length) permitted.add(stringValue(variants.field || "cost_option"));
  for (const [name, value] of Object.entries(values)) {
    if (!permitted.has(name) || value === undefined || value === null) continue;
    if (name === "yield" && value === "none") continue;
    if (name === MANA_POOL_PAYMENT_FIELD && Object.keys(record(value)).length === 0) continue;
    result[name] = structuredClone(value);
  }
  return result;
}

export function prepareChoicesForSubmission(
  form: ChoiceForm | undefined, values: ChoiceValues,
): { errors: string[]; choices: ChoiceValues | undefined } {
  if (!form) return { errors: [], choices: {} };
  const errors = validateChoices(form, values);
  return { errors, choices: errors.length ? undefined : executableChoices(form, values) };
}

export function targetGroups(field: ChoiceField, values: ChoiceValues): ChoiceField[] {
  return selectedTargetGroups(field, values);
}

export function visibleTargetMaximum(group: ChoiceField): number {
  const maximum = Number(group.max ?? 1);
  return group.distinct === true && Array.isArray(group.legal_refs)
    ? Math.min(maximum, new Set(group.legal_refs).size)
    : maximum;
}

export function targetSelectionPrompt(group: ChoiceField): string {
  const minimum = Number(group.min ?? 1);
  const maximum = visibleTargetMaximum(group);
  if (maximum < minimum) return "Not enough eligible targets";
  if (maximum === 0) {
    if (group.maximum_from === "x" && group.max === 0) return "Choose 0";
    const categories = list(group.categories);
    return categories.length === 1 && categories[0] === "spell" ? "No eligible spells on the stack" : "No eligible targets";
  }
  if (minimum === 0) return `Choose up to ${maximum}`;
  return `Choose ${minimum === maximum ? maximum : `${minimum}–${maximum}`}`;
}

export function castsWithNoTargets(form: ChoiceForm, values: ChoiceValues): boolean {
  const groups = activeFields(form, values).filter((field) => field.control === "targets").flatMap((field) => {
    const selected = record(values[stringValue(field.name)]);
    return targetGroups(field, values).map((group) => ({
      optional: group.min === 0,
      count: list(selected[stringValue(group.id ?? "target")]).length,
    }));
  });
  return groups.length > 0 && groups.every((group) => group.optional && group.count === 0);
}

export function targetGroupModes(field: ChoiceField): Map<string, string> {
  const schema = record(field.schema);
  const modeSchemas = record(schema.mode_schemas);
  return new Map(list(schema.legal_modes).map(String).flatMap((mode) =>
    list(record(modeSchemas[mode]).groups).map((group) => [String(record(group).id ?? "target"), mode] as const),
  ));
}
