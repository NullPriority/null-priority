import { type DragEvent, useId, useRef, useState } from "react";
import { ChoiceFormView } from "./ChoiceForm";
import { executableChoices, initialChoices, list, record, validateChoices, type ChoiceValues } from "./choices";
import type { ChoiceForm, JsonValue, LegalAction } from "./generated/protocol";
import type { ProjectedView } from "./protocol";
import "./battlefield-attacks.css";
import { combatKeywords } from "./combatPresentation";
import { PriorityButtonCluster } from "./tabletop/PriorityButtonCluster";

const attackDragType = "application/x-quorune-attack";
type AttackAssignments = Record<string, string>;
export type AttackDropHandlers = {
  onDragOver: (event: DragEvent<HTMLElement>) => void;
  onDrop: (event: DragEvent<HTMLElement>) => void;
};

export type AttackSourceDrag = {
  description: string;
  staged: boolean;
  enabled: boolean;
  onDragStart: (event: DragEvent<HTMLElement>) => void;
  onDragEnd: () => void;
};

function legalAttackRows(field: Record<string, JsonValue> | undefined) {
  return new Map(list(field?.rows).map(record).flatMap((row) => {
    const options = list(row.options).map(record).filter(option => option.available !== false).map(option => option.value);
    return typeof row.value === "string" && row.value && options.length
      && options.every((ref): ref is string => typeof ref === "string" && !!ref)
      ? [[row.value, options] as const] : [];
  }));
}

function retainStaged(rows: ReadonlyMap<string, string[]>, stored: Record<string, JsonValue>): AttackAssignments {
  return Object.fromEntries(Object.entries(stored).flatMap(([ref, target]) => {
    const options = rows.get(ref);
    return options ? [[ref, typeof target === "string" && options.includes(target) ? target : ""]] : [];
  }));
}

function attackExtras(form: ChoiceForm, context: Record<string, JsonValue>, assigned: AttackAssignments, values: ChoiceValues) {
  const dueCosts = new Set(list(context.declaration_costs).map(record)
    .filter((row) => row.kind === "phyrexian" && assigned[String(row.variable)] === row.option)
    .map((row) => String(row.id)));
  const extras: ChoiceValues = { ...values, attackers: assigned };
  const fields = form.fields.filter((field) => field.name !== "attackers").flatMap((field) => {
    const name = String(field.name);
    if (field.control !== "assignment_map" || (!field.source_assignment && name !== "phyrexian_payments")) return [field];
    const rows = list(field.rows).map(record).filter((row) => name === "phyrexian_payments"
      ? dueCosts.has(String(row.value)) : Object.hasOwn(assigned, String(row.value))).map((row) => ({
      ...row,
      options: list(row.options).filter((option) =>
        !field.exclude_assigned || !Object.hasOwn(assigned, String(record(option).value))),
    }));
    const permitted = new Map(rows.map((row) => [String(record(row).value), new Set(row.options.map((option) => String(record(option).value)))]));
    const retained: ChoiceValues = {};
    for (const [ref, value] of Object.entries(record(values[name]))) {
      const options = permitted.get(ref);
      if (!options) continue;
      if (Array.isArray(value)) {
        const choices = value.filter((choice) => options.has(String(choice)));
        if (choices.length) retained[ref] = choices;
      } else if (options.has(String(value))) {
        retained[ref] = value;
      }
    }
    extras[name] = retained;
    return rows.length ? [{ ...field, rows }] : [];
  });
  return { form: { ...form, fields }, values: extras, dueCosts };
}

type Draft = {
  scope: string;
  staged: Record<string, JsonValue>;
  values: ChoiceValues;
  source: string;
  bulk?: "choose" | "staged";
};

