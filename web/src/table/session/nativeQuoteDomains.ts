import { executableChoices, list, record, selectedTargetAllocation, type ChoiceValues } from "../../choices.ts";
import type { ChoiceForm, Decision, JsonValue, LegalAction, ManaPreviewResponse, NativeQuoteDomainChange } from "../../generated/protocol";

export type NativeChoiceDependencies = Readonly<Record<string, readonly string[]>>;

export type AttackAimRole = "planeswalker" | "battle";

export type ParsedAttackAim = {
  objectId: string;
  incarnation: number;
  role: AttackAimRole;
};

export type NativeLibraryPartitionKind = "scry" | "surveil" | "explore";

export type NativeLibraryPartitionPair = {
  kind: NativeLibraryPartitionKind;
  top: string;
  graveyard: string;
  secondaryKind: "bottom" | "graveyard";
  topLabel: string;
  graveyardLabel: string;
  secondaryOrdered: boolean;
};

export type NativeModeBounds = {
  min: number;
  max: number;
  exact: boolean;
  counts?: number[];
  allowRepeat?: boolean;
};

export type NativeCastRouteKind =
  | "escape"
  | "flashback"
  | "overload"
  | "evoke"
  | "bestow"
  | "madness"
  | "spectacle"
  | "foretell"
  | "plot"
  | "warp"
  | "kicker"
  | "alternative"
  | "without_mana_cost";

export type NativeApnapSubKind = "discard" | "sacrifice" | "exile" | "hand_inspection" | "generic";

export type NativeAllocationMode = "split_amount" | "each_target";

export type NativeCopyKind = "spell_copy" | "card_copy" | "copy";

export type NativePromptFamily =
  | "choose_siege_mode"
  | "choose_cards_apnap"
  | "offer_optional_mana_payment"
  | "reanimate_targets"
  | "madness_cast_choice"
  | "split_amount"
  | "each_target"
  | "transform"
  | "return_linked_exiled"
  | "create_token_copy"
  | "attack_tax"
  | "battle_protector"
  | "ward"
  | "soulbond"
  | "replacement_order"
  | "attachment_set";

export type NativeSagaStatus = {
  lore: number;
  finalChapter?: number;
  numeral: string;
  finalReady: boolean;
};

export type NativeBattleProtectorBadge = {
  seat?: string;
  defense?: number;
  isBattle: boolean;
};

export type NativeCardSurfaceMetadata = {
  hiddenFaceDown: boolean;
  isKindred: boolean;
  isCopy: boolean;
  copyKind?: NativeCopyKind;
  copyLabel?: string;
  keywords: string[];
  highlightedKeywords: string[];
  saga?: NativeSagaStatus;
  battle?: NativeBattleProtectorBadge;
};

export type NativeAttackTaxSummary = {
  taxAmount?: number;
  perAttacker?: number;
  scope?: string;
};

export type NativeValidationContext = {
  cards?: ReadonlyMap<string, JsonValue>;
  players?: Readonly<Record<string, JsonValue>>;
  principal?: string;
};

const COST_SLOT_PATTERN = /^cost_(?:0|[1-9]\d*)$/;
const ADDON_SLOT_PATTERN = /^addon_(?:0|[1-9]\d*)$/;
const TARGET_GROUP_SLOT_PATTERN = /^target_group_(0|[1-9]\d*)$/;
const SHARE_SLOT_PATTERN = /^share_(0|[1-9]\d*)_(0|[1-9]\d*)$/;
const REPEAT_MODE_PATTERN = /^mode_(\d+)_repeat_(\d+)$/;
const CANONICAL_UINT_PATTERN = /^(?:0|[1-9]\d*)$/;
const GENERIC_SLOT_LABEL_PATTERN = /^Choice \d+$/i;
const MAX_U32 = 0xffff_ffff;
const MANA_COLOR_SYMBOLS = "WUBRGC";
const DAMAGE_ALLOCATION_FIELD = "damage_allocation";
const COUNTER_ALLOCATION_FIELD = "target_counter_allocation";
const SPLIT_AMOUNT_FIELD = "split_amount";
const EACH_TARGET_FIELD = "each_target";

