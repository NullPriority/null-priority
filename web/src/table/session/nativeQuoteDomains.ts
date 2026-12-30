import { executableChoices, list, record, type ChoiceValues } from "../../choices.ts";
import type { ChoiceForm, Decision, JsonValue, LegalAction, ManaPreviewResponse, NativeQuoteDomainChange } from "../../generated/protocol";

export type NativeChoiceDependencies = Readonly<Record<string, readonly string[]>>;

export type AttackAimRole = "planeswalker" | "battle";

export type ParsedAttackAim = {
  objectId: string;
  incarnation: number;
  role: AttackAimRole;
};

export type NativeLibraryPartitionKind = "surveil" | "explore";

export type NativeLibraryPartitionPair = {
  kind: NativeLibraryPartitionKind;
  top: string;
  graveyard: string;
  topLabel: string;
  graveyardLabel: string;
};

export type NativeModeBounds = {
  min: number;
  max: number;
  exact: boolean;
  counts?: number[];
};

const COST_SLOT_PATTERN = /^cost_(?:0|[1-9]\d*)$/;
const CANONICAL_UINT_PATTERN = /^(?:0|[1-9]\d*)$/;
const GENERIC_SLOT_LABEL_PATTERN = /^Choice \d+$/i;
const MAX_U32 = 0xffff_ffff;
const MANA_COLOR_SYMBOLS = "WUBRGC";

export const NATIVE_LIBRARY_PARTITIONS: Readonly<Record<NativeLibraryPartitionKind, NativeLibraryPartitionPair>> = {
  surveil: {
    kind: "surveil",
    top: "surveil_top",
    graveyard: "surveil_graveyard",
    topLabel: "Surveil — Keep on top of library",
    graveyardLabel: "Surveil — Put into graveyard",
  },
  explore: {
    kind: "explore",
    top: "explore_top",
    graveyard: "explore_graveyard",
    topLabel: "Explore — Keep on top of library",
    graveyardLabel: "Explore — Put into graveyard",
  },
};

function isGenericSlotLabel(label: string, name: string): boolean {
  const trimmed = label.trim();
  return !trimmed || trimmed === name || GENERIC_SLOT_LABEL_PATTERN.test(trimmed);
}

function asNonNegativeSafeInt(value: JsonValue | undefined): number | undefined {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0 ? value : undefined;
}

function asOptionRefList(value: JsonValue | undefined): string[] {
  return list(value).filter((entry): entry is string => typeof entry === "string");
}

function fieldOptionValues(field: ChoiceForm["fields"][number]): string[] {
  const seen = new Set<string>();
  const refs: string[] = [];
  for (const option of list(field.options)) {
    const value = record(option).value;
    if (typeof value === "string" && !seen.has(value)) {
      seen.add(value);
      refs.push(value);
    }
  }
  return refs;
}

/** Deduplicate alert/error messages while preserving first-seen order. */
export function dedupeErrors(...groups: readonly (readonly string[])[]): string[] {
  const seen = new Set<string>();
  const result: string[] = [];
  for (const group of groups) {
    for (const message of group) {
      if (message && !seen.has(message)) {
        seen.add(message);
        result.push(message);
      }
    }
  }
  return result;
}

/** Used only to discard a late quote within one authenticated displayed decision. */
export function nativeQuoteKey(scope: {
  game: string; principal: string; timeline?: string; revision: number;
  decision: string; capability: string; offer: string;
}, prefix: string): string {
  return JSON.stringify([
    scope.game, scope.principal, scope.timeline, scope.revision, scope.decision,
    scope.capability, scope.offer, prefix,
  ]);
}

/** The native grant owns these relationships. Clear only directly affected issued draft fields. */
export function clearChangedDependencies(previous: ChoiceValues, next: ChoiceValues,
  dependencies: NativeChoiceDependencies): ChoiceValues {
  const changed = new Set(Object.keys(dependencies).filter(selector =>
    JSON.stringify(previous[selector]) !== JSON.stringify(next[selector])));
  if (!changed.size) return next;
  const result = { ...next };
  for (const selector of changed) for (const field of dependencies[selector]) delete result[field];
  return result;
}