export function useBattlefieldAttacks(
  view: ProjectedView | null, enabled: boolean,
  submit: (action: LegalAction, choices: ChoiceValues) => boolean,
) {
  const [draft, setDraft] = useState<Draft>();
  const [dragged, setDragged] = useState("");
  const dragOrigin = useRef<{ scope: string; ref: string }>(null);
  const controlsRef = useRef<HTMLFormElement>(null);
  const [problem, setProblem] = useState<{ scope: string; text: string }>();
  const decision = view?.decision;
  const action = decision?.kind === "combat.attackers" && decision.legal_actions.length === 1
    && view?.principal !== "spectator" ? decision.legal_actions[0] : undefined;
  const form = action?.form;
  const field = form?.fields.find(({ name, control }) => name === "attackers" && control === "assignment_map");
  if (!decision?.actor || view?.principal !== "pilot:" + decision.actor || action?.action !== "attack" || form?.v !== 1 || !field) return null;

  const scope = JSON.stringify([record(view.state.game).id, view.principal, view.timeline,
    decision.id, decision.actor, action.id, form, decision.ctx.declaration_costs]);
  const rows = legalAttackRows(field);
  const defaults = initialChoices(form);
  const current = draft?.scope === scope ? draft : { scope, staged: record(defaults.attackers), values: defaults, source: "" };
  const staged = retainStaged(rows, current.staged);
  const assigned = Object.fromEntries(Object.entries(staged).filter(([, target]) => target));
  const count = Object.keys(staged).length;
  const selected = current.source && Object.hasOwn(staged, current.source) ? current.source
    : Object.keys(staged).find((ref) => !staged[ref]) ?? "";
  const dragRef = dragOrigin.current?.scope === scope && dragOrigin.current.ref === dragged ? dragged : "";
  const targets = [...new Set([...rows.values()].flat())];
  const targetSet = new Set(targets);
  const extras = attackExtras(form, decision.ctx, assigned, current.values);
  const pendingDefender = count !== Object.keys(assigned).length;
  const canPass = decision.ctx.allows_empty_attack !== false;
  const guidedAttack = decision.ctx.lesson_step === "attack";
  const needsGroup = guidedAttack && count < rows.size;

  // The guided attack lesson explicitly teaches selecting the defender portrait.
  const initialDefender = (options: string[]) => !guidedAttack && options.length === 1 ? options[0] : "";

  function stage(next: AttackAssignments, source: string, bulk = current.bulk) {
    setProblem(undefined);
    setDraft({ scope, staged: next, values: attackExtras(form!, decision!.ctx, next, current.values).values, source, bulk });
  }

  function attackWithAll() {
    if (!enabled || !rows.size) return;
    const next = Object.fromEntries([...rows].map(([ref, options]) => [ref, initialDefender(options)]));
    stage(next, "", Object.values(next).includes("") ? "choose" : "staged");
  }

  const pending = Object.keys(staged).filter(ref=>!staged[ref]);
  const canChooseTarget = (target:string) =>
    enabled && pending.some(ref=>rows.get(ref)?.includes(target));

  function assignTo(target: string, draggedSource?: string) {
    if (!enabled || (draggedSource ? !rows.get(draggedSource)?.includes(target) : !canChooseTarget(target))) return;
    // A later group can attack a different player. Keep previous declarations
    // and leave restricted attackers awaiting a legal defender.
    const next = { ...staged };
    const group = draggedSource && !pending.includes(draggedSource) ? [draggedSource] : pending;
    for (const ref of group) if (rows.get(ref)?.includes(target)) next[ref]=target;
    stage(next, "", current.bulk ? "staged" : undefined);
  }

  function choose(ref: string, keyboard = false) {
    const options = rows.get(ref);
    if (!enabled || !options?.length) return;
    const next = { ...staged };
    if (Object.hasOwn(next, ref)) {
      delete next[ref];
      stage(next, "");
    } else {
      next[ref] = initialDefender(options);
      stage(next, next[ref] ? "" : ref);
      if (keyboard && !next[ref]) {
        const buttons = controlsRef.current?.querySelectorAll<HTMLButtonElement>("[data-attack-ref]") ?? [];
        Array.from(buttons).find((button) => options.includes(button.dataset.attackRef ?? ""))?.focus();
      }
    }
  }

  function assign(ref: string, target: string) {
    if (!enabled || !rows.get(ref)?.includes(target)) return;
    stage({ ...staged, [ref]: target }, "");
  }

  function finishDrag() {
    dragOrigin.current = null;
    setDragged("");
  }

  function startDrag(ref: string, event: DragEvent<HTMLElement>) {
    if (!enabled || !rows.has(ref)) {
      event.preventDefault();
      return;
    }
    dragOrigin.current = { scope, ref };
    setDragged(ref);
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData(attackDragType, ref);
  }

  function dropHandlers(target: string): AttackDropHandlers | undefined {
    if (!targetSet.has(target)) return undefined;
    return {
      onDragOver(event) {
        if (!event.dataTransfer.types.includes(attackDragType)) return;
        event.stopPropagation();
        if (enabled && rows.get(dragOrigin.current?.ref ?? "")?.includes(target) && dragOrigin.current?.scope === scope) {
          event.preventDefault();
          event.dataTransfer.dropEffect = "move";
        }
      },
      onDrop(event) {
        if (!event.dataTransfer.types.includes(attackDragType)) return;
        event.stopPropagation();
        event.preventDefault();
        const source = event.dataTransfer.getData(attackDragType);
        if (dragOrigin.current?.scope === scope && dragOrigin.current.ref === source) assign(source, target);
        finishDrag();
      },
    };
  }

  function confirm(noAttack: boolean) {
    if (!enabled || (noAttack ? !canPass : !count || pendingDefender || needsGroup)) return;
    const values: ChoiceValues = noAttack ? { ...defaults, attackers: {} } : extras.values;
    const errors = validateChoices(form!, values);
    const methods = record(values.phyrexian_payments);
    if (!noAttack && [...extras.dueCosts].some((id) => !methods[id])) {
      errors.push("Choose mana or life for each selected Phyrexian attack cost.");
    }
    if (errors.length) setProblem({ scope, text: errors.join(" ") });
    else {
      setProblem(undefined);
      submit(action!, executableChoices(form!, values));
    }
  }

  return {
    scope,
    destinations: (ref: string) => rows.get(ref),
    actor: decision.actor,
    controlsRef,
    count,
    staged,
    sources: [...rows.keys()],
    targets,
    enabled,
    canPass,
    pendingDefender, needsGroup,
    bulk: current.bulk,
    attackWithAll,
    canAttackWithAll: enabled && rows.size > 0,
    problem: problem?.scope === scope ? problem.text : "",
    extras,
    source: selected,
    pending,
    isSource: (ref: string) => rows.has(ref),
    isTarget: (ref: string) => targetSet.has(ref),
    canChooseTarget,
    highlights: (target: string) => dragRef ? enabled && Boolean(rows.get(dragRef)?.includes(target)) : canChooseTarget(target),
    choose,
    assignTo,
    dropHandlers,
    startDrag,
    finishDrag,
    setExtra: (values: ChoiceValues) => {
      setProblem(undefined);
      setDraft({ scope, staged, values, source: selected, bulk: current.bulk });
    },
    clear: () => {
      finishDrag();
      setProblem(undefined);
      setDraft({ scope, staged: {}, values: defaults, source: "" });
    },
    confirm,
  };
}