const SAGA_NUMERALS = ["0", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"] as const;

export const NATIVE_SWEEP2_KEYWORDS = [
  "Ward",
  "Toxic",
  "Infect",
  "Wither",
  "Split second",
  "Cascade",
  "Storm",
  "Shadow",
  "Horsemanship",
  "Annihilator",
  "Battle cry",
  "Changeling",
  "Convoke",
  "Decayed",
  "Delve",
  "Dethrone",
  "Devoid",
  "Exalted",
  "Extort",
  "Fear",
  "Flanking",
  "Flash",
  "Forestwalk",
  "Intimidate",
  "Islandwalk",
  "Melee",
  "Modular",
  "Mountainwalk",
  "Myriad",
  "Persist",
  "Plainswalk",
  "Protection",
  "Prowess",
  "Rebound",
  "Riot",
  "Skulk",
  "Sunburst",
  "Swampwalk",
  "Training",
  "Undying",
  "Phasing",
  "Banding",
] as const;

const NATIVE_KNOWN_KEYWORD_STEMS = new Set(NATIVE_SWEEP2_KEYWORDS.map(keyword => keyword.toLowerCase()));

const NATIVE_PROMPT_FAMILY_BADGES: Readonly<Record<NativePromptFamily, string>> = {
  choose_siege_mode: "Siege mode",
  choose_cards_apnap: "APNAP choice",
  offer_optional_mana_payment: "Optional payment",
  reanimate_targets: "Reanimate",
  madness_cast_choice: "Madness",
  split_amount: "Split amount",
  each_target: "Each target",
  transform: "Transform",
  return_linked_exiled: "Return exiled",
  create_token_copy: "Token copy",
  attack_tax: "Attack tax",
  battle_protector: "Battle protector",
  ward: "Ward",
  soulbond: "Soulbond",
  replacement_order: "Replacement order",
  attachment_set: "Move attachments",
};

export const NATIVE_CAST_ROUTE_LABELS: Readonly<Record<NativeCastRouteKind, string>> = {
  escape: "Escape",
  flashback: "Flashback",
  overload: "Overload",
  evoke: "Evoke",
  bestow: "Bestow",
  madness: "Madness",
  spectacle: "Spectacle",
  foretell: "Foretell",
  plot: "Plot",
  warp: "Warp",
  kicker: "Kicker",
  alternative: "Alternative cost",
  without_mana_cost: "Without mana cost",
};

const CAST_ROUTE_PATTERNS: readonly (readonly [NativeCastRouteKind, RegExp])[] = [
  ["escape", /\bescape\b/i],
  ["flashback", /\bflashback\b/i],
  ["overload", /\boverload\b/i],
  ["evoke", /\bevoke\b/i],
  ["bestow", /\bbestow\b/i],
  ["madness", /\bmadness\b/i],
  ["spectacle", /\bspectacle\b/i],
  ["foretell", /\bforetell\b|\bforetold\b/i],
  ["plot", /\bplot\b|\bplotted\b/i],
  ["warp", /\bwarp\b/i],
  ["kicker", /\bkicker\b|\bkicked\b/i],
  ["without_mana_cost", /\bwithout[_\s]+paying[_\s]+(?:its[_\s]+)?mana[_\s]+cost\b|\bwithout_mana_cost\b/i],
  ["alternative", /\balternative[_\s]+(?:cast|cost|fixed_mana)\b/i],
];

export const NATIVE_LIBRARY_PARTITIONS: Readonly<Record<NativeLibraryPartitionKind, NativeLibraryPartitionPair>> = {
  scry: {
    kind: "scry",
    top: "scry_top",
    graveyard: "scry_bottom",
    secondaryKind: "bottom",
    topLabel: "Scry — Keep on top of library",
    graveyardLabel: "Scry — Put on bottom of library",
    secondaryOrdered: true,
  },
  surveil: {
    kind: "surveil",
    top: "surveil_top",
    graveyard: "surveil_graveyard",
    secondaryKind: "graveyard",
    topLabel: "Surveil — Keep on top of library",
    graveyardLabel: "Surveil — Put into graveyard",
    secondaryOrdered: true,
  },
  explore: {
    kind: "explore",
    top: "explore_top",
    graveyard: "explore_graveyard",
    secondaryKind: "graveyard",
    topLabel: "Explore — Keep on top of library",
    graveyardLabel: "Explore — Put into graveyard",
    secondaryOrdered: true,
  },
};

const KNOWN_NATIVE_SLOT_LABELS: Readonly<Record<string, { label: string; ordered?: true }>> = {
  battle_protector: { label: "Battle protector" },
  siege_mode: { label: "Siege mode" },
  siege_choice: { label: "Siege mode" },
  battle_mode: { label: "Siege mode" },
  soulbond_partner: { label: "Soulbond partner" },
  soulbond: { label: "Soulbond partner" },
  ward: { label: "Ward payment" },
  ward_pay: { label: "Ward payment" },
  ward_payment: { label: "Ward payment" },
  attack_tax: { label: "Attack tax payment" },
  attack_tax_pay: { label: "Attack tax payment" },
  attack_tax_payment: { label: "Attack tax payment" },
  optional_effect: { label: "Optional effect" },
  optional_mana: { label: "Optional mana payment" },
  optional_mana_pay: { label: "Optional mana payment" },
  optional_mana_payment: { label: "Optional mana payment" },
  optional_payment: { label: "Optional payment" },
  reanimate_target: { label: "Card to return from graveyard" },
  reanimate_targets: { label: "Cards to return from graveyard" },
  madness_cast: { label: "Madness cast choice" },
  madness_cast_choice: { label: "Madness cast choice" },
  split_amount: { label: "Split amount per target" },
  each_target: { label: "Amount for each target" },
  transform: { label: "Permanent to transform" },
  transform_target: { label: "Permanent to transform" },
  linked_exiled: { label: "Linked exiled cards to return" },
  return_linked_exiled: { label: "Linked exiled cards to return" },
  copy_target: { label: "Permanent to copy" },
  token_copy_target: { label: "Permanent to copy" },
  create_token_copy: { label: "Permanent to copy" },
  copy_amount: { label: "Number of token copies" },
  token_copy_count: { label: "Number of token copies" },
  replacement: { label: "Replacement choice" },
  replacement_order: { label: "Replacement order", ordered: true },
  attachments: { label: "Controlled attachments to move" },
  attachment_set: { label: "Controlled attachments to move" },
  move_attachments: { label: "Controlled attachments to move" },
  ardenn_attachments: { label: "Controlled attachments to move" },
  attach_target: { label: "Attach to permanent or player" },
  attachment_target: { label: "Attach to permanent or player" },
  price_option: { label: "Cost option" },
  cast_method: { label: "Casting method" },
  payment: { label: "Payment method" },
  mana_sources: { label: "Mana sources in activation order", ordered: true },
  mana_output: { label: "Mana output" },
  trigger_order: { label: "Trigger order", ordered: true },
  triggers: { label: "Trigger order", ordered: true },
  keep_legend: { label: "Legend to keep" },
  commander_zone: { label: "Commander destination" },
  entry_life: { label: "Entry life payment" },
  entry_color: { label: "Chosen color" },
  kicker: { label: "Kicker" },
  bottom: { label: "Cards to put on the bottom", ordered: true },
};

const PUBLIC_FACE_DOWN_KEYS = new Set([
  "id",
  "owner",
  "ctl",
  "tap",
  "fd",
  "face_down",
  "phased_out",
  "protect",
  "ward",
  "t",
  "k",
  "p",
  "q",
  "ctr",
  "dmg",
  "at",
  "paired_with",
  "foretold",
  "plotted",
  "tok",
  "fd_method",
  "fd_entry_order",
  "fd_cast_order",
  "fd_attacked_last_turn",
  "foretell_order",
  "held_during",
  "reveal_deferred",
  "owner_visible_slot",
  "activity",
]);

const PUBLIC_FD_BASE_KEYS = new Set(["power", "toughness", "abilities"]);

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

function fieldOptionRows(field: ChoiceForm["fields"][number]): Record<string, JsonValue>[] {
  return list(field.options).map(record);
}

function fieldOptionValues(field: ChoiceForm["fields"][number], availableOnly = false): string[] {
  const seen = new Set<string>();
  const refs: string[] = [];
  for (const row of fieldOptionRows(field)) {
    if (availableOnly && row.available === false) continue;
    const value = row.value;
    if (typeof value === "string" && !seen.has(value)) {
      seen.add(value);
      refs.push(value);
    }
  }
  return refs;
}

function isPlaceholderText(text: string | undefined): boolean {
  const trimmed = text?.trim() ?? "";
  return !trimmed || trimmed === "?" || trimmed === "Unavailable object";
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

/** Format a dual-role attack aim option label while leaving wire option values untouched and respecting privacy. */
export function formatNativeAttackAimLabel(
  value: string,
  baseLabel?: string,
  card?: JsonValue,
  principal?: string,
): string | undefined {
  const parsed = parseNativeAttackAimOption(value);
  if (!parsed) return undefined;
  const roleLabel = parsed.role === "planeswalker" ? "Planeswalker" : "Battle";
  if (isUnauthorizedFaceDownCard(card, principal)) {
    return `${faceDownPlaceholder(card)} (${roleLabel})`;
  }
  const cleaned = baseLabel?.trim() ?? "";
  if (!cleaned || cleaned === "?" || cleaned === value || parseNativeAttackAimOption(cleaned)) {
    return `Attack as ${roleLabel}`;
  }
  const suffixPattern = new RegExp(`\\(${roleLabel}\\)$`, "i");
  return suffixPattern.test(cleaned) ? cleaned : `${cleaned} (${roleLabel})`;
}

/** Format canonical modal occurrence IDs (`mode_<n>_repeat_<k>`) cleanly for UI labels. */
export function formatNativeModeLabel(modeId: string, index = 0): string {
  const repeat = REPEAT_MODE_PATTERN.exec(modeId);
  if (repeat) return `Mode ${repeat[1]} (pick ${repeat[2]})`;
  const numbered = /^mode_(\d+)$/.exec(modeId);
  if (numbered) return `Mode ${numbered[1]}`;
  return `Mode ${index + 1}`;
}

/** Match canonical indexed cost slots (`cost_0`, `cost_1`, ...), including Escape graveyard exile slots. */
export function isNativeCostSlot(id: string): boolean {
  return COST_SLOT_PATTERN.test(id);
}

/** Match canonical addon payment slots (`addon_0`, `addon_1`, ...). */
export function isNativeAddonSlot(id: string): boolean {
  return ADDON_SLOT_PATTERN.test(id);
}

/** Return true for dynamic payment extension fields, indexed `cost_<k>` slots, and `addon_<k>` slots. */
export function isNativePaymentExtensionField(field: ChoiceForm["fields"][number]): boolean {
  const name = typeof field.name === "string" ? field.name : "";
  return field.native_payment_role === "extension"
    || isNativeCostSlot(name)
    || isNativeAddonSlot(name)
    || name === "mana_sources"
    || name.startsWith("spend_")
    || name.startsWith("reserve_");
}

/** Return true for payment slot identifiers used to highlight eligible cards on the tabletop stage. */
export function isNativePaymentSlot(name: string): boolean {
  return name === "cost_cards" || isNativeCostSlot(name) || isNativeAddonSlot(name);
}

/** Detect an alternate or special casting route (Escape, Flashback, Overload, Evoke, Bestow, Madness, Spectacle, Foretell, Plot, Warp, etc.). */
export function detectNativeCastRoute(action: LegalAction, values: ChoiceValues): NativeCastRouteKind | undefined {
  const candidates: string[] = [];
  if (typeof action.kind === "string") candidates.push(action.kind);
  if (typeof action.label === "string") candidates.push(action.label);
  if (typeof values.cost_option === "string") candidates.push(values.cost_option);
  if (typeof values.cast_method === "string") candidates.push(values.cast_method);
  if (Array.isArray(values.cast_method)) {
    for (const entry of values.cast_method) {
      if (typeof entry === "string") candidates.push(entry);
    }
  }
  for (const field of action.form?.fields ?? []) {
    if (typeof field.label === "string") candidates.push(field.label);
    if (field.name === "cast_method" || field.name === "price_option" || field.name === "cost_option") {
      const selected = values[field.name];
      if (typeof selected === "string" || Array.isArray(selected)) {
        const selectedSet = new Set(Array.isArray(selected) ? selected.filter((v): v is string => typeof v === "string") : [selected]);
        for (const option of fieldOptionRows(field)) {
          if (typeof option.value === "string" && selectedSet.has(option.value) && typeof option.label === "string") {
            candidates.push(option.label);
          }
        }
      }
    }
  }
  for (const candidate of candidates) {
    for (const [route, pattern] of CAST_ROUTE_PATTERNS) {
      if (pattern.test(candidate)) return route;
    }
  }
  return undefined;
}

/** Check whether an action represents an Escape cast or cost context. */
export function isEscapeActionContext(action: LegalAction, values: ChoiceValues): boolean {
  return detectNativeCastRoute(action, values) === "escape";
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
  const selectorNames = new Set<string>();
  for (const field of form?.fields ?? []) {
    if (typeof field.name !== "string") continue;
    if (field.native_payment_role === "mode" || field.name === "cost_option" || field.name === "cast_method" || field.name === "price_option") {
      selectorNames.add(field.name);
    }
  }
  if (typeof form?.variants?.field === "string") selectorNames.add(form.variants.field);
  else if (form?.variants) selectorNames.add("cost_option");
  const changed = [...selectorNames].some(name => JSON.stringify(next[name]) !== JSON.stringify(previous[name]));
  if (!changed) return next;
  const reset = { ...next };
  for (const field of form?.fields ?? []) {
    if (isNativePaymentExtensionField(field) && typeof field.name === "string") delete reset[field.name];
  }
  return reset;
}

/** Detect paired native `scry_top`/`scry_bottom`, `surveil_top`/`surveil_graveyard`, or `explore_top`/`explore_graveyard` slots. */
export function findNativeLibraryPartitionPairs(form: ChoiceForm | undefined): NativeLibraryPartitionPair[] {
  if (!form) return [];
  const names = new Set(form.fields.flatMap(field => typeof field.name === "string" ? [field.name] : []));
  return Object.values(NATIVE_LIBRARY_PARTITIONS).filter(pair => names.has(pair.top) && names.has(pair.graveyard));
}

/** Keep paired `scry` / `surveil` / `explore` library partition lanes disjoint without altering wire slot keys. */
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
    const prevOther = new Set(asOptionRefList(previous[pair.graveyard]));
    const nextTop = asOptionRefList(next[pair.top]);
    const nextOther = asOptionRefList(next[pair.graveyard]);
    const addedToTop = nextTop.filter(ref => !prevTop.has(ref));
    const addedToOther = nextOther.filter(ref => !prevOther.has(ref));
    if (!addedToTop.length && !addedToOther.length) continue;
    const target = updated ?? { ...next };
    if (addedToTop.length) {
      const removed = new Set(addedToTop);
      const filtered = asOptionRefList(target[pair.graveyard]).filter(ref => !removed.has(ref));
      if (filtered.length !== asOptionRefList(target[pair.graveyard]).length) target[pair.graveyard] = filtered;
    }
    if (addedToOther.length) {
      const removed = new Set(addedToOther);
      const filtered = asOptionRefList(target[pair.top]).filter(ref => !removed.has(ref));
      if (filtered.length !== asOptionRefList(target[pair.top]).length) target[pair.top] = filtered;
    }
    updated = target;
  }
  return updated ?? next;
}

