import { useState } from "react";
import { executableChoices, list, record, validateChoices, type ChoiceValues } from "../choices";
import type { LegalAction } from "../generated/protocol";
import type { ProjectedView } from "../protocol";

// Only the issued original fighters participate. Replacement-created creatures
// can share the same artwork without ever being valid choices.
export function useFightPairs(view: ProjectedView | null, enabled: boolean,
  act: (action: LegalAction, choices: ChoiceValues) => boolean) {
  const [draft, change] = useState<{ key: string; active: string; pairs: ChoiceValues }>();
  const decision = view?.decision;
  if (!view || !view.principal.startsWith("pilot:") || decision?.kind !== "choice.apnap"
    || !decision.cap || !decision.actor || decision.legal_actions.length !== 1) return;
  const action = decision.legal_actions[0];
  const form = action.form;
  if (action.action !== "choose" || form?.v !== 1 || form.variants || form.fields.length !== 1) return;
  const field = form.fields[0];
  if (field.name !== "fight_pairs" || field.control !== "object_map" || field.distinct_options !== true
    || !field.minimum || field.maximum !== field.minimum) return;
  const fighters = list(field.keys).map(String);
  const opponents = list(field.options).map(record).filter(o => o.available !== false).map(o => String(o.value));
  const live = new Set(Object.values(record(view.state.players)).flatMap(player =>
    list(record(player).bf).map(card => record(card).id)));
  if (![...fighters, ...opponents].every(id => live.has(id))) return;
  const key = JSON.stringify([view.principal, view.timeline, decision.actor, decision.id, decision.cap, fighters, opponents]);
  const { active, pairs } = draft?.key === key ? draft : { active: fighters[0], pairs: {} as ChoiceValues };
  const assigned = Object.keys(pairs).length;
  const used = new Set(Object.values(pairs));
  const ref = typeof pairs[active] === "string" ? pairs[active] : "";
  const targets = opponents.filter(id => !used.has(id) || id === ref);
  const ready = enabled && !validateChoices(form, { fight_pairs: pairs }).length;
  function setPairs(next: ChoiceValues) {
    const open = Object.keys(next).length < Number(field.minimum)
      ? fighters.find(id => !Object.hasOwn(next, id)) : undefined;
    change({ key, pairs: next, active: open ?? active });
  }
  return {
    title: "Choose a fighter, then its opponent.", caption: ready ? "Confirm fights"
      : "Pair creatures · " + assigned + "/" + field.minimum,
    source: active, ref, enabled, ready, verb: "Fight", history: undefined,
    fight: { field, pairs, setPairs, number: fighters.indexOf(active) + 1 },
    selection: { refs: [...fighters, ...targets], selected: ref ? [ref] : [], select(id: string) {
      if (!enabled) return;
      if (fighters.includes(id)) change({ key, active: id, pairs });
      else if (targets.includes(id)) {
        const next = { ...pairs };
        if (ref === id) delete next[active];
        else if (ref || assigned < Number(field.minimum)) next[active] = id;
        setPairs(next);
      }
    } },
    confirm() { if (ready) act(action, executableChoices(form, { fight_pairs: pairs })); },
  };
}
