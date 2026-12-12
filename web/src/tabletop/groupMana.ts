import type { JsonValue, LegalAction } from "../generated/protocol";
import type { CardPlacement } from "./scene/boardLayout";
import type { GroupManaAction } from "./MeridianBattlefieldGroup";

export function meridianGroupMana(actions: readonly LegalAction[], disabled: boolean,
  submit: (action: LegalAction, choices: Record<string, JsonValue>) => boolean) {
  const bySource = new Map<string, LegalAction[]>();
  if (!disabled) for (const action of actions) {
    if (action.bulk_mana !== true || typeof action.source !== "string" || typeof action.ability !== "string") continue;
    const sourceActions = bySource.get(action.source) ?? [];
    sourceActions.push(action);
    bySource.set(action.source, sourceActions);
  }
  return {
    disabled,
    signature: (ref: string) => (bySource.get(ref) ?? []).map(action => String(action.ability)).sort().join("\n"),
    forPlacement(row: CardPlacement): GroupManaAction[] {
      if (!row.card || !row.stack) return [];
      return (bySource.get(row.card.id) ?? []).flatMap(action => {
        const refs = row.stack!.filter(card => bySource.get(card.id)?.some(other => other.ability === action.ability))
          .map(card => card.id);
        if (refs.length < 2) return [];
        return [{ id: String(action.ability), label: String(action.label ?? "Add mana"), refs, submit: picked => submit(action,
          picked.length === 1 ? {} : { mana_group_refs: [...picked] }) }];
      });
    },
  };
}
