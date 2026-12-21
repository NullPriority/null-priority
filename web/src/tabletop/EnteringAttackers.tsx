import { useId, useState } from "react";
import { visibleCardImageUrl } from "../CardSurface";
import { PriorityButtonCluster } from "./PriorityButtonCluster";
import type { SceneCard, SceneSeat } from "./scene/boardLayout";
import type { JsonValue } from "../generated/protocol";
import { list, record, executableChoices, validateChoices, type ChoiceValues } from "../choices";
import type { LegalAction } from "../generated/protocol";
import type { ProjectedView } from "../protocol";
import type { CombatAim, CombatLink } from "../combatPresentation";
import type { CombatGuide } from "./MeridianCombat";
import { tableSeat } from "../SeatLabel";
import { enteringAttackPlan } from "./enteringAttackPlan";
import "./enteringAttackers.css";

type Draft = { scope: string; active: number; values: Record<string, string> };
export type PendingAttackers = {
  tokens: { ref: string; number: number; target?: string; face: ChoiceValues; image?: JsonValue }[];
  tokenArt: ProjectedView["tokenArt"];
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
  const dragged = enabled && drag?.scope === scope && slots.find(slot => slot.ref === drag.ref);
  const current = dragged || slots[state.active];
  const count = Object.keys(values).length;
  const ready = count === slots.length && !validateChoices(form, { attacking: values }).length;
  function choose(active: number) {
    if (enabled && slots[active]) update({ scope, active, values });
  }
  function assign(from: string, target: string) {
    const slot = slots.find(row => row.ref === from);
    if (!enabled || !slot?.targets.includes(target)) return;
    const next = { ...values, [slot.key]: target };
    const open = slots.findIndex(row => !Object.hasOwn(next, row.key));
    update({ scope, active: open < 0 ? slots.indexOf(slot) : open, values: next });
  }
  function confirm() {
    if (enabled && ready) act(action, executableChoices(form, { attacking: values }));
  }
  const links: CombatLink[] = slots.flatMap(slot => values[slot.key] && slot !== dragged
    ? [{ from: slot.ref, to: values[slot.key], kind: "attack", staged: true }] : []);
  const aim: CombatAim | undefined = dragged ? { source: dragged.ref, destinations: dragged.targets } : undefined;
  const guide: CombatGuide = {
    kind: "attack", source: current.ref, focus: [current.ref, ...current.targets], visible: [current.ref, ...current.targets],
    assigned: Object.values(values),
    drag: enabled ? {
      scope, destinations: ref => slots.find(slot => slot.ref === ref)?.targets,
      preview: ref => preview(ref ? { scope, ref } : undefined), drop: assign,
    } : undefined,
  };
  const previews = record(decision.ctx.attacker_previews);
  const publicCards = Object.values(record(view.state.players)).flatMap(player => list(record(player).bf)).map(record);
  const tokenArt = { ...view.tokenArt };
  const tokens = slots.map((slot, i) => {
    const face = record(previews[slot.key]);
    const identity = { ref: slot.ref, number: i + 1, target: values[slot.key] };
    if (typeof face.n !== "string" || face.n === "?" || face.fd || face.tok !== 1) return { ...identity, face: {} };
    if (face.copy_of) {
      // Use the same printing and match artwork as the visible original. The
      // preview stats come from the planned copy, never its live counters.
      const image = publicCards.find(row => row.id === face.copy_of && row.cid === face.cid
        && !row.fd && !row.phased_out && row.n === face.n);
      return image ? { ...identity, face, image } : { ...identity, face: {} };
    }
    if (typeof face.art_key === "string") tokenArt[slot.ref] = face.art_key;
    return { ...identity, face, image: { id: slot.ref, n: face.n, tok: 1 } };
  });
  const entering: Omit<PendingAttackers, "label"> = {
    tokens, tokenArt,
    total: slots.length, count, active: state.active, enabled, choose,
    targets: current.targets, assign: target => assign(current.ref, target),
  };
  return { guide, entering, aim, confirm, ready, links, blocks: undefined, error: undefined,
    selection: { refs: current.targets, selected: [] as string[], select: entering.assign } };
}

// Layout-only choices share the creature lane and its pager. They have no
// permanent reference and must never be sent through the card-action path.
export function withEnteringCreatures(seats: readonly SceneSeat[], local: string, group: PendingAttackers) {
  const cards = group.tokens.map(({ ref, number, target, face, image }): SceneCard => ({
    id: ref, tapped: face.tap === 1, name: typeof face.n === "string" ? face.n : "Token",
    stats: face.p != null && face.q != null ? String(face.p) + "/" + face.q : undefined,
    art: visibleCardImageUrl(image, "png", group, 976),
    fallbackArt: visibleCardImageUrl(image, "normal", group),
    pendingAttack: {
      number, target, active: number === group.active + 1, enabled: group.enabled,
      copyOf: typeof face.copy_of === "string" ? face.copy_of : undefined,
      defender: target && (tableSeat(target) ? "Seat " + target : group.label(target)),
    },
  }));
  return seats.map(seat => seat.id === local ? {
    ...seat, lanes: { ...seat.lanes, creatures: [...seat.lanes.creatures, ...cards] },
  } : seat);
}

export function EnteringAttackControls({ group, label, confirm, ready }: {
  group: Omit<PendingAttackers, "label">; label: PendingAttackers["label"]; confirm: () => void; ready: boolean;
}) {
  const id = useId();
  const token = group.tokens[group.active];
  return <div data-meridian-block-controls>
    <PriorityButtonCluster layout="block" secondary={
      <button type="button" popoverTarget={id} disabled={!group.enabled}>Defenders</button>
    } primary={
      <button type="button" data-testid="submit-choice" disabled={!ready || !group.enabled}
        onClick={confirm}>{ready ? "Confirm attacks" : "Assign attacks · " + group.count + "/" + group.total}</button>
    } />
    <div id={id} popover="auto" className="entering-alternatives"
      role="group" aria-label={"Defenders for attacker " + token.number}>
      <strong>{String(token.face.n ?? "Attacker")} · {token.number}</strong>
      {group.targets.map((target, i) => <button type="button" key={target} disabled={!group.enabled}
        onClick={event => {
          event.currentTarget.closest<HTMLElement>("[popover]")?.hidePopover();
          group.assign(target);
        }}>{tableSeat(target) ? "Seat " + target : label(target) + " · " + (i + 1)}</button>)}
    </div>
  </div>;
}
