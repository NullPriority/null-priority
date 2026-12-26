import { useLayoutEffect, useMemo, useState } from "react";
import { parseTablePreferences, type TablePreferences } from "../../tablePreferences";
import { readStorageJson, writeStorageJson } from "../../storageUtils.ts";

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
  const choices = readStorageJson<Record<string, unknown> | null>(key, null, "session");
  return gameSelection({...parseTablePreferences(choices === null ? null : JSON.stringify(choices)),
    holdCreatureCast: choices?.holdCreatureCast === true, holdOtherCast: choices?.holdOtherCast === true});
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
    writeStorageJson(key, value, "session");
  }, [key, enabled, value]);
  function change(update: (before: TablePreferences) => TablePreferences) {
    setDraft(old => ({key, value: gameSelection(update({ ...account, ...(old.key === key ? old.value : initial) }))}));
  }
  return { preferences, change };
}
