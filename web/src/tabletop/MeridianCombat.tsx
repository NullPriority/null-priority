import { PriorityButtonCluster } from "./PriorityButtonCluster";
import { useId, useState } from "react";
import { executableChoices, initialChoices, list, record, validateChoices, type ChoiceValues } from "../choices";
import { combatAssignmentRows, combatLinks, toggleCombatAssignment, type CombatAim } from "../combatPresentation";
import type { JsonValue, LegalAction } from "../generated/protocol";
import type { ProjectedView } from "../protocol";
import type { TableObjectSelection } from "../PublicActionDraft";
import type { useBattlefieldAttacks } from "../BattlefieldAttacks";

type Blocks = Record<string, JsonValue>;
export type CombatGuide = Readonly<{
  kind: "attack" | "block";
  source: string;
  visible: readonly string[];
  focus: readonly string[];
  assigned: readonly string[];
}>;

export function useMeridianCombat(
  view: ProjectedView | null, attack: ReturnType<typeof useBattlefieldAttacks>, enabled: boolean,
  submit: (action: LegalAction, choices: ChoiceValues) => boolean,
) {
  const [draft, setDraft] = useState<{ key: string; source: string; blocks: Blocks; last?: readonly string[]; error?: string }>();
  const decision = view?.decision;
  const action = decision?.kind === "combat.blockers" && view?.principal === "pilot:" + decision.actor
    && decision.legal_actions.length === 1 ? decision.legal_actions[0] : undefined;
  const form = action?.form;
  const field = form?.fields[0];
  if (action?.action === "block" && form?.v === 1 && form.fields.length === 1
      && field?.name === "blocks" && field.control === "assignment_map") {
    const key = JSON.stringify([record(view?.state.game).id, view?.principal, view?.timeline, decision?.id, action.id]);
    const state = draft?.key === key ? draft : { key, source: "", blocks: record(initialChoices(form).blocks) };
    const rows = new Map(combatAssignmentRows(field.rows).filter(row => row.options.length).map(row => [row.ref, row]));
    const blocks: Blocks = {};
    for (const [ref, row] of rows) {
      const raw = state.blocks[ref];
      const options = (Array.isArray(raw) ? raw : [raw]).filter(item => typeof item === "string" && row.options.includes(item));
      if (options.length) blocks[ref] = row.capacity === 1 ? options[0] : options.slice(0, row.capacity);
    }
    const source = rows.get(state.source);
    const options = source?.options ?? [];
    const selection: TableObjectSelection = {
      refs: [...new Set([...rows.keys(), ...options])],
      selected: [...new Set([...Object.keys(blocks), ...(source ? [source.ref] : [])])],
      select(ref) {
        if (!enabled) return;
        const next = toggleCombatAssignment(source, blocks, ref);
        if (next) setDraft({ key, source: "", blocks: next, last: [source!.ref, ref] });
        else if (rows.has(ref)) setDraft({ key, source: ref === state.source ? "" : ref, blocks });
      },
    };
    function confirm() {
      if (!enabled) return;
      const choices = { ...initialChoices(form!), blocks };
      const errors = validateChoices(form!, choices);
      if (errors.length) setDraft({ ...state, blocks, error: errors.join(" ") });
      else submit(action!, executableChoices(form!, choices));
    }
    const aim: CombatAim | undefined = source ? { source: source.ref, destinations: options, kind: "block" } : undefined;
    // An attacker can be relevant before it becomes a legal destination.
    // Visible references guide the camera only. Selection still uses rows.
    const incoming = new Set(list(decision?.ctx.attackers).filter((id): id is string => typeof id === "string"));
    for (const row of rows.values()) for (const ref of row.options) incoming.add(ref);
    const assigned = combatLinks(undefined, {}, blocks).flatMap(link => [link.from, link.to]);
    const guide: CombatGuide = {
      kind: "block", source: source?.ref ?? "",
      visible: [...rows.keys(), ...(source ? options : incoming)],
      focus: source ? [source.ref, ...options] : state.last ?? [],
      assigned,
    };
    return { selection, blocks, aim, guide, confirm, error: state.error };
  }

  if (!view || !attack) return undefined;
  const targets = attack.targets.filter(attack.canChooseTarget);
  const selection: TableObjectSelection = {
    refs: [...new Set([...attack.sources, ...targets])],
    selected: Object.keys(attack.staged),
    select(ref) {
      if (attack.canChooseTarget(ref)) attack.assignTo(ref);
      else if (attack.isSource(ref)) attack.choose(ref);
    },
  };
  const last = Object.keys(attack.staged).at(-1);
  const guide: CombatGuide = {
    kind: "attack", source: attack.source,
    visible: selection.refs,
    focus: attack.source ? [...attack.pending, ...targets] : last ? [last, attack.staged[last]] : [],
    assigned: Object.entries(attack.staged).flatMap(([from,to]) => to ? [from,to] : []),
  };
  return { selection, guide, blocks: undefined, aim: undefined, confirm: undefined, error: undefined };
}

export function ConfirmMeridianBlockers({ confirm, disabled, error, blocks, labelFor }: {
  confirm: () => void;
  disabled: boolean;
  error?: string;
  blocks?: Blocks;
  labelFor: (ref: string) => string;
}) {
  const description = useId();
  const assignments = combatLinks(undefined, {}, blocks)
    .map(link => labelFor(link.from) + " blocks " + labelFor(link.to));
  return <div data-meridian-block-controls>
    {error && <p className="choice-warning" role="alert">{error}</p>}
    <span id={description} role="status">
      {assignments.length ? assignments.join(". ") + "." : "No blockers assigned."}
    </span>
    <PriorityButtonCluster layout="block" primary={<button type="button" data-testid="submit-choice" aria-describedby={description}
      disabled={disabled} onClick={confirm}>Confirm blockers</button>} />
  </div>;
}