/** Missing updates leave a field unchanged. Only an explicit inactive update removes it. */
export function mergeNativeQuoteDomains(base: ChoiceForm, values: ChoiceValues,
  changes: readonly NativeQuoteDomainChange[]): { form: ChoiceForm; choices: ChoiceValues } | undefined {
  const issued = new Map(base.fields.flatMap(field =>
    typeof field.name === "string" ? [[field.name, field] as const] : []));
  const updates = new Map<string, NativeQuoteDomainChange>();
  for (const change of changes) {
    const prior = issued.get(change.name);
    if (!prior || updates.has(change.name)) return undefined;
    if (change.state === "constrained"
      && (change.field.name !== change.name || change.field.control !== prior.control)) return undefined;
    updates.set(change.name, change);
  }
  const fields = base.fields.flatMap(field => {
    const change = typeof field.name === "string" ? updates.get(field.name) : undefined;
    if (change?.state === "inactive") return [];
    return [change?.state === "constrained" ? change.field : field];
  });
  const form = { ...base, fields };
  return { form, choices: executableChoices(form, values) };
}

/** Parse canonical dual-role Planeswalker+Battle attack aim IDs (`aim:<id>:<incarnation>:<role>`). */
export function parseNativeAttackAimOption(value: string): ParsedAttackAim | undefined {
  if (!value.startsWith("aim:")) return undefined;
  const parts = value.slice(4).split(":");
  if (parts.length !== 3) return undefined;
  const [objectId, incarnationRaw, role] = parts;
  if (!CANONICAL_UINT_PATTERN.test(objectId) || !CANONICAL_UINT_PATTERN.test(incarnationRaw)) return undefined;
  if (role !== "planeswalker" && role !== "battle") return undefined;
  const incarnation = Number(incarnationRaw);
  if (!Number.isSafeInteger(incarnation) || incarnation > MAX_U32) return undefined;
  const parsed: ParsedAttackAim = { objectId, incarnation, role };
  return `aim:${parsed.objectId}:${parsed.incarnation}:${parsed.role}` === value ? parsed : undefined;
}

/** Format a dual-role attack aim option label while leaving wire option values untouched. */
export function formatNativeAttackAimLabel(value: string, baseLabel?: string): string | undefined {
  const parsed = parseNativeAttackAimOption(value);
  if (!parsed) return undefined;
  const roleLabel = parsed.role === "planeswalker" ? "Planeswalker" : "Battle";
  const cleaned = baseLabel?.trim() ?? "";
  if (!cleaned || cleaned === value || parseNativeAttackAimOption(cleaned)) {
    return `Attack as ${roleLabel}`;
  }
  const suffixPattern = new RegExp(`\\(${roleLabel}\\)$`, "i");
  return suffixPattern.test(cleaned) ? cleaned : `${cleaned} (${roleLabel})`;
}

/** Match canonical indexed cost slots (`cost_0`, `cost_1`, ...), including Escape graveyard exile slots. */
export function isNativeCostSlot(id: string): boolean {
  return COST_SLOT_PATTERN.test(id);
}

/** Return true for dynamic payment extension fields and indexed `cost_<k>` payment slots. */
export function isNativePaymentExtensionField(field: ChoiceForm["fields"][number]): boolean {
  return field.native_payment_role === "extension"
    || (typeof field.name === "string" && isNativeCostSlot(field.name));
}

/** Format a native mana quote price into ManaText tokens. */
export function formatNativeManaPrice(price: NonNullable<ManaPreviewResponse["native_quote"]>["price"] | undefined): string {
  if (!price) return "";
  return [
    ...(price.generic === "0" ? [] : [`{${price.generic}}`]),
    ...price.colored.flatMap((amount, index) => {
      const symbol = MANA_COLOR_SYMBOLS[index];
      return amount && symbol ? [`${amount > 1 ? `${amount} × ` : ""}{${symbol}}`] : [];
    }),
  ].join(" + ");
}

