import { type ReactNode, useId, useMemo, useRef, useState } from "react";
import { asList, asRecord, cardName, CombatCardFace } from "./CardSurface";
import { projectedChoiceCards } from "./CardChoiceGrid";
import { CardPageControls } from "./CardPages";
import { list, record, type ChoiceField } from "./choices";
import type { JsonValue } from "./generated/protocol";
import type { ProjectedView } from "./protocol";
import "./combat-assignment.css";
import { combatKeywords } from "./combatPresentation";

const dragType = "application/x-quorune-combat-source";

function CombatBank<T>({ label, heading = label, items, perPage, className, showLabel = true, render }: {
  label: string;
  heading?: string;
  items: readonly T[];
  perPage: number;
  className?: string;
  showLabel?: boolean;
  render: (items: readonly T[]) => ReactNode;
}) {
  const [requestedPage, setPage] = useState(0);
  const pages = Math.max(1, Math.ceil(items.length / perPage));
  const page = Math.min(requestedPage, pages - 1);
  const start = page * perPage;
  return <div className={className} role="group" aria-label={label}>
    {(showLabel || pages > 1) && <div className="combat-bank-heading">
      {showLabel && <strong>{heading}</strong>}
      <CardPageControls label={label} page={page} pages={pages} onPage={setPage} />
    </div>}
    {render(items.slice(start, start + perPage))}
  </div>;
}

