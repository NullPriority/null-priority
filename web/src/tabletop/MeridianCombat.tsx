import type { PendingAttackers } from "./EnteringAttackers";
import { PriorityButtonCluster } from "./PriorityButtonCluster";
import { useEffect, useId, useRef, useState, type MouseEvent, type PointerEvent } from "react";
import { executableChoices, initialChoices, list, record, validateChoices, type ChoiceValues } from "../choices";
import { combatAssignmentRows, combatLinks, toggleCombatAssignment, type CombatAim } from "../combatPresentation";
import type { JsonValue, LegalAction } from "../generated/protocol";
import type { ProjectedView } from "../protocol";
import type { TableObjectSelection } from "../PublicActionDraft";
import type { useBattlefieldAttacks } from "../BattlefieldAttacks";

type Blocks = Record<string, JsonValue>;
export type CombatGuide = Readonly<{
  kind: "attack" | "block";
  entering?: PendingAttackers;
  drag?: {
    scope: string;
    destinations: (ref: string) => readonly string[] | undefined;
    preview: (ref: string) => void;
    drop: (source: string, target: string) => void;
  };
  source: string;
  visible: readonly string[];
  focus: readonly string[];
  assigned: readonly string[];
}>;

// The WebGL canvas and flat board share projected, keyboard-accessible card
// bounds. Only consult those bounds for canvas hits, never through a control.
function combatHit(field: HTMLElement, x: number, y: number) {
  const hit = document.elementFromPoint(x, y);
  if (!hit || !field.contains(hit)) return;
  const node = hit.closest<HTMLElement>("[data-entering-attacker], [data-seat-target], [data-meridian-plinth], [data-scene-key][data-card-ref]:not([data-zone-well])");
  if (node) return node.dataset.enteringAttacker ?? node.dataset.seatTarget ?? node.dataset.playerRef ?? node.dataset.cardRef;
  if (!(hit instanceof HTMLCanvasElement)) return;
  for (const card of field.querySelectorAll<HTMLElement>("[data-scene-key][data-card-ref]:not([data-zone-well])")) {
    const rect = card.getBoundingClientRect();
    if (x >= rect.left && x <= rect.right && y >= rect.top && y <= rect.bottom) return card.dataset.cardRef;
  }
}

// Keep the card near the pointer without covering its destination. Measure
// once per lift; pointer motion only updates the face's compositor transform.
function liftedCard(face: HTMLElement, field: HTMLElement) {
  const bounds = field.getBoundingClientRect();
  const origin = face.getBoundingClientRect();
  return {
    reset: () => face.style.removeProperty("transform"),
    move(x: number, y: number, distance: number) {
      const gap = 18;
      const left = x + gap + origin.width <= bounds.right ? x + gap : x - gap - origin.width;
      const top = Math.min(bounds.bottom - origin.height - 4, Math.max(bounds.top + 4, y - origin.height / 2));
      const lift = Math.min(1, distance / origin.width);
      const dx = (left - origin.left) * lift, dy = (top - origin.top) * lift;
      face.style.transform = "translate3d(" + dx + "px," + dy + "px,0)";
    },
  };
}