/** Merge quote-returned extension and `cost_<k>` slot domains without dropping active draft refs. */
export function mergeNativePaymentFields(
  form: ChoiceForm,
  quoted: ChoiceForm["fields"],
  values: ChoiceValues,
): ChoiceForm {
  return {
    ...form,
    fields: form.fields.map(field => {
      if (!isNativePaymentExtensionField(field)) return field;
      const next = quoted.find(candidate => candidate.name === field.name);
      if (!next && field.native_payment_role !== "extension") return field;
      if (field.control !== "refs" || !Array.isArray(field.options)) return next ?? field;
      const chosen = typeof field.name === "string" ? values[field.name] : undefined;
      const allowed = new Set(
        Array.isArray(next?.options)
          ? next.options.flatMap(option => {
              const row = record(option);
              return Object.hasOwn(row, "value") ? [row.value] : [];
            })
          : [],
      );
      const valuesInUse = Array.isArray(chosen) ? chosen : [];
      const options = field.options.filter(option => {
        const row = record(option);
        return Object.hasOwn(row, "value") && (allowed.has(row.value) || valuesInUse.includes(row.value));
      });
      return { ...field, ...next, options };
    }),
  };
}

/** Fallback dependency reset when an action lacks explicit `native_quote_dependencies`. */
export function clearFallbackPaymentExtensions(
  form: ChoiceForm | undefined,
  previous: ChoiceValues,
  next: ChoiceValues,
): ChoiceValues {
  const mode = form?.fields.find(field => field.native_payment_role === "mode")?.name;
  if (typeof mode !== "string" || JSON.stringify(next[mode]) === JSON.stringify(previous[mode])) {
    return next;
  }
  const reset = { ...next };
  for (const field of form?.fields ?? []) {
    if (isNativePaymentExtensionField(field) && typeof field.name === "string") delete reset[field.name];
  }
  return reset;
}

/** Detect paired native `surveil_top`/`surveil_graveyard` or `explore_top`/`explore_graveyard` slots. */
export function findNativeLibraryPartitionPairs(form: ChoiceForm | undefined): NativeLibraryPartitionPair[] {
  if (!form) return [];
  const names = new Set(form.fields.flatMap(field => typeof field.name === "string" ? [field.name] : []));
  return Object.values(NATIVE_LIBRARY_PARTITIONS).filter(pair => names.has(pair.top) && names.has(pair.graveyard));
}

/** Keep paired `surveil` / `explore` library partition lanes disjoint without altering wire slot keys. */
export function syncLibraryPartitionDraft(
  form: ChoiceForm | undefined,
  previous: ChoiceValues,
  next: ChoiceValues,
): ChoiceValues {
  const pairs = findNativeLibraryPartitionPairs(form);
  if (!pairs.length) return next;
  let updated: ChoiceValues | undefined;
  for (const pair of pairs) {
    const prevTop = new Set(asOptionRefList(previous[pair.top]));
    const prevGrave = new Set(asOptionRefList(previous[pair.graveyard]));
    const nextTop = asOptionRefList(next[pair.top]);
    const nextGrave = asOptionRefList(next[pair.graveyard]);
    const addedToTop = nextTop.filter(ref => !prevTop.has(ref));
    const addedToGrave = nextGrave.filter(ref => !prevGrave.has(ref));
    if (!addedToTop.length && !addedToGrave.length) continue;
    const target = updated ?? { ...next };
    if (addedToTop.length) {
      const removed = new Set(addedToTop);
      const filtered = asOptionRefList(target[pair.graveyard]).filter(ref => !removed.has(ref));
      if (filtered.length !== asOptionRefList(target[pair.graveyard]).length) target[pair.graveyard] = filtered;
    }
    if (addedToGrave.length) {
      const removed = new Set(addedToGrave);
      const filtered = asOptionRefList(target[pair.top]).filter(ref => !removed.has(ref));
      if (filtered.length !== asOptionRefList(target[pair.top]).length) target[pair.top] = filtered;
    }
    updated = target;
  }
  return updated ?? next;
}