export function CombatAssignment({
  field, value, onValue, view, labelFor, onInspect,
}: {
  field: ChoiceField;
  value: JsonValue | undefined;
  onValue: (value: JsonValue) => void;
  view: ProjectedView;
  labelFor: (ref: string) => string;
  onInspect?: (card: JsonValue) => void;
}) {
  const [source, setSource] = useState("");
  const dragSource = useRef("");
  const assignment = useRef<HTMLDivElement>(null);
  const statId = useId();
  const selected = record(value);
  const players = asRecord(view.state.players);
  const cards = useMemo(() => projectedChoiceCards(view), [view]);
  const controllers = new Map(Object.entries(players).flatMap(([seat, player]) =>
    asList(asRecord(player).bf).map((card) => [String(asRecord(card).id), seat] as const)));
  const isBlock = field.name === "blocks";
  const unblockable = new Set(asList(view.decision?.ctx.unblockable_attackers).map(String));
  const declaredBlocks = asRecord(asRecord(view.state.combat).blk);
  const rows = useMemo(() => list(field.rows).map(record).map((row) => ({
    ref: String(row.value),
    options: list(row.options).map((option) => String(record(option).value)),
    capacity: Number(row.maximum ?? 1),
  })), [field.rows]);
  const rowsByRef = useMemo(() => new Map(rows.map((row) => [row.ref, row])), [rows]);
  const destinations = useMemo(() => isBlock
    ? asList(view.decision?.ctx.attackers).map(String)
    : [...new Set(rows.flatMap((row) => row.options))], [isBlock, rows, view.decision?.ctx.attackers]);
  const minimumGroups = record(field.minimum_group_sizes);
  const incomingSeat = isBlock ? controllers.get(destinations[0]) : undefined;
  const sharedIncomingSeat = incomingSeat && destinations.every((target) =>
    controllers.get(target) === incomingSeat) ? incomingSeat : undefined;
  const current = rowsByRef.get(source);
  const targetsBySource = new Map(Object.entries(selected).map(([ref, targets]) =>
    [ref, Array.isArray(targets) ? targets.map(String) : targets ? [String(targets)] : []] as const));
  const sourcesByTarget = new Map<string, string[]>();
  const availableTargets = new Set<string>();
  let unassigned = 0;
  for (const row of rows) {
    const targets = targetsBySource.get(row.ref) ?? [];
    if (targets.length === 0) unassigned += 1;
    if (!isBlock && !Object.hasOwn(selected, row.ref)) {
      row.options.forEach((target) => availableTargets.add(target));
    }
    for (const target of targets) {
      const assigned = sourcesByTarget.get(target);
      if (assigned) assigned.push(row.ref);
      else sourcesByTarget.set(target, [row.ref]);
    }
  }
  const cardLabel = (ref: string) => cards.has(ref) ? cardName(cards.get(ref)!) : labelFor(ref);
  const targetLabel = (ref: string) => players[ref]
    ? `Seat ${ref}, ${asRecord(players[ref]).life} life` : cardLabel(ref);

  function assign(ref: string, target: string) {
    const row = rowsByRef.get(ref);
    if (!row?.options.includes(target)) return;
    const existing = targetsBySource.get(ref) ?? [];
    const next = { ...selected };
    if (existing.includes(target)) {
      const retained = existing.filter((entry) => entry !== target);
      if (retained.length > 0) next[ref] = retained;
      else delete next[ref];
    } else if (row.capacity === 1) {
      next[ref] = target;
    } else if (existing.length < row.capacity) {
      next[ref] = [...existing, target];
    } else {
      return;
    }
    onValue(next);
    setSource("");
  }

  function assignRemainingAttackers(target: string) {
    const next = { ...selected };
    for (const row of rows) {
      if (!Object.hasOwn(next, row.ref) && row.options.includes(target)) next[row.ref] = target;
    }
    onValue(next);
    setSource("");
  }

  function focusDestination(options: string[]) {
    const rendered = assignment.current?.querySelectorAll<HTMLButtonElement>(".combat-destination");
    if (!rendered) return;
    const allowed = new Set(options);
    for (const button of rendered) {
      if (!allowed.has(button.dataset.combatTarget ?? "")) continue;
      button.focus();
      return;
    }
    assignment.current?.querySelector<HTMLButtonElement>(".combat-destination-bank .card-page-controls button:last-child")?.focus();
  }

  const destinationLabel = isBlock ? "Incoming attackers" : "Defenders";
  return <div className="combat-assignment" ref={assignment}>
    <div className="combat-picker-header">
      <strong role="status">{unassigned} of {rows.length} {isBlock ? "blockers" : "attackers"} unassigned</strong>
      <button type="button" className="link-button" disabled={!Object.keys(selected).length && !source}
        onClick={() => { onValue({}); setSource(""); }}>Clear assignments</button>
    </div>
    <CombatBank items={rows} label={isBlock ? "Eligible blockers" : "Eligible attackers"} perPage={36}
      className="combat-source-bank" render={(page) => <div className="combat-source-grid">{page.map((row) => {
        const card = cards.get(row.ref);
        const traits = combatKeywords(card, view.definitions, !isBlock && unblockable.has(row.ref)).join(" · ");
        const assigned = targetsBySource.get(row.ref)?.length ?? 0;
        const statsId = statId + "-source-" + row.ref;
        const statusId = statsId + "-status";
        const traitsId = statsId + "-traits";
        const description = [card && statsId, traits && traitsId, statusId].filter(Boolean).join(" ");
        const available = row.options.length > 0;
        return <button type="button" key={row.ref} className="combat-source" aria-pressed={source === row.ref}
          aria-disabled={!available}
          data-testid={`combat-source-${row.ref}`} aria-label={`Select ${cardLabel(row.ref)}`}
          aria-describedby={description} title={cardLabel(row.ref)}
          draggable={available}
          onDragStart={(event) => {
            dragSource.current = row.ref;
            event.dataTransfer.effectAllowed = "move";
            event.dataTransfer.setData(dragType, row.ref);
            setSource(row.ref);
          }}
          onDragEnd={() => { dragSource.current = ""; }}
          onFocus={card ? () => onInspect?.(card) : undefined}
          onPointerEnter={card ? () => onInspect?.(card) : undefined}
          onClick={(event) => {
            if (!available) return;
            const next = source === row.ref ? "" : row.ref;
            setSource(next);
            if (next && event.detail === 0) focusDestination(row.options);
          }}>
          {card ? <CombatCardFace value={card} view={view} statsId={statsId} assigned={assigned} /> :
            <strong className="combat-fallback">{cardLabel(row.ref)}{assigned > 0 && <span aria-hidden="true"> ✓</span>}</strong>}
          {traits && <small className="combat-keywords" id={traitsId}>{traits}</small>}
          <span className="combat-assignment-description" id={statusId}>
            {assigned ? `${assigned} assigned` : available ? "Unassigned" : "No legal assignment"}
          </span>
        </button>;
      })}</div>} />
    <CombatBank items={destinations} label={destinationLabel} perPage={24}
      heading={sharedIncomingSeat ? `${destinationLabel} · Seat ${sharedIncomingSeat}` : destinationLabel}
      className="combat-destination-bank" render={(page) => <div className="combat-lanes" data-seat-targets={!isBlock}>
      {page.map((target) => {
        const card = cards.get(target);
        const traits = combatKeywords(card, view.definitions, isBlock && unblockable.has(target)).join(" · ");
        const controller = controllers.get(target);
        const protector = asRecord(card).protect;
        const legal = current?.options.includes(target) ?? false;
        const attached = sourcesByTarget.get(target) ?? [];
        const canAssignMore = availableTargets.has(target);
        const minimum = Number(minimumGroups[target] ?? 0);
        const statsId = statId + "-destination-" + target;
        const traitsId = statsId + "-traits";
        const description = [card && statsId, traits && traitsId].filter(Boolean).join(" ");
        const blocked = attached.length > 0 || Object.hasOwn(declaredBlocks, target);
        return <section className={`combat-lane${legal ? " legal-destination" : ""}`} key={target}
          onDragOver={(event) => {
            if (rowsByRef.get(dragSource.current)?.options.includes(target)) {
              event.preventDefault();
              event.dataTransfer.dropEffect = "move";
            }
          }}
          onDrop={(event) => {
            const dragged = event.dataTransfer.getData(dragType);
            if (!dragged) return;
            event.preventDefault();
            assign(dragged, target);
          }}>
          <button type="button" className="combat-destination" data-testid={`combat-destination-${target}`} data-combat-target={target}
            aria-label={`Assign to ${targetLabel(target)}`} aria-describedby={description || undefined} aria-disabled={!legal}
            title={targetLabel(target)}
            onFocus={card ? () => onInspect?.(card) : undefined}
            onPointerEnter={card ? () => onInspect?.(card) : undefined}
            onClick={() => assign(source, target)}>
            {card ? <CombatCardFace value={card} view={view} statsId={statsId} /> :
              <strong className="combat-fallback">{players[target] ? <>Seat {target}<small>{String(asRecord(players[target]).life)} life</small></> : targetLabel(target)}</strong>}
          </button>
          {traits && <small className="combat-keywords" id={traitsId}>{traits}</small>}
          {isBlock && <div className="combat-lane-status">
            <small className="attacker-block-status" data-blocked={blocked}>{blocked ? "Blocked" : "Unblocked"}</small>
            {controller && !sharedIncomingSeat && <small>Seat {controller}</small>}
          </div>}
          {!isBlock && typeof protector === "string" && <small title={`Protected by Seat ${protector}`}>Protector · {protector}</small>}
          {!isBlock && !protector && controller && <small>Seat {controller}</small>}
          {minimum > 1 && <small className="combat-block-minimum" title={`Block with at least ${minimum}, or leave unblocked`}>
            {minimum}+ blockers
          </small>}
          {canAssignMore && <button type="button" className="link-button"
            aria-label={`Assign all available attackers to ${targetLabel(target)}`}
            onClick={() => assignRemainingAttackers(target)}>Assign remaining</button>}
          {attached.length > 0 && <CombatBank items={attached} label="Assigned" perPage={3} showLabel={false}
            className="combat-connected-bank" render={(connections) => <ul className="combat-connections">
              {connections.map((ref) =>
                <li key={ref}><button type="button" className="link-button" title={cardLabel(ref)}
                  aria-label={`Remove ${cardLabel(ref)} from ${targetLabel(target)}`}
                  onClick={() => assign(ref, target)}><span>{cardLabel(ref)}</span><span aria-hidden="true">×</span></button></li>)}
            </ul>} />}
        </section>;
      })}
    </div>} />
  </div>;
}