/** Validate exact coverage, disjointness, and issued membership for paired library partitions and `ordered_partition` fields. */
export function libraryPartitionIssues(form: ChoiceForm, values: ChoiceValues): string[] {
  const errors: string[] = [];
  for (const pair of findNativeLibraryPartitionPairs(form)) {
    const topField = form.fields.find(field => field.name === pair.top);
    const otherField = form.fields.find(field => field.name === pair.graveyard);
    if (!topField || !otherField) continue;
    const top = asOptionRefList(values[pair.top]);
    const other = asOptionRefList(values[pair.graveyard]);
    const topSet = new Set(top);
    const otherSet = new Set(other);
    const title = pair.kind === "scry" ? "Scry" : pair.kind === "surveil" ? "Surveil" : "Explore";
    const destLabel = pair.secondaryKind === "bottom" ? "bottom" : "graveyard";
    if (topSet.size !== top.length || otherSet.size !== other.length) {
      errors.push(`${title}: assign each card only once.`);
    }
    if (top.some(ref => otherSet.has(ref))) {
      errors.push(`${title}: a card cannot stay on top and go to the ${destLabel}.`);
    }
    const issued = new Set([...fieldOptionValues(topField), ...fieldOptionValues(otherField)]);
    if (issued.size > 0) {
      const assigned = new Set([...topSet, ...otherSet]);
      if ([...assigned].some(ref => !issued.has(ref))) {
        errors.push(`${title}: contains a card outside the offered set.`);
      }
      const missingCount = [...issued].filter(ref => !assigned.has(ref)).length;
      if (missingCount > 0) {
        errors.push(`${title}: assign ${missingCount === 1 ? "the remaining card" : `all ${missingCount} remaining cards`} to top or ${destLabel}.`);
      }
    }
  }
  for (const field of form.fields) {
    if (field.control !== "ordered_partition" || typeof field.name !== "string") continue;
    const partitions = record(field.partitions);
    const lanes = Object.keys(partitions);
    if (lanes.length < 2) continue;
    const value = record(values[field.name]);
    const issued = new Set(fieldOptionValues(field));
    const seen = new Set<string>();
    let duplicate = false;
    let unknown = false;
    for (const lane of lanes) {
      const refs = list(value[lane]);
      for (const ref of refs) {
        if (typeof ref !== "string") {
          unknown = true;
          continue;
        }
        if (issued.size > 0 && !issued.has(ref)) unknown = true;
        if (seen.has(ref)) duplicate = true;
        seen.add(ref);
      }
    }
    const title = typeof field.label === "string" && field.label.trim() ? field.label.trim() : "Library order";
    if (duplicate) errors.push(`${title}: assign each card only once.`);
    if (unknown) errors.push(`${title}: contains a card outside the offered set.`);
    if (issued.size > 0 && seen.size < issued.size) {
      const missing = issued.size - seen.size;
      errors.push(`${title}: assign ${missing === 1 ? "the remaining card" : `all ${missing} remaining cards`}.`);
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
    const legalModes = list(schema.legal_modes).filter((m): m is string => typeof m === "string");
    const allowRepeat = schema.allow_repeat_modes === true
      || legalModes.some(mode => REPEAT_MODE_PATTERN.test(mode));
    if (rawMin === undefined && rawMax === undefined && !counts.length) return undefined;
    const min = rawMin ?? (counts.length ? Math.min(...counts) : 1);
    const max = rawMax ?? (counts.length ? Math.max(...counts) : min);
    const bounds: NativeModeBounds = { min, max, exact: min === max && !counts.length };
    if (counts.length) bounds.counts = counts;
    if (allowRepeat) bounds.allowRepeat = true;
    return bounds;
  }
  if ((field.name === "mode" || field.native_payment_role === "mode") && field.control === "refs") {
    const modeCount = asNonNegativeSafeInt(field.mode_count);
    const min = asNonNegativeSafeInt(field.minimum) ?? modeCount;
    const max = asNonNegativeSafeInt(field.maximum) ?? modeCount;
    const optionValues = fieldOptionValues(field);
    const allowRepeat = field.allow_repeat === true
      || optionValues.some(value => REPEAT_MODE_PATTERN.test(value));
    if (min === undefined && max === undefined) return undefined;
    const resolvedMin = min ?? 1;
    const resolvedMax = max ?? resolvedMin;
    const bounds: NativeModeBounds = { min: resolvedMin, max: resolvedMax, exact: resolvedMin === resolvedMax };
    if (allowRepeat) bounds.allowRepeat = true;
    return bounds;
  }
  return undefined;
}

/** Validate multi-mode selection bounds (`mode_count > 1`, `min_modes`, `max_modes`, repeat modes) fail-closed. */
export function nativeMultiModeIssues(form: ChoiceForm, values: ChoiceValues): string[] {
  const errors: string[] = [];
  for (const field of form.fields) {
    const bounds = nativeModeSelectionBounds(field);
    if (!bounds) continue;
    const key = field.control === "targets" ? "modes" : typeof field.name === "string" ? field.name : "mode";
    const raw = values[key];
    if (raw !== undefined && !Array.isArray(raw)) {
      errors.push("Selected modes must be a list.");
      continue;
    }
    const selected = list(raw);
    if (bounds.min > bounds.max) {
      errors.push("Mode selection bounds are inconsistent. Refresh this choice.");
      continue;
    }
    if (selected.some(mode => typeof mode !== "string" || !mode)) {
      errors.push("Each selected mode must be a valid option.");
      continue;
    }
    if (field.control === "targets") {
      const schema = record(field.schema);
      if (Array.isArray(schema.legal_modes)) {
        const legal = new Set(list(schema.legal_modes).filter((m): m is string => typeof m === "string"));
        if (selected.some(mode => !legal.has(String(mode)))) {
          errors.push("A selected mode is not available.");
        }
      }
      if (schema.legal_mode_pairs !== undefined && selected.length > 0) {
        const pairs = list(schema.legal_mode_pairs).map(list);
        if (!pairs.some(pair => pair.length === selected.length && selected.every(mode => pair.includes(mode)))) {
          errors.push("Choose a compatible combination of modes.");
        }
      }
    } else {
      const legal = new Set(fieldOptionValues(field, true));
      if (legal.size > 0 && selected.some(mode => !legal.has(String(mode)))) {
        errors.push("A selected mode is not available.");
      }
    }
    if (!bounds.allowRepeat && new Set(selected).size !== selected.length) {
      errors.push("Choose each mode at most once.");
    } else if (bounds.allowRepeat && new Set(selected).size !== selected.length) {
      // Repeat occurrences issued as distinct `mode_<n>_repeat_<k>` tokens must still each be picked once.
      const hasDistinctRepeatTokens = selected.some(mode => REPEAT_MODE_PATTERN.test(String(mode)));
      if (hasDistinctRepeatTokens) {
        errors.push("Choose each mode occurrence at most once.");
      }
    }
    if (bounds.counts?.length) {
      if (!bounds.counts.includes(selected.length)) {
        errors.push(`Choose ${bounds.counts.join(" or ")} mode${bounds.counts.length === 1 && bounds.counts[0] === 1 ? "" : "s"}.`);
      }
      continue;
    }
    if (bounds.max <= 1 && bounds.min <= 1) continue;
    if (selected.length < bounds.min) {
      errors.push(bounds.exact ? `Choose exactly ${bounds.min} modes.` : `Choose at least ${bounds.min} modes.`);
    } else if (selected.length > bounds.max) {
      errors.push(bounds.exact ? `Choose exactly ${bounds.max} modes.` : `Choose at most ${bounds.max} modes.`);
    }
  }
  return errors;
}

/** Validate `cost_<k>` and `addon_<k>` payment extension slots fail-closed. */
export function nativeCostSlotIssues(form: ChoiceForm, values: ChoiceValues): string[] {
  const errors: string[] = [];
  for (const field of form.fields) {
    const name = typeof field.name === "string" ? field.name : "";
    if (!isNativeCostSlot(name) && !isNativeAddonSlot(name)) continue;
    if (field.control !== "refs") continue;
    const title = typeof field.label === "string" && field.label.trim() ? field.label.trim() : name;
    const raw = values[name];
    if (raw !== undefined && !Array.isArray(raw)) {
      errors.push(`${title}: expected a list of selections.`);
      continue;
    }
    const selected = asOptionRefList(raw);
    const min = asNonNegativeSafeInt(field.minimum) ?? (field.required === true ? 1 : 0);
    const max = asNonNegativeSafeInt(field.maximum);
    const allowed = new Set(fieldOptionValues(field, true));
    if (allowed.size > 0 && selected.some(ref => !allowed.has(ref))) {
      errors.push(`${title}: contains an unavailable card.`);
    }
    if (field.distinct !== false && new Set(selected).size !== selected.length) {
      errors.push(`${title}: select each card only once.`);
    }
    if (selected.length < min) {
      errors.push(`${title}: select at least ${min} ${min === 1 ? "card" : "cards"}.`);
    } else if (max !== undefined && selected.length > max) {
      errors.push(`${title}: select at most ${max} ${max === 1 ? "card" : "cards"}.`);
    }
  }
  return errors;
}

function controllerOfRef(
  ref: string,
  context: NativeValidationContext | undefined,
): string | undefined {
  if (context?.players && Object.hasOwn(context.players, ref)) return ref;
  const card = context?.cards?.get(ref);
  if (!card || typeof card !== "object" || Array.isArray(card)) return undefined;
  if (typeof card.ctl === "string" && card.ctl) return card.ctl;
  if (typeof card.owner === "string" && card.owner) return card.owner;
  return undefined;
}

function allocationModeFromRecord(value: Record<string, JsonValue>): NativeAllocationMode | undefined {
  const raw = typeof value.allocation_kind === "string" ? value.allocation_kind
    : typeof value.native_allocation_mode === "string" ? value.native_allocation_mode
      : typeof value.allocation_mode === "string" ? value.allocation_mode
        : "";
  const normalized = raw.trim().toLowerCase();
  if (normalized === "split_amount" || normalized === "splitamount") return "split_amount";
  if (normalized === "each_target" || normalized === "eachtarget") return "each_target";
  if (value[SPLIT_AMOUNT_FIELD] !== undefined) return "split_amount";
  if (value[EACH_TARGET_FIELD] !== undefined) return "each_target";
  return undefined;
}

/** Detect `SplitAmount` vs `EachTarget` allocation mode on a form field. */
export function nativeAllocationMode(field: ChoiceForm["fields"][number]): NativeAllocationMode | undefined {
  return allocationModeFromRecord(field) ?? allocationModeFromRecord(record(field.schema));
}

function validateSplitAmountMap(
  rawShares: JsonValue | undefined,
  allRefs: readonly string[],
  spec: Record<string, JsonValue>,
  errors: string[],
): void {
  if (rawShares === undefined && allRefs.length === 0) return;
  if (!rawShares || typeof rawShares !== "object" || Array.isArray(rawShares)) {
    errors.push("Assign a split amount to each selected target.");
    return;
  }
  const shareEntries = Object.entries(rawShares);
  const chosenSet = new Set(allRefs);
  if (shareEntries.some(([ref]) => !chosenSet.has(ref)) || shareEntries.length !== chosenSet.size) {
    errors.push("Assign split amounts to every selected target only.");
    return;
  }
  const minPerTarget = asNonNegativeSafeInt(spec.min_per_target) ?? 1;
  const minTotal = asNonNegativeSafeInt(spec.min_total);
  const maxTotal = asNonNegativeSafeInt(spec.max_total) ?? asNonNegativeSafeInt(spec.total);
  let assigned = 0;
  for (const [, amount] of shareEntries) {
    if (typeof amount !== "number" || !Number.isSafeInteger(amount) || amount < minPerTarget) {
      errors.push(`Assign at least ${minPerTarget} to each selected target.`);
      return;
    }
    assigned += amount;
  }
  if (minTotal !== undefined && assigned < minTotal) {
    errors.push(`Assign at least ${minTotal} in total.`);
  } else if (maxTotal !== undefined && assigned > maxTotal) {
    errors.push(`Assign at most ${maxTotal} in total.`);
  } else if (minTotal === undefined && maxTotal !== undefined && spec.up_to !== true && assigned !== (allRefs.length ? maxTotal : 0)) {
    errors.push(`Assign exactly ${maxTotal} in total.`);
  }
}

function validateEachTargetMap(
  rawShares: JsonValue | undefined,
  allRefs: readonly string[],
  spec: Record<string, JsonValue>,
  errors: string[],
): void {
  if (rawShares === undefined) return;
  if (!rawShares || typeof rawShares !== "object" || Array.isArray(rawShares)) {
    errors.push("Provide an integer amount for each selected target.");
    return;
  }
  const fixedAmount = asNonNegativeSafeInt(spec.amount);
  const chosenSet = new Set(allRefs);
  for (const [ref, amount] of Object.entries(rawShares)) {
    if (!chosenSet.has(ref)) {
      errors.push("Each-target amounts may only reference selected targets.");
      return;
    }
    if (typeof amount !== "number" || !Number.isSafeInteger(amount) || amount < 0) {
      errors.push("Each-target amount must be a non-negative whole number.");
      return;
    }
    if (fixedAmount !== undefined && amount !== fixedAmount) {
      errors.push(`Each selected target must receive exactly ${fixedAmount}.`);
      return;
    }
  }
}

/** Validate `distinct_controllers`, `globally_distinct`, `up_to`, `SplitAmount`, `EachTarget`, and divided damage/counter allocations fail-closed. */
export function nativeTargetAllocationIssues(
  form: ChoiceForm,
  values: ChoiceValues,
  context?: NativeValidationContext,
): string[] {
  const errors: string[] = [];
  for (const field of form.fields) {
    const name = typeof field.name === "string" ? field.name : "";
    if (field.control === "integer" && SHARE_SLOT_PATTERN.test(name)) {
      const value = values[name];
      const title = typeof field.label === "string" && field.label.trim() ? field.label.trim() : name;
      if (value === undefined && field.required !== true) continue;
      if (typeof value !== "number" || !Number.isSafeInteger(value)) {
        errors.push(`${title}: enter a whole number.`);
        continue;
      }
      const min = asNonNegativeSafeInt(field.minimum);
      const max = asNonNegativeSafeInt(field.maximum);
      if (min !== undefined && value < min) errors.push(`${title}: minimum is ${min}.`);
      if (max !== undefined && value > max) errors.push(`${title}: maximum is ${max}.`);
      continue;
    }
    if (field.control !== "targets") continue;
    const schema = record(field.schema);
    const targetMap = record(values[name || "targets"]);
    const modeSchemas = record(schema.mode_schemas);
    const groups = Object.keys(modeSchemas).length
      ? list(values.modes).flatMap(mode => list(record(modeSchemas[String(mode)]).groups).map(record))
      : list(schema.groups).map(record);

    const globallyDistinct = schema.globally_distinct === true;
    const seenGlobal = new Set<string>();
    const allRefs: string[] = [];
    for (const group of groups) {
      const groupId = typeof group.id === "string" && group.id ? group.id : "target";
      const refs = asOptionRefList(targetMap[groupId]);
      if (globallyDistinct) {
        if (refs.some(ref => seenGlobal.has(ref))) {
          errors.push("Targets must be distinct across all groups.");
        }
        for (const ref of refs) seenGlobal.add(ref);
      }
      if (group.distinct_controllers === true && refs.length > 1) {
        const controllers = new Set<string>();
        for (const ref of refs) {
          const ctl = controllerOfRef(ref, context);
          if (!ctl) {
            errors.push("Cannot verify distinct controllers for all selected targets.");
            break;
          }
          if (controllers.has(ctl)) {
            errors.push("Each selected target must have a different controller.");
            break;
          }
          controllers.add(ctl);
        }
      }
      allRefs.push(...refs);
    }

    if (schema.distinct_controllers === true && allRefs.length > 1) {
      const controllers = new Set<string>();
      for (const ref of allRefs) {
        const ctl = controllerOfRef(ref, context);
        if (!ctl) {
          errors.push("Cannot verify distinct controllers for all selected targets.");
          break;
        }
        if (controllers.has(ctl)) {
          errors.push("Each selected target must have a different controller.");
          break;
        }
        controllers.add(ctl);
      }
    }

    const allocationMode = nativeAllocationMode(field);
    if (allocationMode === "split_amount") {
      const splitSpec = record(schema[SPLIT_AMOUNT_FIELD]);
      validateSplitAmountMap(values[SPLIT_AMOUNT_FIELD] ?? values[DAMAGE_ALLOCATION_FIELD], allRefs, splitSpec, errors);
      continue;
    }
    if (allocationMode === "each_target") {
      const eachSpec = record(schema[EACH_TARGET_FIELD]);
      validateEachTargetMap(values[EACH_TARGET_FIELD], allRefs, eachSpec, errors);
      continue;
    }

    const isCounters = schema[COUNTER_ALLOCATION_FIELD] !== undefined;
    const allocField = isCounters ? COUNTER_ALLOCATION_FIELD : DAMAGE_ALLOCATION_FIELD;
    if (schema[allocField] === undefined) continue;
    const rawShares = values[allocField];
    if (rawShares === undefined && allRefs.length === 0) continue;
    if (rawShares !== undefined && (!rawShares || typeof rawShares !== "object" || Array.isArray(rawShares))) {
      errors.push(isCounters ? "Assign counter amounts to each target." : "Assign damage amounts to each target.");
      continue;
    }
    const allocation = selectedTargetAllocation(field, values);
    if (!allocation) {
      if (isCounters && record(schema[COUNTER_ALLOCATION_FIELD]).schema_version === 3) {
        errors.push("The counter limit is unavailable. Refresh the current choice.");
      }
      continue;
    }
    const { total, upTo, shares } = allocation;
    const shareEntries = Object.entries(shares);
    const chosenSet = new Set(allRefs);
    if (shareEntries.some(([ref]) => !chosenSet.has(ref)) || shareEntries.length !== chosenSet.size) {
      errors.push(isCounters ? "Assign counters to every selected target only." : "Assign damage to every selected target only.");
      continue;
    }
    let assigned = 0;
    let invalidAmount = false;
    for (const [, amount] of shareEntries) {
      if (typeof amount !== "number" || !Number.isSafeInteger(amount) || amount < 1) {
        invalidAmount = true;
        break;
      }
      assigned += amount;
    }
    if (invalidAmount) {
      errors.push(isCounters ? "Assign at least 1 counter to each selected target." : "Assign at least 1 damage to each selected target.");
    } else if (upTo ? assigned > total : assigned !== (allRefs.length ? total : 0)) {
      errors.push(
        upTo
          ? `Assign at most ${total} ${isCounters ? "counters" : "damage"} in total.`
          : `Assign exactly ${total} ${isCounters ? "counters" : "damage"} in total.`,
      );
    }
  }
  return errors;
}

/** Combine native library partition, multi-mode, cost slot, and target allocation validation checks. */
export function nativeChoiceValidationIssues(
  form: ChoiceForm,
  values: ChoiceValues,
  context?: NativeValidationContext,
): string[] {
  return dedupeErrors(
    libraryPartitionIssues(form, values),
    nativeMultiModeIssues(form, values),
    nativeCostSlotIssues(form, values),
    nativeTargetAllocationIssues(form, values, context),
  );
}

function decisionMatchTokens(decision: Pick<Decision, "kind" | "ctx"> | null | undefined): {
  kind: string;
  op: string;
  slot: string;
  combined: string;
} {
  const kind = (decision?.kind ?? "").trim().toLowerCase();
  const op = typeof decision?.ctx.operation === "string" ? decision.ctx.operation.trim().toLowerCase() : "";
  const slot = typeof decision?.ctx.slot === "string" ? decision.ctx.slot.trim().toLowerCase() : "";
  return { kind, op, slot, combined: `${kind} ${op} ${slot}` };
}

/** Identify `battle_protector` SBA and entry protector prompts. */
export function isBattleProtectorDecision(
  decision: Pick<Decision, "kind" | "ctx"> | null | undefined,
): boolean {
  const { kind, op, slot } = decisionMatchTokens(decision);
  return Boolean(decision && (
    kind === "state.battle_protector"
    || kind === "battle.enter_protector"
    || kind === "battle_protector"
    || op === "battle_protector"
    || slot === "battle_protector"
  ));
}

/** Identify `ChooseSiegeMode` entry/choice prompts. */
export function isChooseSiegeModeDecision(
  decision: Pick<Decision, "kind" | "ctx"> | null | undefined,
): boolean {
  const { kind, op, slot } = decisionMatchTokens(decision);
  return Boolean(decision && (
    kind === "choose_siege_mode"
    || kind === "choosesiegemode"
    || kind === "battle.siege_mode"
    || kind === "siege.mode"
    || op === "choose_siege_mode"
    || op === "choosesiegemode"
    || op === "siege_mode"
    || slot === "siege_mode"
  ));
}

/** Identify `OfferOptionalManaPayment` (including echo and conditional counter payment prompts). */
export function isOfferOptionalManaPaymentDecision(
  decision: Pick<Decision, "kind" | "ctx"> | null | undefined,
): boolean {
  const { kind, op, slot } = decisionMatchTokens(decision);
  return Boolean(decision && (
    kind === "offer_optional_mana_payment"
    || kind === "offeroptionalmanapayment"
    || kind === "optional_mana_payment"
    || kind === "optional_mana"
    || kind === "echo"
    || kind === "conditional_counter"
    || op === "offer_optional_mana_payment"
    || op === "offeroptionalmanapayment"
    || op === "optional_mana_payment"
    || op === "optional_mana"
    || slot === "optional_mana"
    || slot === "optional_mana_pay"
    || slot === "optional_mana_payment"
  ));
}

/** Identify `ReanimateTargets` prompts. */
export function isReanimateTargetsDecision(
  decision: Pick<Decision, "kind" | "ctx"> | null | undefined,
): boolean {
  const { kind, op, slot } = decisionMatchTokens(decision);
  return Boolean(decision && (
    kind === "reanimate_targets"
    || kind === "reanimatetargets"
    || op === "reanimate_targets"
    || op === "reanimatetargets"
    || op === "reanimate"
    || slot === "reanimate_targets"
    || slot === "reanimate_target"
  ));
}

/** Identify `MadnessCastChoice` prompts. */
export function isMadnessCastChoiceDecision(
  decision: Pick<Decision, "kind" | "ctx"> | null | undefined,
): boolean {
  const { kind, op, slot } = decisionMatchTokens(decision);
  return Boolean(decision && (
    kind === "madness_cast_choice"
    || kind === "madnesscastchoice"
    || kind === "madness"
    || op === "madness_cast_choice"
    || op === "madnesscastchoice"
    || slot === "madness_cast"
    || slot === "madness_cast_choice"
  ));
}

/** Identify `SplitAmount` allocation prompts. */
export function isSplitAmountDecision(
  decision: Pick<Decision, "kind" | "ctx"> | null | undefined,
): boolean {
  const { kind, op, slot } = decisionMatchTokens(decision);
  const mode = typeof decision?.ctx.allocation_mode === "string"
    ? decision.ctx.allocation_mode.trim().toLowerCase()
    : "";
  return Boolean(decision && (
    kind === "split_amount"
    || kind === "splitamount"
    || op === "split_amount"
    || op === "splitamount"
    || slot === "split_amount"
    || mode === "split_amount"
    || mode === "splitamount"
  ));
}

/** Identify `EachTarget` allocation prompts. */
export function isEachTargetDecision(
  decision: Pick<Decision, "kind" | "ctx"> | null | undefined,
): boolean {
  const { kind, op, slot } = decisionMatchTokens(decision);
  const mode = typeof decision?.ctx.allocation_mode === "string"
    ? decision.ctx.allocation_mode.trim().toLowerCase()
    : "";
  return Boolean(decision && (
    kind === "each_target"
    || kind === "eachtarget"
    || op === "each_target"
    || op === "eachtarget"
    || slot === "each_target"
    || mode === "each_target"
    || mode === "eachtarget"
  ));
}

/** Identify `Transform` prompts. */
export function isTransformDecision(
  decision: Pick<Decision, "kind" | "ctx"> | null | undefined,
): boolean {
  const { kind, op, slot } = decisionMatchTokens(decision);
  return Boolean(decision && (
    kind === "transform"
    || op === "transform"
    || slot === "transform"
    || slot === "transform_target"
  ));
}

/** Identify `ReturnLinkedExiled` prompts. */
export function isReturnLinkedExiledDecision(
  decision: Pick<Decision, "kind" | "ctx"> | null | undefined,
): boolean {
  const { kind, op, slot } = decisionMatchTokens(decision);
  return Boolean(decision && (
    kind === "return_linked_exiled"
    || kind === "returnlinkedexiled"
    || op === "return_linked_exiled"
    || op === "returnlinkedexiled"
    || slot === "linked_exiled"
    || slot === "return_linked_exiled"
  ));
}

/** Identify `CreateTokenCopy` prompts. */
export function isCreateTokenCopyDecision(
  decision: Pick<Decision, "kind" | "ctx"> | null | undefined,
): boolean {
  const { kind, op, slot } = decisionMatchTokens(decision);
  return Boolean(decision && (
    kind === "create_token_copy"
    || kind === "createtokencopy"
    || op === "create_token_copy"
    || op === "createtokencopy"
    || slot === "copy_target"
    || slot === "token_copy_target"
    || slot === "create_token_copy"
  ));
}

/** Classify `choose_cards_apnap` sub-operations without exposing hidden opponent hand content. */
export function chooseCardsApnapKind(
  decision: Pick<Decision, "kind" | "ctx"> | null | undefined,
): NativeApnapSubKind | undefined {
  if (!decision) return undefined;
  const { kind, op } = decisionMatchTokens(decision);
  if (kind !== "choose_cards_apnap" && kind !== "choosecardsapnap" && !op.startsWith("choose_cards_apnap") && !op.startsWith("choosecardsapnap")) {
    return undefined;
  }
  const hint = `${op} ${typeof decision.ctx.mode === "string" ? decision.ctx.mode : ""} ${typeof decision.ctx.zone === "string" ? decision.ctx.zone : ""}`.toLowerCase();
  if (hint.includes("discard")) return "discard";
  if (hint.includes("sac")) return "sacrifice";
  if (hint.includes("exile")) return "exile";
  if (hint.includes("hand") || hint.includes("inspect") || hint.includes("reveal")) return "hand_inspection";
  return "generic";
}

export function isWardDecision(decision: Pick<Decision, "kind" | "ctx"> | null | undefined): boolean {
  const { kind, op } = decisionMatchTokens(decision);
  return Boolean(decision && (op.includes("ward") || kind.includes("ward")));
}

export function isAttackTaxDecision(decision: Pick<Decision, "kind" | "ctx"> | null | undefined): boolean {
  const { kind, op } = decisionMatchTokens(decision);
  return Boolean(decision && (op.includes("attack_tax") || op.includes("attacktax") || kind.includes("attack_tax") || kind.includes("attacktax")));
}

export function isSoulbondDecision(decision: Pick<Decision, "kind" | "ctx"> | null | undefined): boolean {
  const { kind, op } = decisionMatchTokens(decision);
  return Boolean(decision && (op.includes("soulbond") || kind.includes("soulbond")));
}

export function isReplacementOrderDecision(decision: Pick<Decision, "kind" | "ctx"> | null | undefined): boolean {
  const { kind, op } = decisionMatchTokens(decision);
  return Boolean(decision && (
    kind === "replacement.order"
    || kind.startsWith("replacement.order.")
    || kind === "replacement.damage"
    || kind === "replacement.destruction"
    || kind === "replacement.zone"
    || op === "replacement_order"
  ));
}

export function isAttachmentSetDecision(decision: Pick<Decision, "kind" | "ctx"> | null | undefined): boolean {
  const { kind, op } = decisionMatchTokens(decision);
  return Boolean(decision && (
    op.includes("ardenn")
    || op.includes("move_attachment")
    || op.includes("controlled_attachment")
    || kind === "attachment.move_set"
    || kind === "controlled_attachment_set"
  ));
}

/** Classify any supported Sweep #2 / native prompt family onto a strict union. */
export function classifyNativePromptFamily(
  decision: Pick<Decision, "kind" | "ctx"> | null | undefined,
): NativePromptFamily | undefined {
  if (!decision) return undefined;
  if (isChooseSiegeModeDecision(decision)) return "choose_siege_mode";
  if (isBattleProtectorDecision(decision)) return "battle_protector";
  if (chooseCardsApnapKind(decision)) return "choose_cards_apnap";
  if (isMadnessCastChoiceDecision(decision)) return "madness_cast_choice";
  if (isOfferOptionalManaPaymentDecision(decision)) return "offer_optional_mana_payment";
  if (isReanimateTargetsDecision(decision)) return "reanimate_targets";
  if (isSplitAmountDecision(decision)) return "split_amount";
  if (isEachTargetDecision(decision)) return "each_target";
  if (isTransformDecision(decision)) return "transform";
  if (isReturnLinkedExiledDecision(decision)) return "return_linked_exiled";
  if (isCreateTokenCopyDecision(decision)) return "create_token_copy";
  if (isAttackTaxDecision(decision)) return "attack_tax";
  if (isWardDecision(decision)) return "ward";
  if (isSoulbondDecision(decision)) return "soulbond";
  if (isReplacementOrderDecision(decision)) return "replacement_order";
  if (isAttachmentSetDecision(decision)) return "attachment_set";
  return undefined;
}

/** Return the compact badge label for a classified native prompt family. */
export function nativePromptFamilyBadge(family: NativePromptFamily | undefined): string {
  return family ? NATIVE_PROMPT_FAMILY_BADGES[family] : "";
}

/** Read the count of hidden/redacted cards on an APNAP hand-inspection decision without revealing identities. */
export function nativeApnapRedactedCount(
  decision: Pick<Decision, "kind" | "ctx"> | null | undefined,
): number {
  const count = asNonNegativeSafeInt(decision?.ctx.redacted_preview_count);
  return count ?? 0;
}

/** Read public AttackTax totals/scope from a decision context without leaking hidden state. */
export function nativeAttackTaxSummary(
  decision: Pick<Decision, "kind" | "ctx"> | null | undefined,
): NativeAttackTaxSummary | undefined {
  if (!decision) return undefined;
  const taxAmount = asNonNegativeSafeInt(decision.ctx.tax_amount);
  const perAttacker = asNonNegativeSafeInt(decision.ctx.per_attacker);
  const scope = typeof decision.ctx.tax_scope === "string" && decision.ctx.tax_scope.trim()
    ? decision.ctx.tax_scope.trim()
    : typeof decision.ctx.scope === "string" && decision.ctx.scope.trim()
      ? decision.ctx.scope.trim()
      : undefined;
  if (taxAmount === undefined && perAttacker === undefined && !scope) return undefined;
  return { taxAmount, perAttacker, scope };
}

/** Format a public mana cost from decision context (`price`, `mana_cost`, or `mana`). */
export function nativeDecisionManaCostLabel(
  decision: Pick<Decision, "kind" | "ctx"> | null | undefined,
): string {
  if (!decision) return "";
  for (const key of ["mana_cost", "price", "mana"] as const) {
    const raw = decision.ctx[key];
    if (typeof raw === "string" && raw.trim()) return raw.trim();
    if (raw && typeof raw === "object" && !Array.isArray(raw)) {
      const genericVal = raw.generic;
      const coloredVal = raw.colored;
      const generic = typeof genericVal === "number" && Number.isSafeInteger(genericVal) && genericVal >= 0
        ? String(genericVal)
        : typeof genericVal === "string" && CANONICAL_UINT_PATTERN.test(genericVal)
          ? genericVal
          : undefined;
      if (generic !== undefined && Array.isArray(coloredVal) && coloredVal.length === 6) {
        const colored = coloredVal.map(entry => typeof entry === "number" && Number.isSafeInteger(entry) && entry >= 0 ? entry : 0);
        const formatted = formatNativeManaPrice({
          generic,
          colored: [colored[0], colored[1], colored[2], colored[3], colored[4], colored[5]],
        });
        return formatted || "{0}";
      }
    }
  }
  return "";
}

/** Resolve crisp headings for native decisions when the generic heading would otherwise be ambiguous. */
export function nativeDecisionHeading(
  decision: Pick<Decision, "kind" | "ctx"> | null | undefined,
): string {
  if (!decision) return "";
  if (isChooseSiegeModeDecision(decision)) return "Choose siege mode";
  if (isBattleProtectorDecision(decision)) return "Choose a battle protector";
  if (isMadnessCastChoiceDecision(decision)) return "Cast for madness?";
  if (isOfferOptionalManaPaymentDecision(decision)) return "Pay optional mana cost?";
  if (isReanimateTargetsDecision(decision)) return "Choose targets to reanimate";
  if (isSplitAmountDecision(decision)) return "Split amount among targets";
  if (isEachTargetDecision(decision)) return "Confirm amount for each target";
  if (isTransformDecision(decision)) return "Transform permanent";
  if (isReturnLinkedExiledDecision(decision)) return "Return linked exiled cards";
  if (isCreateTokenCopyDecision(decision)) return "Create token copy";
  if (isWardDecision(decision)) return "Pay ward cost?";
  if (isAttackTaxDecision(decision)) return "Pay attack tax?";
  if (isSoulbondDecision(decision)) return "Pair with soulbond?";
  if (isReplacementOrderDecision(decision)) return "Choose replacement order";
  if (isAttachmentSetDecision(decision)) return "Move controlled attachments";
  const op = typeof decision.ctx.operation === "string" ? decision.ctx.operation : "";
  if (op === "explore") return "Explore";
  if (op === "private_selection") return "Choose cards";
  const apnap = chooseCardsApnapKind(decision);
  if (apnap) {
    switch (apnap) {
      case "discard": return "Choose cards to discard";
      case "sacrifice": return "Choose permanents to sacrifice";
      case "exile": return "Choose cards to exile";
      case "hand_inspection": return "Inspect hand and choose cards";
      case "generic": return "Choose cards (APNAP order)";
    }
  }
  return "";
}

/** Resolve descriptive detail text for native SBA and domain prompts. */
export function nativeDecisionDetail(
  decision: Pick<Decision, "kind" | "ctx"> | null | undefined,
): string {
  if (!decision) return "";
  if (typeof decision.ctx.instruction === "string" && decision.ctx.instruction.trim()) {
    return decision.ctx.instruction.trim();
  }
  if (isChooseSiegeModeDecision(decision)) {
    return "Choose the Siege mode and eligible protector for this battle.";
  }
  if (isBattleProtectorDecision(decision)) {
    return "Choose an eligible player to protect this battle.";
  }
  if (isMadnessCastChoiceDecision(decision)) {
    const mana = nativeDecisionManaCostLabel(decision);
    return mana
      ? `Cast the exiled card for its madness cost (${mana}), or put it into your graveyard.`
      : "Cast the exiled card for its madness cost, or put it into your graveyard.";
  }
  if (isOfferOptionalManaPaymentDecision(decision)) {
    const mana = nativeDecisionManaCostLabel(decision);
    return mana
      ? `Pay ${mana} to apply the optional effect, or decline.`
      : "Pay the optional mana cost to apply the effect, or decline.";
  }
  if (isReanimateTargetsDecision(decision)) {
    const tapped = decision.ctx.tapped === true;
    return tapped
      ? "Choose the target card(s) to return to the battlefield tapped."
      : "Choose the target card(s) to return from the graveyard to the battlefield.";
  }
  if (isSplitAmountDecision(decision)) {
    return "Distribute the total amount among the selected targets.";
  }
  if (isEachTargetDecision(decision)) {
    const amount = asNonNegativeSafeInt(decision.ctx.amount);
    return amount !== undefined
      ? `Apply ${amount} to each selected target.`
      : "Review the amount applied to each selected target.";
  }
  if (isTransformDecision(decision)) {
    return "Choose or confirm the permanent to transform.";
  }
  if (isReturnLinkedExiledDecision(decision)) {
    const tapped = decision.ctx.tapped === true;
    return tapped
      ? "Return the cards exiled with this source tapped."
      : "Return the cards exiled with this source to their destination.";
  }
  if (isCreateTokenCopyDecision(decision)) {
    const amount = asNonNegativeSafeInt(decision.ctx.amount);
    return amount !== undefined && amount > 1
      ? `Create ${amount} token copies of the selected permanent.`
      : "Create a token copy of the selected permanent.";
  }
  if (isWardDecision(decision)) {
    return "Pay the ward cost or the spell or ability will be countered.";
  }
  if (isAttackTaxDecision(decision)) {
    const tax = nativeAttackTaxSummary(decision);
    if (tax?.taxAmount !== undefined && tax.taxAmount > 0) {
      return `Pay {${tax.taxAmount}} total attack tax for your chosen attackers, or decline.`;
    }
    return "Pay the required cost for your chosen attackers, or decline.";
  }
  if (isSoulbondDecision(decision)) {
    return "Choose an eligible unpaired creature to pair, or decline.";
  }
  if (isReplacementOrderDecision(decision)) {
    return "Choose which replacement effect applies next.";
  }
  if (isAttachmentSetDecision(decision)) {
    return "Choose the controlled Auras and Equipment to move and their destination.";
  }
  const apnap = chooseCardsApnapKind(decision);
  if (apnap) {
    const redacted = nativeApnapRedactedCount(decision);
    switch (apnap) {
      case "discard": return "Choose the required cards from your hand to discard.";
      case "sacrifice": return "Choose the required permanents you control to sacrifice.";
      case "exile": return "Choose the required cards to exile.";
      case "hand_inspection":
        return redacted > 0
          ? `Choose cards from the revealed hand. ${redacted} unrevealed ${redacted === 1 ? "card remains" : "cards remain"} hidden.`
          : "Choose cards from the revealed hand. Unrevealed cards stay hidden.";
      case "generic": return "Players choose in active-player, nonactive-player order.";
    }
  }
  return typeof decision.ctx.prompt === "string" ? decision.ctx.prompt.trim() : "";
}

/** Return true when a projected face-down object must not expose a hidden identity. */
export function isUnauthorizedFaceDownCard(card: JsonValue | undefined, principal?: string): boolean {
  if (!card || typeof card !== "object" || Array.isArray(card)) return false;
  if (card.n === "?" || card.name === "?") return true;
  if (card.foretold === true && principal === "spectator") return true;
  const faceDown = card.fd === 1 || card.fd === true || card.face_down === true;
  if (!faceDown) return false;
  if (principal === "spectator") return true;
  const hasVisibleName = (typeof card.n === "string" && card.n.trim().length > 0)
    || (typeof card.name === "string" && card.name.trim().length > 0);
  return !hasVisibleName;
}

/** Safe public placeholder label for an unauthorized face-down object (Morph/Disguise/Cloak/Manifest/Foretell/Plot). */
export function faceDownPlaceholder(card: JsonValue | undefined): string {
  const row = record(card);
  if (row.foretold === true) return "Foretold card";
  return "Face-down card";
}

/** Strip hidden identity fields from an unauthorized face-down permanent before inspection/rendering. */
export function sanitizeFaceDownCard(card: JsonValue | undefined, principal?: string): JsonValue | undefined {
  if (!isUnauthorizedFaceDownCard(card, principal) || !card || typeof card !== "object" || Array.isArray(card)) {
    return card;
  }
  const safe: Record<string, JsonValue> = { n: "?" };
  for (const [key, value] of Object.entries(card)) {
    if (key === "fd_base" && value && typeof value === "object" && !Array.isArray(value)) {
      const safeBase: Record<string, JsonValue> = {};
      for (const [baseKey, baseVal] of Object.entries(value)) {
        if (PUBLIC_FD_BASE_KEYS.has(baseKey)) safeBase[baseKey] = baseVal;
      }
      if (Object.keys(safeBase).length > 0) safe.fd_base = safeBase;
      continue;
    }
    if (PUBLIC_FACE_DOWN_KEYS.has(key)) safe[key] = value;
  }
  return safe;
}

/** Return a privacy-safe card title that never exposes unrevealed face-down identity. */
export function safeCardTitle(
  card: JsonValue | undefined,
  principal: string | undefined,
  fallback = "Unavailable object",
): string {
  if (isUnauthorizedFaceDownCard(card, principal)) return faceDownPlaceholder(card);
  const row = record(card);
  const name = typeof row.n === "string" && row.n.trim() ? row.n.trim()
    : typeof row.name === "string" && row.name.trim() ? row.name.trim()
      : "";
  if (name === "?") return faceDownPlaceholder(card);
  return name || fallback;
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
    return formatNativeAttackAimLabel(ref, placeholder, card, principal) ?? placeholder;
  }
  if (projectedLabel?.trim() === "?") {
    return formatNativeAttackAimLabel(ref, "Face-down card") ?? "Face-down card";
  }
  const aimLabel = formatNativeAttackAimLabel(ref, projectedLabel, card, principal);
  if (aimLabel) return aimLabel;
  return isPlaceholderText(projectedLabel) ? "Unavailable object" : projectedLabel!.trim();
}