/** Validate exact coverage and disjointness for paired native `surveil` / `explore` slots. */
export function libraryPartitionIssues(form: ChoiceForm, values: ChoiceValues): string[] {
  const pairs = findNativeLibraryPartitionPairs(form);
  if (!pairs.length) return [];
  const errors: string[] = [];
  for (const pair of pairs) {
    const topField = form.fields.find(field => field.name === pair.top);
    const graveField = form.fields.find(field => field.name === pair.graveyard);
    if (!topField || !graveField) continue;
    const top = asOptionRefList(values[pair.top]);
    const grave = asOptionRefList(values[pair.graveyard]);
    const topSet = new Set(top);
    const graveSet = new Set(grave);
    const title = pair.kind === "surveil" ? "Surveil" : "Explore";
    if (topSet.size !== top.length || graveSet.size !== grave.length) {
      errors.push(`${title}: assign each card only once.`);
    }
    const overlap = top.some(ref => graveSet.has(ref));
    if (overlap) {
      errors.push(`${title}: a card cannot stay on top and go to the graveyard.`);
    }
    const issued = new Set([...fieldOptionValues(topField), ...fieldOptionValues(graveField)]);
    if (issued.size > 0) {
      const assigned = new Set([...topSet, ...graveSet]);
      const missingCount = [...issued].filter(ref => !assigned.has(ref)).length;
      if (missingCount > 0) {
        errors.push(`${title}: assign ${missingCount === 1 ? "the remaining card" : `all ${missingCount} remaining cards`} to top or graveyard.`);
      }
    }
  }
  return errors;
}

/** Derive effective mode selection bounds for `mode_count > 1` schemas or native `mode` slots. */
export function nativeModeSelectionBounds(field: ChoiceForm["fields"][number]): NativeModeBounds | undefined {
  if (field.control === "targets") {
    const schema = record(field.schema);
    const modeCount = asNonNegativeSafeInt(schema.mode_count);
    const counts = list(schema.legal_mode_counts)
      .map(asNonNegativeSafeInt)
      .filter((count): count is number => count !== undefined);
    const rawMin = asNonNegativeSafeInt(schema.min_modes) ?? modeCount;
    const rawMax = asNonNegativeSafeInt(schema.max_modes) ?? modeCount;
    if (rawMin === undefined && rawMax === undefined && !counts.length) return undefined;
    const min = rawMin ?? (counts.length ? Math.min(...counts) : 1);
    const max = rawMax ?? (counts.length ? Math.max(...counts) : min);
    const bounds: NativeModeBounds = { min, max, exact: min === max && !counts.length };
    if (counts.length) bounds.counts = counts;
    return bounds;
  }
  if ((field.name === "mode" || field.native_payment_role === "mode") && field.control === "refs") {
    const modeCount = asNonNegativeSafeInt(field.mode_count);
    const min = asNonNegativeSafeInt(field.minimum) ?? modeCount;
    const max = asNonNegativeSafeInt(field.maximum) ?? modeCount;
    if (min === undefined && max === undefined) return undefined;
    const resolvedMin = min ?? 1;
    const resolvedMax = max ?? resolvedMin;
    return { min: resolvedMin, max: resolvedMax, exact: resolvedMin === resolvedMax };
  }
  return undefined;
}

/** Validate multi-mode selection bounds (`mode_count > 1`) on target schemas and native `mode` slots. */
export function nativeMultiModeIssues(form: ChoiceForm, values: ChoiceValues): string[] {
  const errors: string[] = [];
  for (const field of form.fields) {
    const bounds = nativeModeSelectionBounds(field);
    if (!bounds || (bounds.max <= 1 && !bounds.counts?.some(count => count > 1))) continue;
    const key = field.control === "targets" ? "modes" : typeof field.name === "string" ? field.name : "mode";
    const selected = list(values[key]);
    if (new Set(selected).size !== selected.length) {
      errors.push("Choose each mode occurrence at most once.");
    }
    if (bounds.counts?.length) {
      if (!bounds.counts.includes(selected.length)) {
        errors.push(`Choose ${bounds.counts.join(" or ")} modes.`);
      }
      continue;
    }
    if (selected.length < bounds.min) {
      errors.push(bounds.exact ? `Choose exactly ${bounds.min} modes.` : `Choose at least ${bounds.min} modes.`);
    } else if (selected.length > bounds.max) {
      errors.push(bounds.exact ? `Choose exactly ${bounds.max} modes.` : `Choose at most ${bounds.max} modes.`);
    }
  }
  return errors;
}

