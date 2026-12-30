import { pendingTargetSource } from "./usePendingTargets";
import { useFightPairs } from "./useFightPairs";
import { ObjectMap } from "../ChoiceForm";
import { myriadCopyPlan } from "./enteringAttackPlan";
import { useState } from "react";
import { activeFields, executableChoices, list, record, targetGroups, validateChoices, type ChoiceValues } from "../choices";
import type { LegalAction } from "../generated/protocol";
import type { ProjectedView } from "../protocol";
import { tableSeat } from "../SeatLabel";
import { decisionHeading } from "../tablePresentation";
import { PriorityButtonCluster } from "./PriorityButtonCluster";
import "./boardChoice.css";

function boardOffer(view: ProjectedView) {
  const decision = view.decision;
  if (!decision?.cap || !decision.actor || !view.principal.startsWith("pilot:")) return;
  const players = record(view.state.players);
  const actions = decision.legal_actions;
  if (decision.kind === "trigger.nominate") {
    const refs = actions.map(action => action.player);
    if (refs.length < 2 || actions.some(action => action.form || action.action !== "choose")
      || !refs.every((ref): ref is string => typeof ref === "string" && Object.hasOwn(players, ref))
      || new Set(refs).size !== refs.length) return;
    return { refs, verb: "Nominate", answer: (ref: string) => ({ action: actions[refs.indexOf(ref)], choices: {} }) };
  }
  const action = actions[0];
  const form = action?.form;
  if (actions.length !== 1 || action.action !== "choose" || !form || form.v !== 1 || form.variants
    || form.fields.length !== 1) return;
  const [field] = activeFields(form, {});
  const protector = decision.kind === "battle.enter_protector" || decision.kind === "state.battle_protector";
  const designation = decision.kind === "permanent.transform_opponent";
  if (((protector && field.name === "protector") || (designation && field.name === "choice"))
      && field.control === "select" && field.required === true) {
    const refs = list(field.options).map(record).filter(option => option.available !== false).map(option => option.value);
    if (!refs.length || !refs.every((ref): ref is string => typeof ref === "string" && Object.hasOwn(players, ref))) return;
    const name = String(field.name);
    return { refs, verb: "Choose", answer: (ref: string) => ({ action, choices: { [name]: ref } }) };
  }
  if (decision.kind === "semantic.choice" && decision.ctx.operation === "public_library_piles"
      && decision.ctx.stage === "choose_opponent" && field.control === "select" && field.name === "opponent") {
    const refs = list(field.options).map(record).filter(option => option.available !== false).map(option => option.value);
    if (!refs.length || !refs.every((ref): ref is string => typeof ref === "string" && Object.hasOwn(players, ref))) return;
    return { refs, verb: "Choose", answer: (ref: string) => ({ action, choices: { opponent: ref } }) };
  }
  if (decision.kind === "semantic.choice" && typeof decision.ctx.category === "string"
      && tableSeat(decision.ctx.affected) && Array.isArray(decision.ctx.prior_public_choices)
      && field.control === "refs" && field.name === "cards" && field.minimum === 1 && field.maximum === 1) {
    const cards = Object.values(players).flatMap(player => list(record(player).bf)).map(record);
    const visible = new Map(cards.map(card => [card.id, card.fd || card.n === "?" ? "Face-down card" : card.n]));
    const refs = list(field.options).map(record).filter(o => o.available !== false).map(o => o.value);
    if (!refs.length || !refs.every((ref): ref is string => typeof ref === "string" && visible.has(ref))) return;
    const history = decision.ctx.prior_public_choices.flatMap(entry => {
      const { affected, category, permanent } = record(entry);
      if (!tableSeat(affected) || typeof category !== "string" || typeof permanent !== "string") return [];
      const name = visible.get(permanent);
      return ["Seat " + affected + " · " + category + " · " + (typeof name === "string" ? name : "Unavailable permanent")];
    });
    return { refs, verb: "Keep", history, answer: (ref: string) => ({ action, choices: { cards: [ref] } }) };
  }
  if (decision.kind !== "semantic.target" || field.control !== "targets" || field.name !== "targets") return;
  const schema = record(field.schema);
  const groups = targetGroups(field, {});
  if (groups.length !== 1 || schema.damage_allocation || schema.target_counter_allocation
      || list(schema.legal_modes).length) return;
  const [group] = groups;
  if (group.min !== 1 || group.max !== 1 || typeof group.id !== "string") return;
  const id = group.id;
  const refs = list(group.legal_refs);
  const publicRefs = new Set([...Object.keys(players),
    ...Object.values(players).flatMap(player => list(record(player).bf).map(item => record(item).id))]);
  if (refs.length < 2 || !refs.every((ref): ref is string => typeof ref === "string" && publicRefs.has(ref))) return;
  return { refs, verb: "Target", answer: (ref: string) => ({ action, choices: { targets: { [id]: [ref] } } }) };
}

