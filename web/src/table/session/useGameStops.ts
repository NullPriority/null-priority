import { useLayoutEffect, useMemo, useState } from "react";
import { parseTablePreferences, type TablePreferences } from "../../tablePreferences";

export function stopPreset(value: TablePreferences) {
  const { priorityStops, seatPriorityStops, holdNewStack, holdNewSpells, holdNewAbilities,
    holdTargetedCreatures, holdOpponentAttacks, holdGraveyard, holdCounterableSpells } = value;
  return { priorityStops, seatPriorityStops, holdNewStack, holdNewSpells, holdNewAbilities,
    holdTargetedCreatures, holdOpponentAttacks, holdGraveyard, holdCounterableSpells };
}

function gameSelection(value: TablePreferences) {
  return { ...stopPreset(value), holdCreatureCast: !!value.holdCreatureCast, holdOtherCast: !!value.holdOtherCast };
}

function read(key: string) {
  try {
    const raw = sessionStorage.getItem(key);
    const choices = JSON.parse(raw ?? "{}");
    return gameSelection({...parseTablePreferences(raw),
      holdCreatureCast: choices?.holdCreatureCast === true, holdOtherCast: choices?.holdOtherCast === true});
  } catch { return gameSelection(parseTablePreferences(null)); }
}

// A saved preset is opt-in. Local event filters and non-negotiated phase
// stops survive a reload of this game only. The match still owns its
// revisioned phase stops and multi-tab conflict resolution.
export function useGameStops(gameId: string, guest: string, enabled: boolean, account: TablePreferences) {
  const key = "np:priority:v1:" + guest + ":" + gameId;
  const initial = useMemo(() => read(key), [key]);
  const [draft, setDraft] = useState({key, value: initial});
  const value = draft.key === key ? draft.value : initial;
  const preferences = useMemo(() => enabled ? { ...account, ...value } : account, [account, enabled, value]);
  useLayoutEffect(() => {
    if (!enabled) return;
    try { sessionStorage.setItem(key, JSON.stringify(value)); } catch { /* Keep this tab's in-memory selection. */ }
  }, [key, enabled, value]);
  function change(update: (before: TablePreferences) => TablePreferences) {
    setDraft(old => ({key, value: gameSelection(update({ ...account, ...(old.key === key ? old.value : initial) }))}));
  }
  return { preferences, change };
}