/** Format a Saga lore counter count as a Roman numeral chapter indicator (matching SceneCardAnchor). */
export function formatSagaChapterNumeral(lore: number): string {
  if (lore >= 0 && lore < SAGA_NUMERALS.length && Number.isSafeInteger(lore)) {
    return SAGA_NUMERALS[lore];
  }
  return String(Math.max(0, Math.floor(lore)));
}

/** Map a public `object_kind` / `kind` value onto a `NativeCopyKind` when the object is a copy. */
export function detectNativeCopyKind(card: Record<string, JsonValue>): NativeCopyKind | undefined {
  const objectKind = typeof card.object_kind === "string" ? card.object_kind.trim().toLowerCase() : "";
  const kind = typeof card.kind === "string" ? card.kind.trim().toLowerCase() : "";
  const candidate = objectKind || kind;
  if (candidate === "spell_copy") return "spell_copy";
  if (candidate === "card_copy") return "card_copy";
  if (candidate === "copy") return "copy";
  const trace = record(card.trace);
  if (card.copied === true || card.is_copy === true || trace.copied === true) return "copy";
  return undefined;
}

/** Return the human-readable badge label for a copy object kind. */
export function formatNativeObjectKindLabel(copyKind: NativeCopyKind | undefined): string | undefined {
  switch (copyKind) {
    case "spell_copy": return "Spell copy";
    case "card_copy": return "Card copy";
    case "copy": return "Copy";
    default: return undefined;
  }
}

