import type { ChoiceForm, JsonValue } from "../generated/protocol";
import { asJsonList, asJsonRecord } from "../jsonRecord.ts";

export type ChoiceValues = Record<string, JsonValue>;
export type ChoiceField = Record<string, JsonValue>;

export const DAMAGE_ALLOCATION_FIELD = "damage_allocation";
export const COUNTER_ALLOCATION_FIELD = "target_counter_allocation";
export const MANA_POOL_PAYMENT_FIELD = "mana_pool_payment";

export const record = asJsonRecord;
export const list = asJsonList;

export function stringValue(value: JsonValue | undefined): string {
  return value === undefined || value === null ? "" : String(value);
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

export function activeVariants(form: ChoiceForm, values: ChoiceValues): Record<string, JsonValue> {
  const variants = record(form.variants);
  const when = record(variants.when);
  if (Object.keys(when).length && values[stringValue(when.field)] !== when.value) return {};
  return variants;
}

export function resolveDependentField(field: ChoiceField, values: ChoiceValues): ChoiceField {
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

export function selectedTargetPrice(field: ChoiceField, values: ChoiceValues): ChoiceField | null | undefined {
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

export function selectedTargetGroups(field: ChoiceField, values: ChoiceValues): ChoiceField[] {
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
  const spec = record(schema[name]);
  const upTo = counters && spec.schema_version === 3 && spec.up_to === true
    && typeof spec.total === "number" && Number.isSafeInteger(spec.total)
    && spec.total > 0 && spec.total <= 0x7fffffff && Object.keys(spec).length === 3;
  const total = upTo ? Number(spec.total) : damageAllocationTotal(spec, values);
  if (total === undefined) return null;
  const targets = record(values[stringValue(field.name || "targets")]);
  const refs = selectedTargetGroups(field, values).flatMap((group) =>
    list(targets[stringValue(group.id || "target")]).map(String),
  );
  const shares = values[name] === undefined
    ? Object.fromEntries(refs.map((ref, index) => [ref, index === 0 ? total - refs.length + 1 : 1]))
    : record(values[name]);
  return { name, counters, total, refs, shares, upTo };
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

export function retainTargetGroups(groups: ChoiceField[], targets: ChoiceField): ChoiceField {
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