export type BattlefieldAttackDraft = NonNullable<ReturnType<typeof useBattlefieldAttacks>>;

export function BattlefieldAttackControls({ attack, view, labelFor, detached, onInspect, direct = false, guided = false }: {
  guided?: boolean;
  attack: BattlefieldAttackDraft;
  view: ProjectedView;
  labelFor: (ref: string) => string;
  detached: ReadonlySet<string>;
  direct?: boolean;
  onInspect?: (card: JsonValue) => void;
}) {
  const messageId = useId();
  const players = record(view.state.players);
  const stagedSource = attack.source || Object.keys(attack.staged)[0];
  const stagedCard = list(record(players[attack.actor]).bf).find((card) => record(card).id === stagedSource);
  const unblockable = list(view.decision?.ctx.unblockable_attackers).includes(stagedSource);
  const traits = combatKeywords(stagedCard, view.definitions, unblockable).join(" · ");
  const submitLabel = `${direct || attack.bulk ? "Confirm" : "Declare"} ${attack.count} ${attack.count === 1 ? "attacker" : "attackers"}`;
  const defenderCounts = new Map<string, number>();
  const unresolved: string[] = [];
  if (direct) {
    for (const [source, target] of Object.entries(attack.staged)) {
      if (target) defenderCounts.set(target, (defenderCounts.get(target) ?? 0) + 1);
      else unresolved.push(labelFor(source));
    }
  }
  const pendingNames = unresolved.length > 2
    ? unresolved[0] + " and " + (unresolved.length - 1) + " more"
    : unresolved.join(" and ");
  const splitReview = defenderCounts.size > 1 ? [...defenderCounts].map(([target, count]) => {
    const label = Object.hasOwn(players, target) ? "Seat " + target : labelFor(target);
    return label + " (" + count + ")";
  }).join(" · ") : "";
  const instruction = attack.pendingDefender
    ? direct ? "Choose a defender for " + pendingNames + "."
      : attack.bulk === "choose" ? "Choose a defender for the staged creatures."
        : "Choose a defender for " + labelFor(attack.source) + "."
    : direct ? splitReview : attack.count ? attack.count + " staged." : "Select attackers on the battlefield.";
  return <form ref={attack.controlsRef} className="combat-decision battlefield-attack-controls" aria-label="Declare attackers"
    data-meridian-attack-controls={direct || undefined}
    onSubmit={(event) => { event.preventDefault(); attack.confirm(direct && !attack.count); }}>
    {instruction && <span id={messageId} className="battlefield-attack-instruction" role="status">{instruction}</span>}
    {!direct && traits && <small className="combat-keywords">{labelFor(stagedSource)} · {traits}</small>}
    {!direct && <div className="battlefield-attack-targets" role="group" aria-label="Attack defenders">
      {attack.targets.map((target) => {
        const isSeat = Object.hasOwn(players, target);
        const label = isSeat ? `Seat ${target}` : labelFor(target);
        return <button type="button" key={target} className="secondary-button"
          data-testid={`attack-target-${target}`} data-seat={isSeat ? target : undefined}
          data-attack-ref={target}
          data-attack-target={attack.highlights(target)}
          aria-label={`Attack ${label}${detached.has(target) ? ", detached board" : ""}`}
          aria-disabled={!attack.canChooseTarget(target)}
          title={label} {...attack.dropHandlers(target)} onClick={() => attack.assignTo(target)}>
          {label}{detached.has(target) && <span aria-hidden="true"> ↗</span>}
        </button>;
      })}
    </div>}
    {attack.extras.form.fields.length > 0 && <div className="battlefield-attack-extras">
      <ChoiceFormView form={attack.extras.form} values={attack.extras.values} onChange={attack.setExtra}
        view={view} labelFor={labelFor} onInspect={onInspect} />
    </div>}
    {attack.problem && <p className="choice-warning" role="alert">{attack.problem}</p>}
    {direct ? <PriorityButtonCluster layout="attack"
      secondary={!guided && <>
        <button type="button" disabled={!attack.canAttackWithAll} onClick={attack.attackWithAll}>Attack All</button>
        <button type="button" disabled={!attack.enabled || !attack.canPass}
          title={attack.canPass ? undefined : "An attack is required."} onClick={() => attack.confirm(true)}>No Attacks</button>
      </>}
      primary={<button type="submit" data-testid="submit-choice" aria-describedby={instruction ? messageId : undefined}
        disabled={!attack.enabled || attack.pendingDefender || attack.needsGroup || !attack.count}>{!attack.count ? (guided ? "Confirm attacker" : "Confirm attackers") : submitLabel}</button>}
    /> : <div className="battlefield-attack-confirm">
      <button type="button" className="secondary-button" disabled={!attack.canAttackWithAll}
        onClick={attack.attackWithAll}>Attack with all creatures</button>
      {attack.count > 0 && <button type="button" className="link-button" disabled={!attack.enabled} onClick={attack.clear}>Clear</button>}
      <button type="button" className="secondary-button" disabled={!attack.enabled || !attack.canPass}
        title={attack.canPass ? undefined : "An attack is required."}
        onClick={() => attack.confirm(true)}>No attacks</button>
      <button type="submit" data-testid="submit-choice" aria-describedby={messageId}
        disabled={!attack.enabled || !attack.count || attack.pendingDefender}>{submitLabel}</button>
    </div>}
  </form>;
}