function collectTypeText(
  card: Record<string, JsonValue>,
  display: Record<string, JsonValue>,
  definition: Record<string, JsonValue> | undefined,
): string {
  const parts: string[] = [];
  const push = (value: JsonValue | undefined) => {
    if (typeof value === "string" && value.trim()) parts.push(value.trim());
    else if (Array.isArray(value)) {
      for (const entry of value) {
        if (typeof entry === "string" && entry.trim()) parts.push(entry.trim());
      }
    }
  };
  push(display.type_line);
  push(display.types);
  push(card.t);
  push(card.type_line);
  push(card.card_types);
  push(card.subtypes);
  if (!parts.length && definition) {
    push(definition.t);
    push(definition.type_line);
    push(definition.card_types);
    push(definition.subtypes);
  }
  return parts.join(" ");
}

function normalizeKeywordBadgeLabel(raw: string): string {
  const trimmed = raw.trim();
  if (!trimmed) return "";
  return trimmed.charAt(0).toUpperCase() + trimmed.slice(1);
}

function isHighlightedNativeKeyword(keyword: string): boolean {
  const lower = keyword.trim().toLowerCase();
  if (NATIVE_KNOWN_KEYWORD_STEMS.has(lower)) return true;
  const stem = lower
    .replace(/^(annihilator|toxic|ward)\s+\d+$/, "$1")
    .replace(/^ward(?:\s|—|\{).*$/, "ward")
    .replace(/^(hexproof|protection)\s+from\s+.+$/, "$1");
  return NATIVE_KNOWN_KEYWORD_STEMS.has(stem);
}

/**
 * Extract privacy-safe display metadata for `Kindred`, `ObjectKind::Copy`,
 * Sweep #2 keywords (`Ward`, `Toxic`, `Infect`, `Wither`, `Split second`,
 * `Cascade`, `Storm`, `Shadow`, `Horsemanship`, etc.), `Saga` chapter
 * indicators, and `Battle` protector badges.
 *
 * Strictly never exposes hidden face-down / hand / library identity.
 */
export function extractNativeCardSurfaceMetadata(
  card: JsonValue | undefined,
  principal: string | undefined,
  definition?: Record<string, JsonValue>,
): NativeCardSurfaceMetadata | undefined {
  if (!card || typeof card !== "object" || Array.isArray(card)) return undefined;
  if (isUnauthorizedFaceDownCard(card, principal)) {
    const publicKeywords: string[] = [];
    if (typeof card.ward === "number" && Number.isSafeInteger(card.ward) && card.ward > 0) {
      publicKeywords.push(`Ward ${card.ward}`);
    }
    return {
      hiddenFaceDown: true,
      isKindred: false,
      isCopy: false,
      keywords: publicKeywords,
      highlightedKeywords: publicKeywords,
    };
  }

  const display = record(card.display_v1);
  const counters = record(card.ctr);
  const faceDown = card.fd === 1 || card.fd === true || card.face_down === true;
  const safeDef = !faceDown && card.n !== "?" && card.name !== "?" ? definition : undefined;
  const typeText = collectTypeText(card, display, safeDef);
  const isKindred = /\bkindred\b/i.test(typeText);
  const isBattle = /\bbattle\b/i.test(typeText);
  const isSaga = /\bsaga\b/i.test(typeText);

  const copyKind = detectNativeCopyKind(card);
  const copyLabel = formatNativeObjectKindLabel(copyKind);

  const keywordSource = display.keywords ?? card.k ?? card.keywords ?? safeDef?.k;
  const seenKeywords = new Set<string>();
  const keywords: string[] = [];
  if (Array.isArray(keywordSource)) {
    for (const entry of keywordSource) {
      if (typeof entry !== "string") continue;
      const label = normalizeKeywordBadgeLabel(entry);
      const key = label.toLowerCase();
      if (label && !seenKeywords.has(key)) {
        seenKeywords.add(key);
        keywords.push(label);
      }
    }
  }
  if (typeof card.ward === "number" && Number.isSafeInteger(card.ward) && card.ward > 0) {
    const hasWard = [...seenKeywords].some(k => k === "ward" || k.startsWith("ward "));
    if (!hasWard) {
      const wardLabel = `Ward ${card.ward}`;
      seenKeywords.add(wardLabel.toLowerCase());
      keywords.push(wardLabel);
    }
  }
  const highlightedKeywords = keywords.filter(isHighlightedNativeKeyword);

  const rawLore = asNonNegativeSafeInt(counters.lore)
    ?? asNonNegativeSafeInt(card.lore)
    ?? asNonNegativeSafeInt(card.lore_counters);
  const rawFinalChapter = asNonNegativeSafeInt(card.final_chapter)
    ?? asNonNegativeSafeInt(display.final_chapter)
    ?? asNonNegativeSafeInt(safeDef?.final_chapter);
  const finalChapter = rawFinalChapter !== undefined && rawFinalChapter > 0 ? rawFinalChapter : undefined;
  const saga: NativeSagaStatus | undefined = (isSaga || (rawLore !== undefined && rawLore > 0) || finalChapter !== undefined)
    ? (() => {
        const lore = rawLore ?? 0;
        return {
          lore,
          finalChapter,
          numeral: formatSagaChapterNumeral(lore),
          finalReady: finalChapter !== undefined && lore >= finalChapter,
        };
      })()
    : undefined;

  const protectorSeat = !card.phased_out && !faceDown
    ? (typeof card.protect === "string" && card.protect.trim()
      ? card.protect.trim()
      : typeof card.battle_protector === "string" && card.battle_protector.trim()
        ? card.battle_protector.trim()
        : undefined)
    : undefined;
  const defense = asNonNegativeSafeInt(counters.defense);
  const battle: NativeBattleProtectorBadge | undefined = (isBattle || protectorSeat)
    ? { seat: protectorSeat, defense, isBattle: isBattle || Boolean(protectorSeat) }
    : undefined;

  return {
    hiddenFaceDown: false,
    isKindred,
    isCopy: Boolean(copyKind),
    copyKind,
    copyLabel,
    keywords,
    highlightedKeywords,
    saga,
    battle,
  };
}

function normalizeCostSlotLabel(
  name: string,
  currentLabel: string,
  route: NativeCastRouteKind | undefined,
): string {
  if (!isGenericSlotLabel(currentLabel, name)) return currentLabel;
  const index = Number(name.slice(5)) + 1;
  if (route === "escape") return `Escape exile card ${index}`;
  if (route) return `${NATIVE_CAST_ROUTE_LABELS[route]} additional cost card ${index}`;
  return `Additional cost card ${index}`;
}

function normalizeSpecialSlotMeta(
  name: string,
  allocationMode?: NativeAllocationMode,
): { label: string; ordered?: true } | undefined {
  if (Object.hasOwn(KNOWN_NATIVE_SLOT_LABELS, name)) return KNOWN_NATIVE_SLOT_LABELS[name];
  const groupMatch = TARGET_GROUP_SLOT_PATTERN.exec(name);
  if (groupMatch) return { label: `Target group ${Number(groupMatch[1]) + 1}`, ordered: true };
  const shareMatch = SHARE_SLOT_PATTERN.exec(name);
  if (shareMatch) {
    const targetNum = Number(shareMatch[2]) + 1;
    const groupNum = Number(shareMatch[1]) + 1;
    if (allocationMode === "split_amount") {
      return { label: `Split amount for target ${targetNum} in group ${groupNum}` };
    }
    if (allocationMode === "each_target") {
      return { label: `Amount for target ${targetNum} in group ${groupNum}` };
    }
    return { label: `Damage for target ${targetNum} in group ${groupNum}` };
  }
  if (ADDON_SLOT_PATTERN.test(name)) return { label: `Additional payment ${Number(name.slice(6)) + 1}` };
  return undefined;
}

/** Normalize native runtime choice form metadata without mutating the issued form or wire values. */
export function normalizeNativeChoiceForm(
  form: ChoiceForm,
  options: {
    principal?: string;
    cards?: ReadonlyMap<string, JsonValue>;
    isEscape?: boolean;
    castRoute?: NativeCastRouteKind;
  } = {},
): ChoiceForm {
  const { principal, cards, isEscape = false } = options;
  const route = options.castRoute ?? (isEscape ? "escape" : undefined);
  const partitionPairs = findNativeLibraryPartitionPairs(form);
  const partitionMeta = new Map<string, { label: string; ordered?: true }>();
  for (const pair of partitionPairs) {
    partitionMeta.set(pair.top, { label: pair.topLabel, ordered: true });
    partitionMeta.set(pair.graveyard, {
      label: pair.graveyardLabel,
      ...(pair.secondaryOrdered ? { ordered: true as const } : {}),
    });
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
      const normalized = normalizeCostSlotLabel(name, currentLabel, route);
      if (normalized !== currentLabel) ensureCopy().label = normalized;
    } else {
      const special = normalizeSpecialSlotMeta(name, nativeAllocationMode(field));
      if (special) {
        if (isGenericSlotLabel(currentLabel, name)) ensureCopy().label = special.label;
        if (special.ordered && field.ordered !== true) ensureCopy().ordered = true;
      } else if (name === "mode" || field.native_payment_role === "mode") {
        const bounds = nativeModeSelectionBounds(field);
        if (bounds && bounds.max > 1 && (isGenericSlotLabel(currentLabel, name) || currentLabel === "Choose a mode")) {
          ensureCopy().label = bounds.exact
            ? `Choose ${bounds.min} modes`
            : bounds.min > 0
              ? `Choose ${bounds.min}–${bounds.max} modes`
              : `Choose up to ${bounds.max} modes`;
        }
      }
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
      const normalizedOptions = field.options.map((rawOption, idx) => {
        if (!rawOption || typeof rawOption !== "object" || Array.isArray(rawOption)) return rawOption;
        const rawValue = typeof rawOption.value === "string" ? rawOption.value : "";
        const rawLabel = typeof rawOption.label === "string" ? rawOption.label : undefined;
        const parsedAim = rawValue ? parseNativeAttackAimOption(rawValue) : undefined;
        const cardRef = parsedAim?.objectId
          ?? (typeof rawOption.target_ref === "string" && rawOption.target_ref ? rawOption.target_ref : rawValue);
        const card = cardRef ? cards?.get(cardRef) : undefined;
        let nextLabel: string | undefined;
        if (isUnauthorizedFaceDownCard(card, principal)) {
          const placeholder = faceDownPlaceholder(card);
          nextLabel = formatNativeAttackAimLabel(rawValue, placeholder, card, principal) ?? placeholder;
        } else if (parseNativeAttackAimOption(rawValue)) {
          nextLabel = formatNativeAttackAimLabel(rawValue, rawLabel);
        } else if (rawLabel && parseNativeAttackAimOption(rawLabel)) {
          nextLabel = formatNativeAttackAimLabel(rawLabel);
        } else if (rawLabel?.trim() === "?") {
          nextLabel = "Face-down card";
        } else if (REPEAT_MODE_PATTERN.test(rawValue) && (!rawLabel || rawLabel === rawValue || REPEAT_MODE_PATTERN.test(rawLabel))) {
          nextLabel = formatNativeModeLabel(rawValue, idx);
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
