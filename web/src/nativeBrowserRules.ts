/// <reference types="vite/client" />

import type { JsonValue, PatchOperation } from "./generated/protocol";

type DisplayRule = "roomFormat" | "statusLabel" | "gameOpenBlockLabel" | "draftKey";
export type ReferenceSelectionIssue = "cardinality" | "distinct" | "minimum" | "maximum" | "unavailable" | "subset" | "maximal";
type NativeModule = Partial<Record<DisplayRule, (value: string) => string | undefined>> & {
  default: () => Promise<unknown>;
  patchProjection?: (state: JsonValue, operations: PatchOperation[]) => JsonValue | undefined;
  remainsOfCapturedStack?: (captured: readonly string[], current: readonly string[]) => boolean | undefined;
  orderedTableSeats?: (seats: readonly string[], ownSeat: string) => string[] | undefined;
  isMandatorySelection?: (kind: string) => boolean | undefined;
  selectedPriorityStop?: (phase: string, step: string, firstStrike: boolean, damageStep: number,
    selected: readonly string[], nextIsMine: boolean, hasAttackers: boolean,
    stopIds: readonly string[], stopLabels: readonly string[]) => string | undefined;
  turnYieldProgress?: (scopeGame: string, scopeSeat: string, startedTurn: number,
    game: string, turn: number, activeSeat: string) => "inactive" | "passing" | "returned";
  priorityActivityHold?: (oldStack: readonly string[], newStack: readonly string[],
    oldGraveyard: string, newGraveyard: string, oldGraveyardStack: readonly string[], newGraveyardStack: readonly string[],
    holdStack: boolean, holdGraveyard: boolean) => string;
  referenceSelectionIssues?: (selected: string[], legal: string[], maximal: string[], distinct: boolean,
    minimum: number, maximum: number, cardinalities: Float64Array | undefined, subsetRefs: string[],
    subsetSizes: Uint32Array, subsetMaxima: Float64Array) => ReferenceSelectionIssue[] | undefined;
};

const artifact = "./generated/native-browser/quorune_browser_rules.js";
const loaders = (() => {
  try {
    return import.meta.glob<NativeModule>("./generated/native-browser/quorune_browser_rules.js");
  } catch {
    return {};
  }
})();
let rules: NativeModule | undefined;
let initialization: Promise<boolean> | undefined;
const unpairedSurrogate = /[\uD800-\uDFFF]/u;

export function initializeNativeBrowserRules(): Promise<boolean> {
  const load = loaders[artifact];
  if (!load) return (initialization ??= Promise.resolve(false));
  initialization ??= load().then(async (module) => {
    await module.default();
    rules = module;
    return true;
  }).catch(() => false);
  return initialization;
}

export function nativeDisplayRule(rule: DisplayRule, value: string): string | undefined {
  if (!initialization) void initializeNativeBrowserRules();
  // A JavaScript string may contain an unpaired UTF-16 surrogate.
  if (!nativeString(value)) return undefined;
  return rules?.[rule]?.(value);
}

function nativeString(value: unknown): value is string {
  return typeof value === "string" && !unpairedSurrogate.test(value);
}

function nativeStrings(values: readonly string[]): boolean {
  if (!Array.isArray(values) || Object.getPrototypeOf(values) !== Array.prototype) return false;
  // Iteration also checks sparse array positions, which Wasm expects as strings.
  for (const value of values) if (!nativeString(value)) return false;
  return true;
}

export function nativeRemainsOfCapturedStack(captured: readonly string[], current: readonly string[]): boolean | undefined {
  if (!initialization) void initializeNativeBrowserRules();
  if (!rules?.remainsOfCapturedStack || !nativeStrings(captured) || !nativeStrings(current)) return undefined;
  return rules.remainsOfCapturedStack(captured, current);
}

