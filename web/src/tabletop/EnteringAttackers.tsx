import { useState } from "react";
import { executableChoices, validateChoices, type ChoiceValues } from "../choices";
import type { LegalAction } from "../generated/protocol";
import type { ProjectedView } from "../protocol";
import type { CombatAim, CombatLink } from "../combatPresentation";
import type { CombatGuide } from "./MeridianCombat";
import { tableSeat } from "../SeatLabel";
import { enteringAttackPlan } from "./enteringAttackPlan";
import "./enteringAttackers.css";

const perPage = 4;
type Draft = { scope: string; active: number; values: Record<string, string> };
export type PendingAttackers = {
  tokens: { ref: string; number: number; target?: string }[];
  total: number; count: number; active: number; enabled: boolean;
  targets: string[]; choose: (index: number) => void; assign: (target: string) => void;
  label: (ref: string) => string;
};

export function useEnteringAttackers(view: ProjectedView | null, enabled: boolean,
  act: (action: LegalAction, choices: ChoiceValues) => boolean) {
  const [draft, update] = useState<Draft>();
  const [drag, preview] = useState<{ scope: string; ref: string }>();
  const decision = view?.decision;
  const plan = enteringAttackPlan(decision);
  if (!view || !decision?.cap || !decision.actor || !view.principal.startsWith("pilot:") || !plan) return;
  const { action, form, slots } = plan;
  const scope = JSON.stringify([view.principal, view.timeline, decision.id, decision.actor, decision.cap, action.id, slots]);
  const state = draft?.scope === scope ? draft : { scope, active: 0, values: {} as Record<string, string> };
  const values = state.values;
  const start = Math.floor(state.active / perPage) * perPage;
  const visible = slots.slice(start, start + perPage);
  const dragged = enabled && drag?.scope === scope && visible.find(slot => slot.ref === drag.ref);
  const current = dragged || slots[state.active];
  const count = Object.keys(values).length;
  const ready = count === slots.length && !validateChoices(form, { attacking: values }).length;
  function choose(active: number) {
    if (enabled && slots[active]) update({ scope, active, values });
  }
  function assign(from: string, target: string) {
    const slot = visible.find(row => row.ref === from);
    if (!enabled || !slot?.targets.includes(target)) return;
    const next = { ...values, [slot.key]: target };
    const open = slots.findIndex(row => !Object.hasOwn(next, row.key));
    update({ scope, active: open < 0 ? slots.indexOf(slot) : open, values: next });
  }
  function confirm() {
    if (enabled && ready) act(action, executableChoices(form, { attacking: values }));
  }
  const links: CombatLink[] = visible.flatMap(slot => values[slot.key] && slot !== dragged
    ? [{ from: slot.ref, to: values[slot.key], kind: "attack", staged: true }] : []);
  const aim: CombatAim | undefined = dragged ? { source: dragged.ref, destinations: dragged.targets } : undefined;
  const guide: CombatGuide = {
    kind: "attack", source: current.ref, focus: current.targets, visible: current.targets,
    assigned: Object.values(values),
    drag: enabled ? {
      scope, destinations: ref => visible.find(slot => slot.ref === ref)?.targets,
      preview: ref => preview(ref ? { scope, ref } : undefined), drop: assign,
    } : undefined,
  };
  const entering: Omit<PendingAttackers, "label"> = {
    tokens: visible.map((slot, i) => ({ ref: slot.ref, number: start + i + 1, target: values[slot.key] })),
    total: slots.length, count, active: state.active, enabled, choose,
    targets: current.targets, assign: target => assign(current.ref, target),
  };
  return { guide, entering, aim, confirm, ready, links, blocks: undefined, error: undefined,
    selection: { refs: current.targets, selected: [] as string[], select: entering.assign } };
}

export function EnteringAttackers({ group }: { group: PendingAttackers }) {
  const { tokens, total, count, active, choose, enabled } = group;
  const label = (target: string) => tableSeat(target) ? "Seat " + target : group.label(target);
  const first = tokens[0].number - 1;
  return <section className="entering-attackers" aria-label="Entering attackers">
    <div className="entering-instructions">
      <strong>Drag to attack</strong>
      <span role="status">{count} / {total}</span>
    </div>
    <div className="entering-slots">
      {total > perPage && <button type="button" aria-label="Previous attackers"
        disabled={!enabled || !first} onClick={() => choose(first - perPage)}>‹</button>}
      {tokens.map(({ ref, number, target }) => <button key={ref} type="button" disabled={!enabled}
        data-entering-attacker={ref} data-assigned-target={target} aria-pressed={active === number - 1}
        aria-label={"Attacker " + number + (target ? " · " + label(target) : " · Choose defender")}
        onClick={() => choose(number - 1)}>
        <b><svg viewBox="0 0 20 20" aria-hidden="true"><path d="M3 16 16 3M7 3h9v9M3 9l8 8" /></svg>{number}</b>
        <span>{target ? label(target) : "Aim"}</span>
      </button>)}
      {total > perPage && <button type="button" aria-label="Next attackers"
        disabled={!enabled || first + perPage >= total} onClick={() => choose(first + perPage)}>›</button>}
    </div>
    <details className="entering-alternatives">
      <summary>Defenders</summary>
      <div role="group" aria-label={"Defenders for attacker " + (active + 1)}>
        {group.targets.map((target, i) => <button type="button" key={target} disabled={!enabled}
          onClick={event => {
            group.assign(target);
            const menu = event.currentTarget.closest("details");
            if (menu) { menu.open = false; menu.querySelector("summary")?.focus(); }
          }}>{label(target)}{!tableSeat(target) && " · " + (i + 1)}</button>)}
      </div>
    </details>
  </section>;
}