export function useCombatDrag(drag: CombatGuide["drag"], activate: (ref: string) => void) {
  const press = useRef<{ id: number; x: number; y: number; source: string; scope: string; moving: boolean; card?: ReturnType<typeof liftedCard> } | undefined>(undefined);
  const released = useRef<{ scope: string; click?: string } | undefined>(undefined);
  useEffect(() => {
    if (!drag) return;
    function cancel(event: KeyboardEvent) {
      if (event.key !== "Escape" || !press.current) return;
      event.preventDefault();
      event.stopPropagation();
      press.current.card?.reset();
      press.current = undefined;
      released.current = { scope: drag!.scope };
      drag!.preview("");
    }
    window.addEventListener("keydown", cancel, true);
    return () => window.removeEventListener("keydown", cancel, true);
  }, [drag]);
  function finish(event: PointerEvent<HTMLElement>, drop = false) {
    const start = press.current;
    if (!start || event.pointerId !== start.id) return;
    start.card?.reset();
    press.current = undefined;
    // The raycast plane snaps to the end of a tap animation while the
    // projected card still moves. Resolve a canvas click at press time.
    if (drop && (start.moving || event.target instanceof HTMLCanvasElement)) {
      released.current = { scope: start.scope, click: start.moving ? undefined : start.source };
    }
    if (!start.moving || drag?.scope !== start.scope) return;
    drag.preview("");
    if (!drop) return;
    const target = combatHit(event.currentTarget, event.clientX, event.clientY);
    if (target && drag.destinations(start.source)?.includes(target)) drag.drop(start.source, target);
  }
  return {
    onPointerDownCapture(event: PointerEvent<HTMLElement>) {
      released.current = undefined;
      if (!drag || !event.isPrimary || event.button !== 0) return;
      const source = combatHit(event.currentTarget, event.clientX, event.clientY);
      if (!source || !drag.destinations(source)?.length) return;
      const card = (event.target as Element).closest("[data-entering-attacker]")?.querySelector<HTMLElement>(".attacker-card");
      press.current = { id: event.pointerId, x: event.clientX, y: event.clientY, source, scope: drag.scope,
        moving: false, card: card ? liftedCard(card, event.currentTarget) : undefined };
      (event.target as Element).setPointerCapture(event.pointerId);
    },
    onPointerMoveCapture(event: PointerEvent<HTMLElement>) {
      const start = press.current;
      if (!start || start.id !== event.pointerId || start.scope !== drag?.scope) return;
      const dx = event.clientX - start.x, dy = event.clientY - start.y;
      if (!start.moving) {
        if (Math.hypot(dx, dy) < 7) return;
        start.moving = true;
        drag.preview(start.source);
      }
      // Move only the face. The slot stays put as the arrow's origin, and
      // elementFromPoint still reaches the seat or permanent underneath.
      start.card?.move(event.clientX, event.clientY, Math.hypot(dx, dy));
    },
    onPointerUpCapture: (event: PointerEvent<HTMLElement>) => finish(event, true),
    onPointerCancelCapture: (event: PointerEvent<HTMLElement>) => finish(event),
    onLostPointerCapture: (event: PointerEvent<HTMLElement>) => finish(event),
    onClickCapture(event: MouseEvent<HTMLElement>) {
      const action = released.current;
      if (action && event.detail) {
        released.current = undefined;
        if (action.click && action.scope === drag?.scope) activate(action.click);
        event.stopPropagation();
        event.preventDefault();
      }
    },
  };
}

export function useMeridianCombat(
  view: ProjectedView | null, attack: ReturnType<typeof useBattlefieldAttacks>, enabled: boolean,
  submit: (action: LegalAction, choices: ChoiceValues) => boolean,
) {
  const [draft, setDraft] = useState<{ key: string; source: string; blocks: Blocks; last?: readonly string[]; error?: string }>();
  const [drag, setDrag] = useState<{ scope: string; ref: string }>();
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
    const source = rows.get(enabled && drag?.scope === key ? drag.ref : state.source);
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
      drag: enabled ? {
        scope: key,
        destinations: ref => rows.get(ref)?.options,
        preview: ref => setDrag(ref ? { scope: key, ref } : undefined),
        drop: (from, to) => {
          const next = toggleCombatAssignment(rows.get(from), blocks, to);
          if (next) setDraft({ key, source: "", blocks: next, last: [from, to] });
        },
      } : undefined,
      kind: "block", source: source?.ref ?? "",
      visible: [...rows.keys(), ...(source ? options : incoming)],
      focus: source ? [source.ref, ...options] : state.last ?? [],
      assigned,
    };
    return { selection, blocks, aim, guide, confirm, error: state.error };
  }

  if (!view || !attack) return undefined;
  const dragged = enabled && drag?.scope === attack.scope ? drag.ref : "";
  const targets = dragged ? attack.destinations(dragged) ?? [] : attack.targets.filter(attack.canChooseTarget);
  const aim: CombatAim | undefined = dragged ? {
    source: dragged, sources: attack.pending.includes(dragged) ? attack.pending : [dragged], destinations: targets,
  } : undefined;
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
    drag: enabled ? {
      scope: attack.scope, destinations: attack.destinations,
      preview: ref => setDrag(ref ? { scope: attack.scope, ref } : undefined),
      drop: (from, to) => attack.assignTo(to, from),
    } : undefined,
    kind: "attack", source: dragged || attack.source,
    visible: selection.refs,
    focus: attack.source ? [...attack.pending, ...targets] : last ? [last, attack.staged[last]] : [],
    assigned: Object.entries(attack.staged).flatMap(([from,to]) => to ? [from,to] : []),
  };
  return { selection, guide, blocks: undefined, aim, confirm: undefined, error: undefined };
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