/** Combine native library partition and multi-mode validation checks. */
export function nativeChoiceValidationIssues(form: ChoiceForm, values: ChoiceValues): string[] {
  return dedupeErrors(libraryPartitionIssues(form, values), nativeMultiModeIssues(form, values));
}

/** Identify `battle_protector` SBA and entry protector prompts. */
export function isBattleProtectorDecision(
  decision: Pick<Decision, "kind" | "ctx"> | null | undefined,
): boolean {
  return Boolean(decision && (
    decision.kind === "state.battle_protector"
    || decision.kind === "battle.enter_protector"
    || decision.ctx.operation === "battle_protector"
  ));
}

/** Resolve descriptive detail text for native SBA prompts such as `battle_protector`. */
export function nativeDecisionDetail(
  decision: Pick<Decision, "kind" | "ctx"> | null | undefined,
): string {
  if (!decision) return "";
  if (typeof decision.ctx.instruction === "string" && decision.ctx.instruction.trim()) {
    return decision.ctx.instruction.trim();
  }
  if (isBattleProtectorDecision(decision)) {
    return "Choose an eligible player to protect this battle.";
  }
  return typeof decision.ctx.prompt === "string" ? decision.ctx.prompt.trim() : "";
}

/** Return true when a projected face-down object must not expose a hidden identity. */
export function isUnauthorizedFaceDownCard(card: JsonValue | undefined, principal?: string): boolean {
  if (!card || typeof card !== "object" || Array.isArray(card)) return false;
  const faceDown = card.fd === 1 || card.fd === true || card.face_down === true;
  if (!faceDown) return false;
  if (card.n === "?" || card.name === "?") return true;
  const hasVisibleName = (typeof card.n === "string" && card.n.trim().length > 0)
    || (typeof card.name === "string" && card.name.trim().length > 0);
  if (!hasVisibleName) return true;
  return principal === "spectator";
}

/** Safe public placeholder label for an unauthorized face-down object. */
export function faceDownPlaceholder(card: JsonValue | undefined): string {
  return record(card).foretold ? "Foretold card" : "Face-down card";
}

const PUBLIC_FACE_DOWN_KEYS = new Set([
  "id", "owner", "ctl", "tap", "fd", "face_down", "phased_out", "protect",
  "t", "k", "p", "q", "ctr", "dmg", "at", "paired_with", "foretold", "tok",
]);

/** Strip hidden identity fields from an unauthorized face-down permanent before inspection/rendering. */
export function sanitizeFaceDownCard(card: JsonValue | undefined, principal?: string): JsonValue | undefined {
  if (!isUnauthorizedFaceDownCard(card, principal) || !card || typeof card !== "object" || Array.isArray(card)) {
    return card;
  }
  const safe: Record<string, JsonValue> = { n: "?" };
  for (const [key, value] of Object.entries(card)) {
    if (PUBLIC_FACE_DOWN_KEYS.has(key)) safe[key] = value;
  }
  return safe;
}

/** Resolve a display label that never leaks hidden face-down identity and formats dual-role aims. */
export function safeProjectedLabel(
  card: JsonValue | undefined,
  projectedLabel: string | undefined,
  principal: string | undefined,
  ref: string,
): string {
  if (isUnauthorizedFaceDownCard(card, principal)) {
    const placeholder = faceDownPlaceholder(card);
    return formatNativeAttackAimLabel(ref, placeholder) ?? placeholder;
  }
  const aimLabel = formatNativeAttackAimLabel(ref, projectedLabel);
  if (aimLabel) return aimLabel;
  return projectedLabel ?? "Unavailable object";
}

function normalizeCostSlotLabel(name: string, currentLabel: string, isEscape: boolean): string {
  if (!isGenericSlotLabel(currentLabel, name)) return currentLabel;
  const index = Number(name.slice(5)) + 1;
  return isEscape ? `Escape exile card ${index}` : `Additional cost card ${index}`;
}