export function useBoardChoice(view: ProjectedView | null, enabled: boolean,
  act: (action: LegalAction, choices: ChoiceValues) => boolean) {
  const [picked, pick] = useState<{ key: string; ref: string }>();
  const [copies, pickCopies] = useState<{ key: string; selected: string[] }>();
  const fights = useFightPairs(view, enabled, act);
  if (fights) return fights;
  const offer = view && boardOffer(view);
  const decision = view?.decision;
  const plan = myriadCopyPlan(decision);
  if (view && decision?.actor && decision.cap && view.principal.startsWith("pilot:") && plan
    && plan.refs.every(ref => Object.hasOwn(record(view.state.players), ref))) {
    const key = JSON.stringify([view.principal, view.timeline, decision.id, decision.actor, decision.cap, plan.refs]);
    const selected = copies?.key === key ? copies.selected : [];
    const choices = plan.choices(selected);
    const ready = enabled && !validateChoices(plan.form, choices).length;
    return {
      title: "Select opponents for Myriad. Unselected seats get no copy.", enabled, ready,
      caption: selected.length ? "Create " + selected.length + (selected.length === 1 ? " copy" : " copies") : "Decline all",
      source: "", ref: "", verb: "Create",
      selection: { refs: plan.refs, selected, select(seat: string) {
        if (!enabled || !plan.refs.includes(seat)) return;
        pickCopies({ key, selected: selected.includes(seat) ? selected.filter(id => id !== seat) : [...selected, seat] });
      } },
      confirm() { if (ready) act(plan.action, executableChoices(plan.form, choices)); },
    };
  }
  if (!view || !offer || !decision) return;
  const key = JSON.stringify([view.principal, view.timeline, decision.id, decision.actor, decision.cap, offer.refs]);
  const ref = picked?.key === key && offer.refs.includes(picked.ref) ? picked.ref : "";
  const selected = ref ? [ref] : [];
  const answer = ref ? offer.answer(ref) : undefined;
  const form = answer?.action.form;
  const ready = enabled && answer && (!form || !validateChoices(form, answer.choices).length);
  return {
    title: decisionHeading(decision), ref, verb: offer.verb, history: offer.history, ready: Boolean(ready), enabled,
    source: offer.verb === "Target" ? pendingTargetSource(view) : "",
    selection: { refs: offer.refs, selected, select(value: string) {
      if (enabled && offer.refs.includes(value)) pick({ key, ref: value === ref ? "" : value });
    } },
    confirm() {
      if (ready && answer) act(answer.action, form ? executableChoices(form, answer.choices) : answer.choices);
    },
  };
}

export function BoardChoiceControls({ choice, labelFor }: {
  choice: NonNullable<ReturnType<typeof useBoardChoice>>; labelFor: (ref: string) => string;
}) {
  const [listOpen, toggle] = useState(false);
  const label = (ref: string) => tableSeat(ref) ? "Seat " + ref : labelFor(ref);
  const fight = "fight" in choice ? choice.fight : undefined;
  return <div data-meridian-block-controls className="board-choice">
    <div className="board-choice-title">{choice.title}
      {fight && <strong role="status">{label(choice.source)} {fight.number}
        {choice.ref && " → " + label(choice.ref)}</strong>}
      {!fight && choice.caption && choice.selection.selected.length > 0 &&
        <strong role="status"> {choice.selection.selected.map(label).join(", ")}</strong>}
    </div>
    {choice.history && choice.history.length > 0 && <div className="board-choice-title" role="group" aria-label="Prior selections">
      {choice.history.map((line, i) => <div key={i}>{line}</div>)}
    </div>}
    {listOpen && fight && <div className="board-choice-options">
      <ObjectMap field={fight.field} value={fight.pairs} labelFor={label}
        onValue={next => { if (choice.enabled) fight.setPairs(record(next)); }} />
    </div>}
    {listOpen && !fight && <div role="group" aria-label="Eligible choices" className="board-choice-options">
      {choice.selection.refs.map(ref => <button type="button" key={ref} disabled={!choice.enabled}
        aria-pressed={choice.selection.selected.includes(ref)} onClick={() => choice.selection.select(ref)}>{label(ref)}</button>)}
    </div>}
    <PriorityButtonCluster layout="block" secondary={<button type="button" aria-expanded={listOpen}
      onClick={() => toggle(!listOpen)}>{listOpen ? "Use battlefield" : "Show choices"}</button>}
      primary={<button type="button" data-testid="submit-choice" disabled={!choice.ready}
        onClick={choice.confirm}>{choice.caption ?? (choice.ref ? choice.verb + " " + label(choice.ref) : "Select on battlefield")}</button>} />
  </div>;
}
