import { useState } from "react";
import { DEFAULT_TABLE_PREFERENCES, type TablePreferences } from "../../tablePreferences";
import { PRIORITY_STOPS, type PriorityStop } from "../../tableAutomation";
import type { useTablePriorityLoop } from "../../useTablePriority";

export function useSessionSettings(guestId: string, tablePreferences: TablePreferences,
  setTablePreferences: (update: (value: TablePreferences) => TablePreferences) => void,
  priorityAutomation: ReturnType<typeof useTablePriorityLoop>["priorityAutomation"],
  setHandManuallyCollapsed: (value: boolean) => void, changeStops = setTablePreferences) {
  const priorityPreferences = { ...tablePreferences, ...priorityAutomation.stops };
  function updatePriorityStops(update: (current: TablePreferences) => TablePreferences) {
    const next = update(priorityPreferences);
    const added = PRIORITY_STOPS.find(({id}) => next.priorityStops.includes(id) && !priorityPreferences.priorityStops.includes(id));
    const scoped = Object.entries(next.seatPriorityStops).flatMap(([seat, steps]) =>
      PRIORITY_STOPS.filter(({id}) => steps.includes(id) && !priorityPreferences.seatPriorityStops[seat as "A"|"B"|"C"|"D"]?.includes(id))
        .map(option => "Seat " + seat + " · " + option.label));
    priorityAutomation.seekStop(added?.label ?? scoped[0]);
    if (!priorityAutomation.sync.negotiated) {
      changeStops(update);
      return;
    }
    priorityAutomation.updateMatchStops(current => {
      const next = update({ ...tablePreferences, ...current });
      return { priorityStops: next.priorityStops, seatPriorityStops: next.seatPriorityStops };
    });
  }

  function setTablePreference<K extends keyof TablePreferences>(
    key: K,
    value: TablePreferences[K],
  ) {
    if (key === "autoPass") {
      priorityAutomation.resetYield();
      priorityAutomation.releaseRetainedHold();
    }
    const update = (current: TablePreferences) => ({ ...current, [key]: value });
    if (key === "priorityStops" || key === "seatPriorityStops") updatePriorityStops(update);
    else if (key.startsWith("hold")) {
      const names: Partial<Record<keyof TablePreferences,string>> = {
        holdNewSpells:"New spell", holdNewAbilities:"New ability", holdOpponentAttacks:"Attack against you",
        holdTargetedCreatures:"Your creature targeted", holdCreatureCast:"Creature cast",
        holdOtherCast:"Noncreature spell", holdGraveyard:"Graveyard change", holdCounterableSpells:"Counter available",
      };
      priorityAutomation.seekStop(value ? names[key] : undefined, "event");
      changeStops(update);
    }
    else setTablePreferences(update);
  }

  function togglePriorityStop(stop: PriorityStop) {
    const selected = new Set(priorityPreferences.priorityStops);
    if (selected.has(stop)) selected.delete(stop);
    else selected.add(stop);
    setTablePreference("priorityStops", PRIORITY_STOPS.filter(({ id }) => selected.has(id)).map(({ id }) => id));
  }

  const handWidthKey = "null-priority:hand-width-manual:" + guestId;
  const [manualHandWidth, setManualHandWidth] = useState(() => {
    try { return localStorage.getItem(handWidthKey) === "true"; } catch { return false; }
  });

  function resizeHandWidth(width: number) {
    setManualHandWidth(true);
    try { localStorage.setItem(handWidthKey, "true"); } catch { /* Browser storage can be unavailable. */ }
    setTablePreference("handWidth", width);
  }

  function toggleHandWidthFit() {
    if (!manualHandWidth) {
      resizeHandWidth(76);
      return;
    }
    setManualHandWidth(false);
    try { localStorage.removeItem(handWidthKey); } catch { /* Browser storage can be unavailable. */ }
    setTablePreference("handWidth", 76);
  }

  function resetTablePreferences() {
    setManualHandWidth(false);
    try { localStorage.removeItem(handWidthKey); } catch { /* Browser storage can be unavailable. */ }
    priorityAutomation.resetYield();
    setHandManuallyCollapsed(false);
    if (changeStops !== setTablePreferences) {
      priorityAutomation.updateMatchStops(() => ({ priorityStops: [], seatPriorityStops: {} }));
      changeStops(() => DEFAULT_TABLE_PREFERENCES);
    }
    setTablePreferences((current) => ({
      ...DEFAULT_TABLE_PREFERENCES,
      rightRailOrder: [...DEFAULT_TABLE_PREFERENCES.rightRailOrder],
      laptopLayout: current.laptopLayout,
      phoneLayout: current.phoneLayout,
      spectatorLayout: current.spectatorLayout,
    }));
  }

  return { priorityPreferences, updatePriorityStops, setTablePreference, togglePriorityStop, manualHandWidth,
    resizeHandWidth, toggleHandWidthFit, resetTablePreferences };
}