/** Normalize native runtime choice form metadata without mutating the issued form or wire values. */
export function normalizeNativeChoiceForm(
  form: ChoiceForm,
  options: {
    principal?: string;
    cards?: ReadonlyMap<string, JsonValue>;
    isEscape?: boolean;
  } = {},
): ChoiceForm {
  const { principal, cards, isEscape = false } = options;
  const partitionPairs = findNativeLibraryPartitionPairs(form);
  const partitionMeta = new Map<string, { label: string; ordered?: true }>();
  for (const pair of partitionPairs) {
    partitionMeta.set(pair.top, { label: pair.topLabel, ...(pair.kind === "surveil" ? { ordered: true as const } : {}) });
    partitionMeta.set(pair.graveyard, { label: pair.graveyardLabel });
  }

  let formChanged = false;
  const fields = form.fields.map(field => {
    const name = typeof field.name === "string" ? field.name : "";
    const currentLabel = typeof field.label === "string" ? field.label : "";
    let nextField: Record<string, JsonValue> | undefined;
    const ensureCopy = () => {
      if (!nextField) nextField = { ...field };
      return nextField;
    };

    const partition = partitionMeta.get(name);
    if (partition) {
      if (isGenericSlotLabel(currentLabel, name)) ensureCopy().label = partition.label;
      if (partition.ordered && field.ordered !== true) ensureCopy().ordered = true;
    } else if (isNativeCostSlot(name)) {
      const normalized = normalizeCostSlotLabel(name, currentLabel, isEscape);
      if (normalized !== currentLabel) ensureCopy().label = normalized;
    } else if (name === "battle_protector" && isGenericSlotLabel(currentLabel, name)) {
      ensureCopy().label = "Battle protector";
    }

    if (field.control === "targets") {
      const schema = record(field.schema);
      const modeCount = asNonNegativeSafeInt(schema.mode_count);
      if (modeCount !== undefined && modeCount > 1) {
        const needsMin = asNonNegativeSafeInt(schema.min_modes) === undefined;
        const needsMax = asNonNegativeSafeInt(schema.max_modes) === undefined;
        if (needsMin || needsMax) {
          const nextSchema: Record<string, JsonValue> = { ...schema };
          if (needsMin) nextSchema.min_modes = modeCount;
          if (needsMax) nextSchema.max_modes = modeCount;
          ensureCopy().schema = nextSchema;
        }
      }
    }

    if (Array.isArray(field.options)) {
      let optionsChanged = false;
      const normalizedOptions = field.options.map(rawOption => {
        if (!rawOption || typeof rawOption !== "object" || Array.isArray(rawOption)) return rawOption;
        const rawValue = typeof rawOption.value === "string" ? rawOption.value : "";
        const rawLabel = typeof rawOption.label === "string" ? rawOption.label : undefined;
        const card = rawValue ? cards?.get(rawValue) : undefined;
        let nextLabel: string | undefined;
        if (isUnauthorizedFaceDownCard(card, principal)) {
          const placeholder = faceDownPlaceholder(card);
          nextLabel = formatNativeAttackAimLabel(rawValue, placeholder) ?? placeholder;
        } else if (parseNativeAttackAimOption(rawValue)) {
          nextLabel = formatNativeAttackAimLabel(rawValue, rawLabel);
        } else if (rawLabel && parseNativeAttackAimOption(rawLabel)) {
          nextLabel = formatNativeAttackAimLabel(rawLabel);
        }
        if (nextLabel !== undefined && nextLabel !== rawLabel) {
          optionsChanged = true;
          return { ...rawOption, label: nextLabel };
        }
        return rawOption;
      });
      if (optionsChanged) ensureCopy().options = normalizedOptions;
    }

    if (nextField) {
      formChanged = true;
      return nextField;
    }
    return field;
  });

  return formChanged ? { ...form, fields } : form;
}

/** Check whether an action represents an Escape cast or cost context. */
export function isEscapeActionContext(action: LegalAction, values: ChoiceValues): boolean {
  const parts = [
    action.kind,
    action.label,
    typeof values.cost_option === "string" ? values.cost_option : "",
    ...(action.form?.fields.map(field => typeof field.label === "string" ? field.label : "") ?? []),
  ];
  return parts.some(part => typeof part === "string" && /\bescape\b/i.test(part));
}
