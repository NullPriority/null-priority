import { useMemo, useState } from "react";
import {
  activeFields, initialModalChoices, list, record, selectedTargetAllocation, targetGroups,
  visibleTargetMaximum, type ChoiceValues,
} from "../choices";
import { stageTableObject } from "../PublicActionDraft";
import type { ProjectedView } from "../protocol";

// Resolve the issued stack reference, never the top item or a card with a matching
// name. Traces disappear when the source changes zones or is no longer public.
export function pendingTargetSource(view: ProjectedView) {
  const id = view.decision?.ctx.stack;
  if (typeof id !== "string" || !id) return "";
  const item = list(view.state.stack).map(record).find(row => row.id === id);
  if (!item) return "";
  const source = record(record(item.trace).source).ref;
  if ((item.kind === "triggered_ability" || item.kind === "activated_ability") && typeof source === "string"
      && Object.values(record(view.state.players)).some(player => list(record(player).bf).some(card => record(card).id === source))) {
    return source;
  }
  return id;
}

export type TargetDraft = {
  values: ChoiceValues;
  update: (values: ChoiceValues) => void;
  canAim?: boolean;
  needsTarget?: boolean;
};

// Some stack choices need the full dock for modes, allocations or additional
// fields. Give the dock and battlefield one draft. Only the dock may submit it.
export function usePendingTargets(view: ProjectedView | null, enabled: boolean) {
  const [draft, change] = useState<{ key: string; values: ChoiceValues }>();
  const decision = view?.decision;
  const action = decision?.kind === "semantic.target" && decision.legal_actions.length === 1
    ? decision.legal_actions[0] : undefined;
  const form = action?.form;
  const defaults = useMemo(() => form && initialModalChoices(form), [form]);
  if (!view?.principal.startsWith("pilot:") || !decision?.actor || !decision.cap || !decision.allow.includes("choose")
      || action?.action !== "choose" || form?.v !== 1 || form.variants || !defaults) return;
  const source = pendingTargetSource(view);
  if (!source) return;
  const key = JSON.stringify([view.principal, view.timeline, decision.id, decision.actor, decision.cap, source, action]);
  const values = draft?.key === key ? draft.values : defaults;
  const field = activeFields(form, values).find(field => field.control === "targets" && field.name === "targets");
  if (!field) return;
  const control: TargetDraft = { values, update(next) { if (enabled) change({ key, values: next }); } };
  const targets = record(values.targets);
  const groups = targetGroups(field, values).map(group => {
    const id = String(group.id || "target");
    return { id, field: "targets", label: String(group.label || "Targets"), group: id,
      minimum: Number(group.min ?? 1), maximum: visibleTargetMaximum(group),
      selected: list(targets[id]).map(String), refs: list(group.legal_refs).map(String),
      distinctFrom: list(group.different_from_groups) };
  });
  const active = groups.find(group => group.selected.length < group.minimum)
    ?? groups.find(group => group.selected.length < group.maximum) ?? groups[0];
  if (!active) return { control };
  const selected = groups.flatMap(group => group.selected);
  const unavailable = new Set(groups.filter(group => group !== active && (record(field.schema).globally_distinct === true
    || active.distinctFrom.includes(group.id) || group.distinctFrom.includes(active.id))).flatMap(group => group.selected));
  const full = active.selected.length >= active.maximum;
  const refs = active.refs.filter(ref => active.selected.includes(ref)
    || !unavailable.has(ref) && (!full || active.maximum === 1));
  const players = record(view.state.players);
  const legal = new Set(refs);
  control.canAim = Object.entries(players).some(([seat, player]) => legal.has(seat)
    || list(record(player).bf).some(card => legal.has(String(record(card).id))));
  control.needsTarget = groups.some(group => group.selected.length < group.minimum);
  const selection = { refs, selected, select(ref: string) {
    if (!enabled || !refs.includes(ref)) return;
    const next = stageTableObject(active, ref, values);
    const allocation = selectedTargetAllocation(field, values);
    if (allocation && next !== values) delete next[allocation.name];
    control.update(next);
  } };
  return { control, choice: { source, enabled, ref: full ? active.selected[0] : "", selection } };
}
