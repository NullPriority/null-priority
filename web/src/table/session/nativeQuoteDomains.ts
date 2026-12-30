import { executableChoices, type ChoiceValues } from "../../choices.ts";
import type { ChoiceForm, NativeQuoteDomainChange } from "../../generated/protocol";

export type NativeChoiceDependencies = Readonly<Record<string, readonly string[]>>;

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