export function nativeOrderedTableSeats(seats: readonly string[], ownSeat: string): string[] | undefined {
  if (!initialization) void initializeNativeBrowserRules();
  if (!rules?.orderedTableSeats || !nativeString(ownSeat) || !nativeStrings(seats)) return undefined;
  return rules.orderedTableSeats(seats, ownSeat);
}

export function nativeMandatorySelection(kind: string): boolean | undefined {
  if (!initialization) void initializeNativeBrowserRules();
  if (!nativeString(kind)) return undefined;
  return rules?.isMandatorySelection?.(kind);
}

export function nativeSelectedPriorityStop(...args: Parameters<NonNullable<NativeModule["selectedPriorityStop"]>>): string | undefined {
  if (!initialization) void initializeNativeBrowserRules();
  const [phase, step, firstStrike, damageStep, selected, nextIsMine, hasAttackers, stopIds, stopLabels] = args;
  if (!rules?.selectedPriorityStop || !nativeString(phase) || !nativeString(step) || !nativeStrings(selected)
    || !nativeStrings(stopIds) || !nativeStrings(stopLabels) || typeof damageStep !== "number"
    || typeof firstStrike !== "boolean" || typeof nextIsMine !== "boolean" || typeof hasAttackers !== "boolean") return undefined;
  return rules.selectedPriorityStop(...args);
}

export function nativeTurnYieldProgress(...args: Parameters<NonNullable<NativeModule["turnYieldProgress"]>>) {
  if (!initialization) void initializeNativeBrowserRules();
  const [scopeGame, scopeSeat, startedTurn, game, turn, activeSeat] = args;
  if (!rules?.turnYieldProgress || !nativeString(scopeGame) || !nativeString(scopeSeat)
    || !nativeString(game) || !nativeString(activeSeat) || typeof startedTurn !== "number" || typeof turn !== "number") return undefined;
  return rules.turnYieldProgress(...args);
}

export function nativePriorityActivityHold(...args: Parameters<NonNullable<NativeModule["priorityActivityHold"]>>): string | undefined {
  if (!initialization) void initializeNativeBrowserRules();
  const [oldStack, newStack, oldGraveyard, newGraveyard, oldGraveyardStack, newGraveyardStack, holdStack, holdGraveyard] = args;
  if (!rules?.priorityActivityHold || !nativeStrings(oldStack) || !nativeStrings(newStack)
    || !nativeString(oldGraveyard) || !nativeString(newGraveyard) || !nativeStrings(oldGraveyardStack)
    || !nativeStrings(newGraveyardStack) || typeof holdStack !== "boolean" || typeof holdGraveyard !== "boolean") return undefined;
  return rules.priorityActivityHold(...args);
}

export function nativeReferenceSelectionIssues(
  selected: string[], legal: string[], maximal: string[], distinct: boolean, minimum: number, maximum: number,
  cardinalities: number[] | undefined, subsets: { refs: string[]; maximum: number }[],
): ReferenceSelectionIssue[] | undefined {
  if (!initialization) void initializeNativeBrowserRules();
  if (!rules?.referenceSelectionIssues || !nativeStrings(selected) || !nativeStrings(legal)
    || !nativeStrings(maximal) || !subsets.every(({ refs }) => nativeStrings(refs))) return undefined;
  return rules.referenceSelectionIssues(
    selected, legal, maximal, distinct, minimum, maximum,
    cardinalities === undefined ? undefined : Float64Array.from(cardinalities),
    subsets.flatMap(({ refs }) => refs), Uint32Array.from(subsets, ({ refs }) => refs.length),
    Float64Array.from(subsets, ({ maximum }) => maximum),
  );
}

export function nativeProjectionPatch(
  document: JsonValue,
  operations: PatchOperation[],
): JsonValue | undefined {
  if (!rules?.patchProjection
    || operations.some(({ path }) => typeof path !== "string" || unpairedSurrogate.test(path))) {
    return undefined;
  }
  return rules.patchProjection(document, operations);
}
