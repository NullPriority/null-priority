import { useContext, useLayoutEffect, useRef, useState, type DragEvent, type FocusEvent, type MouseEvent } from "react";
import { ChoiceDockContext } from "../AdaptiveDecisionSurface.tsx";
import { projectedChoiceCards } from "../CardChoiceGrid.tsx";
import { CardArtworkThumbnail, CardInspector, CardTile, FloatingTablePreview } from "../CardSurface.tsx";
import { FieldLabel, optionLabel, orderedCardDragType, testValue, text } from "../ChoiceRows.tsx";
import { DestinationPiles } from "../DestinationPiles.tsx";
import { ManaText } from "../ManaText.tsx";
import { list, orderedPartitionNames, record, type ChoiceField } from "../choices.ts";
import type { JsonValue } from "../generated/protocol.ts";
import type { ProjectedView } from "../protocol.ts";

export type ChoiceInspectHandler = (card: JsonValue, anchor?: HTMLElement) => void;

export function OrderedPartition({
  field,
  value,
  onValue,
  labelFor,
  view,
  onInspect,
  visual = false,
}: {
  field: ChoiceField;
  value: JsonValue | undefined;
  onValue: (value: JsonValue) => void;
  labelFor: (value: string) => string;
  view?: ProjectedView;
  onInspect?: ChoiceInspectHandler;
  visual?: boolean;
}) {
  const draggedCard = useRef("");
  const [preview, setPreview] = useState<{ ref: string; anchor: HTMLElement } | null>(null);
  const visible = view && projectedChoiceCards(view);
  const previewCard = preview && visible?.get(preview.ref);
  const partition = record(value);
  const configured = record(field.partitions);
  const names = orderedPartitionNames(field);
  const groups = Object.keys(configured).length === 2
    ? names.map((name) => [name, record(configured[name])] as const)
    : [
        ["top", { label: "Top of library", order: "top_to_bottom" }],
        ["bottom", { label: "Bottom of library", order: "bottom_to_top" }],
      ] as const;
  const options = list(field.options).map(record);
  const optionLabels = new Map(
    options.map((option) => [
      text(option.value),
      optionLabel(option.label, option.value, labelFor),
    ]),
  );

  function cardLabel(ref: string): string {
    return optionLabels.get(ref) || labelFor(ref);
  }

  function inspect(ref: string, anchor: HTMLElement) {
    const card = visible?.get(ref);
    if (card === undefined) return;
    onInspect?.(card);
    setPreview({ ref, anchor });
  }

  function previewEvents(ref: string) {
    return {
      onMouseEnter: (event: MouseEvent<HTMLElement>) => inspect(ref, event.currentTarget),
      onMouseLeave: () => setPreview(null),
      onFocus: (event: FocusEvent<HTMLElement>) => inspect(ref, event.currentTarget),
      onBlur: (event: FocusEvent<HTMLElement>) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setPreview(null);
      },
    };
  }

  function groupLabel(name: string, descriptor: ChoiceField): string {
    return text(descriptor.label) || name.replaceAll("_", " ");
  }

  function groupRefs(name: string): string[] {
    return list(partition[name]).map(String);
  }

  function moveBetween(ref: string, destination: string, index?: number) {
    const next: Record<string, JsonValue> = {};
    for (const [name] of groups) {
      next[name] = groupRefs(name).filter((candidate) => candidate !== ref);
    }
    const destinationRefs = list(next[destination]).map(String);
    destinationRefs.splice(index ?? destinationRefs.length, 0, ref);
    next[destination] = destinationRefs;
    onValue(next);
  }

  function reorder(group: string, index: number, offset: number) {
    const values = groupRefs(group);
    const target = index + offset;
    if (target < 0 || target >= values.length) return;
    moveBetween(values[index], group, target);
  }

  function allowCardDrop(event: DragEvent<HTMLElement>) {
    if (!draggedCard.current) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = "move";
  }

  function dropCard(event: DragEvent<HTMLElement>, group: string, rowRef?: string) {
    const ref = draggedCard.current;
    if (!ref || !optionLabels.has(ref) || event.dataTransfer.getData(orderedCardDragType) !== "card") return;
    event.preventDefault();
    event.stopPropagation();
    draggedCard.current = "";
    if (ref === rowRef) return;
    const otherRefs = groupRefs(group).filter((candidate) => candidate !== ref);
    const rowIndex = rowRef ? otherRefs.indexOf(rowRef) : -1;
    const rect = event.currentTarget.getBoundingClientRect();
    const insertAfter = event.clientY >= rect.top + rect.height / 2;
    moveBetween(ref, group, rowIndex < 0 ? undefined : rowIndex + Number(insertAfter));
  }

  const meridian = useContext(ChoiceDockContext).meridian;
  const rearranged = useRef<{ ref: string; action: "select" | "up" | "down" } | null>(null);
  const organizer = useRef<HTMLDivElement>(null);
  const [openRef, setOpenRef] = useState("");
  useLayoutEffect(() => {
    if (!rearranged.current || !organizer.current) return;
    const { ref, action } = rearranged.current;
    rearranged.current = null;
    const row = Array.from(organizer.current.querySelectorAll<HTMLElement>("[data-pile-card]")).find(el => el.dataset.pileCard === ref);
    const control = row?.querySelector<HTMLElement>('[data-pile-action="' + action + '"]:not(:disabled)') ?? row?.querySelector("select");
    control?.focus({ preventScroll: true });
    row?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [value]);
  if (meridian && visual && view) {
    const previewed = new Map(options.map((o, i) => [text(o.value), i]));
    const top = groups.find(([, desc]) => desc.order === "top_to_bottom");
    const firstRef = top && groupRefs(top[0])[0];
    const first = firstRef && options[previewed.get(firstRef) ?? -1]?.available !== false && previewed.has(firstRef) ? firstRef : undefined;
    const show = (ref: string) => {
      const item = visible?.get(ref);
      if (item !== undefined) onInspect?.(item);
    };
    return <div className="np-piles" ref={organizer} role="group" aria-label={text(field.label) || "Card order"}>
      {groups.map(([group, desc]) => {
        const content = groupRefs(group);
        const title = groupLabel(group, desc);
        const note = desc.order === "bottom_to_top" ? "Bottommost first" : desc.order === "graveyard_top_to_bottom" ? "Top card first" :
          desc.order === "top_to_bottom" ? "Draw in this order" : "In order";
        return <section key={group} className="np-pile" onDragOver={allowCardDrop} onDrop={e => dropCard(e, group)}>
          <div className="np-pile-title"><strong>{title}</strong><span>{content.length}</span>
            {content.length > 1 && <small>{note}</small>}</div>
          {!content.length && <div className="np-pile-empty">Drop a card here or choose its destination.</div>}
          <ol aria-label={title + " group order. " + note}>
            {content.map((ref, index) => {
              const optionIndex = previewed.get(ref);
              if (optionIndex === undefined) return null;
              const allowed = options[optionIndex].available !== false;
              const projected = allowed ? visible?.get(ref) : undefined;
              const card = record(projected);
              const def = typeof card.cid === "string" && card.n !== "?" && !card.fd ? view.definitions[card.cid] : undefined;
              const label = allowed ? cardLabel(ref) : "Unavailable card";
              const mana = String(card.m ?? def?.m ?? "");
              const type = String(card.t ?? def?.t ?? "");
              const rules = String(card.o ?? def?.o_full ?? def?.o ?? "");
              const expanded = ref === openRef;
              return <li key={ref} data-pile-card={ref} data-card-ref={ref} draggable={allowed}
                  onDragStart={event => {
                    draggedCard.current = ref;
                    event.dataTransfer.effectAllowed = "move";
                    event.dataTransfer.setData(orderedCardDragType, "card");
                  }}
                  onDragEnd={() => { draggedCard.current = ""; }}
                  onDragOver={allowCardDrop} onDrop={event => dropCard(event, group, ref)}
                  onFocus={() => { if (allowed) show(ref); }} onMouseEnter={() => { if (allowed) show(ref); }}>
                <button type="button" className="np-pile-print" disabled={!projected} aria-expanded={expanded}
                    aria-label={(expanded ? "Collapse " : "Inspect ") + label} onClick={() => setOpenRef(expanded ? "" : ref)}>
                  {projected && <CardArtworkThumbnail value={projected} view={view} size="normal" />}
                  {!projected && <span>{label}</span>}
                </button>
                <div className="np-pile-meta">
                  <div className="np-pile-kicker">
                    {allowed && <i className="np-grip" aria-hidden="true" />}
                    {ref === first ? <b>Next draw</b> : <span>{index + 1} of {content.length}</span>}
                    {mana && <ManaText text={mana} />}
                  </div>
                  <strong>{label}</strong>
                  {type && <span className="np-pile-type">{type}</span>}
                  {rules && <div className="np-pile-rules" data-expanded={expanded || undefined}><ManaText text={rules} /></div>}
                  <div className="np-pile-actions">
                    <select data-testid={`choice-${text(field.name)}-${testValue(ref)}`} data-pile-action="select" disabled={!allowed}
                        aria-label={`Choose a destination for ${label}, looked-at card ${optionIndex + 1} of ${options.length}`}
                        value={group} onChange={event => {
                          rearranged.current = { ref, action: "select" };
                          moveBetween(ref, event.target.value);
                        }}>
                      {groups.map(([id, descriptor]) => <option key={id} value={id}>{groupLabel(id, descriptor)}</option>)}
                    </select>
                    {content.length > 1 && ([-1, 1] as const).map(move => <button key={move} type="button"
                      data-pile-action={move < 0 ? "up" : "down"} disabled={!allowed || index + move < 0 || index + move >= content.length}
                      aria-label={`Move ${label}, item ${index + 1} of ${content.length}, ${move < 0 ? "earlier" : "later"} in ${title}`}
                      onClick={() => { rearranged.current = { ref, action: move < 0 ? "up" : "down" }; reorder(group, index, move); }}>
                      {move < 0 ? "↑" : "↓"}
                    </button>)}
                  </div>
                </div>
              </li>;
            })}
          </ol>
        </section>;
      })}
      <span className="np-order-readout" role="status">{first ? "Next draw is " + cardLabel(first) : "No cards left on top"}</span>
    </div>;
  }

  if (meridian && !visual && view && groups.length === 2 && groups.every(([, desc]) => desc.order === "any")
      && options.every(o => o.available !== false)) {
    return <fieldset className="choice-field choice-partition">
      <legend><FieldLabel field={field} /></legend>
      <DestinationPiles view={view} label={cardLabel} move={moveBetween}
        groups={groups.map(([key, desc]) => ({ key, title: groupLabel(key, desc), cards: groupRefs(key) }))} />
    </fieldset>;
  }

  function orderedGroup(
    group: string,
    descriptor: ChoiceField,
  ) {
    const refs = groupRefs(group);
    const order = text(descriptor.order);
    const orderLabel =
      order === "top_to_bottom"
        ? "The first card is the next card drawn."
        : order === "bottom_to_top"
          ? "The first card goes on the bottom."
          : order === "graveyard_top_to_bottom"
            ? "The first card goes on top."
            : refs.length > 1 ? "Cards move in the order shown." : "";
    const label = groupLabel(group, descriptor);
    return (
      <div className="choice-partition-group" onDragOver={allowCardDrop} onDrop={(event) => dropCard(event, group)}>
        <strong>{label}</strong>
        {orderLabel && <span className="choice-help">{orderLabel}</span>}
        <ol
          className="choice-order"
          aria-label={`${label} group order. ${orderLabel}`}
        >
          {refs.map((ref, index) => (
            <li key={ref} data-card-ref={ref} draggable
              onDragStart={(event) => {
                draggedCard.current = ref;
                event.dataTransfer.effectAllowed = "move";
                event.dataTransfer.setData(orderedCardDragType, "card");
              }}
              onDragEnd={() => { draggedCard.current = ""; }}
              onDrop={(event) => dropCard(event, group, ref)} {...previewEvents(ref)}>
              <span className={visual ? "library-look-pile-card" : undefined}>
                {visual && view && visible?.has(ref)
                  ? <CardTile value={visible.get(ref)!} view={view} compact previewOnHover={false} />
                  : cardLabel(ref)}
              </span>
              <button
                type="button"
                aria-label={`Move ${cardLabel(ref)}, item ${index + 1} of ${refs.length}, earlier in ${label}`}
                onClick={() => reorder(group, index, -1)}
                disabled={index === 0}
              >↑</button>
              <button
                type="button"
                aria-label={`Move ${cardLabel(ref)}, item ${index + 1} of ${refs.length}, later in ${label}`}
                onClick={() => reorder(group, index, 1)}
                disabled={index === refs.length - 1}
              >↓</button>
            </li>
          ))}
        </ol>
      </div>
    );
  }

  return (
    <fieldset className="choice-field choice-partition">
      <legend><FieldLabel field={field} /></legend>
      {options.length > 0 && <p className="choice-help">Drag a card or choose its destination below.</p>}
      <div className="choice-options">
        {options.map((option, optionIndex) => {
          const ref = text(option.value);
          const selectedGroup = groups.find(([name]) =>
            groupRefs(name).includes(ref),
          )?.[0] ?? groups[0][0];
          return (
            <label key={ref} className="choice-option" {...previewEvents(ref)}>
              <span>{cardLabel(ref)}</span>
              <select
                data-testid={`choice-${text(field.name)}-${testValue(ref)}`}
                aria-label={`Choose a destination for ${cardLabel(ref)}, looked-at card ${optionIndex + 1} of ${options.length}`}
                value={selectedGroup}
                onChange={(event) => moveBetween(ref, event.target.value)}
              >
                {groups.map(([name, descriptor]) => (
                  <option key={name} value={name}>{groupLabel(name, descriptor)}</option>
                ))}
              </select>
            </label>
          );
        })}
      </div>
      {view && preview && previewCard !== undefined && <FloatingTablePreview anchor={preview.anchor}>
        <CardInspector value={previewCard} view={view} previewOnly />
      </FloatingTablePreview>}
      <div className="choice-partition-orders">
        {groups.map(([name, descriptor]) => (
          <div key={name}>{orderedGroup(name, descriptor)}</div>
        ))}
      </div>
    </fieldset>
  );
}
