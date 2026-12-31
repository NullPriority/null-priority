import type { ChoiceForm, JsonValue } from "../generated/protocol";
import { isJsonRecord } from "../jsonRecord.ts";
import { nativeReferenceSelectionIssues, type ReferenceSelectionIssue } from "../nativeBrowserRules.ts";
import {
  activeFields,
  activeVariants,
  copyTargetGroups,
  copyTargetSlots,
  COUNTER_ALLOCATION_FIELD,
  list,
  MANA_POOL_PAYMENT_FIELD,
  orderedPartitionNames,
  record,
  selectedTargetAllocation,
  selectedTargetGroups,
  selectedTargetPrice,
  stringValue,
  type ChoiceField,
  type ChoiceValues,
} from "./fields.ts";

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

export function fieldErrors(field: ChoiceField, values: ChoiceValues, compatibility: string[]): string[] {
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
        && isJsonRecord(value)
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
    if (field.mana_value_budget !== undefined && value !== undefined
        && (!Array.isArray(value) || value.some((ref) => typeof ref !== "string" || !ref))) {
      return [`${label} requires a list of card references.`];
    }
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
    if (field.mana_value_budget !== undefined) {
      const budget = record(field.mana_value_budget);
      const costs = record(budget.values);
      const cap = budget.maximum;
      let total = 0;
      for (const ref of selected) {
        const cost = costs[ref];
        if (typeof cost !== "number" || !Number.isSafeInteger(cost) || cost < 0) {
          total = NaN;
          break;
        }
        total += cost;
      }
      if (typeof cap !== "number" || !Number.isSafeInteger(cap) || cap < 0 || !Number.isSafeInteger(total)) {
        errors.push(`${label} requires valid mana values.`);
      } else if (total > cap) {
        errors.push(`${label} has total mana value ${total}. The maximum is ${cap}.`);
      }
    }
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
    const valid = isJsonRecord(value)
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
    if ((value !== undefined && !isJsonRecord(value)) ||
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
    if (schema.legal_mode_counts !== undefined) {
      const counts = list(schema.legal_mode_counts);
      if (!counts.includes(modes.length) || (values.modes !== undefined && !Array.isArray(values.modes))) {
        errors.push("Choose " + counts.join(" or ") + " modes.");
      } else if (modes.length && schema.legal_mode_pairs !== undefined &&
          !list(schema.legal_mode_pairs).some(pair => list(pair).length === modes.length &&
            modes.every(mode => list(pair).includes(mode)))) {
        errors.push("Choose a pair of modes with legal targets.");
      }
    }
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
    if (schema.legal_mode_counts !== undefined &&
        (!isJsonRecord(value) || Object.keys(targets).some(id => !selectedById.has(id)))) {
      errors.push("Choose targets only for the selected modes.");
    }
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
    if (!allocation && record(schema[COUNTER_ALLOCATION_FIELD]).schema_version === 3) {
      errors.push("The counter limit is unavailable. Refresh the current choice.");
    }
    if (allocation) {
      const { counters, refs, shares, total, upTo } = allocation;
      const amounts = refs.map((ref) => shares[ref]);
      const assigned = amounts.reduce<number>((sum, amount) => sum + Number(amount), 0);
      if (Object.keys(shares).length !== refs.length
          || amounts.some((amount) => typeof amount !== "number" || !Number.isSafeInteger(amount) || amount < 1)
          || (upTo ? assigned > total : assigned !== (refs.length ? total : 0))) {
        errors.push(upTo ? `Assign at least one counter per chosen target and at most ${total} in total.`
          : counters ? "Assign at least one counter to each chosen target and use all three counters."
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
      if (list(record(field.schema).legal_mode_counts).includes(0)) result.modes = [];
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
