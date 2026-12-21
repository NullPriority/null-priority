import {
  ChoiceRows, choicePageSize, FieldLabel, fieldTitle, optionLabel, orderedCardDragType,
  RefOptions, testValue, text, useOrderDrag,
} from "./ChoiceRows";
import { ScalarOptions } from "./ScalarOptions";
import { DestinationPiles } from "./DestinationPiles";
import "./sort-order.css";
import "./choice-rows.css";
import { useContext, useId, useLayoutEffect, useMemo, useRef, useState, type DragEvent } from "react";
import { CardNameInput } from "./CardNameInput";
import { ChoiceDockContext } from "./AdaptiveDecisionSurface";
import { CardChoiceGrid, projectedChoiceCards } from "./CardChoiceGrid";
import { CardArtworkThumbnail, cardName, CardInspector, CardTile, FloatingTablePreview } from "./CardSurface";
import { CombatAssignment } from "./CombatAssignment";
import { ManaText, spokenMana } from "./ManaText";
import "./tabletop/targetChoices.css";
import { QuantityField } from "./QuantityField";
import "./tabletop/manaChoices.css";
import type { ChoiceForm, JsonValue, LegalAction } from "./generated/protocol";
import type { ProjectedView } from "./protocol";
import { visibleCardRules } from "./table/inspection/visibleCardRules";
import { activationText, modeEffects, modeLabel, visibleObjectLabel } from "./tablePresentation";
import { projectedCardSeat, SeatLabel, tableSeat } from "./SeatLabel";
import { usesCardChoiceGrid } from "./table/inspection/choicePresentation";
import {
  activeFields,
  fixedDamageSource,
  activeVariants,
  choicesWithDefaults, quotedModes,
  copyTargetGroups,
  copyTargetSlots,
  DAMAGE_ALLOCATION_FIELD,
  MANA_POOL_PAYMENT_FIELD,
  list,
  orderedPartitionNames,
  record,
  selectedTargetAllocation,
  targetGroupModes,
  targetGroups,
  targetSelectionPrompt,
  visibleTargetMaximum,
  selectedTargetCostLabel,
  updateModalTargetSelection,
  type ChoiceField,
  type ChoiceValues,
} from "./choices";

export function choiceRules(card: JsonValue | undefined, view: ProjectedView, action?: LegalAction) {
  const source = record(card);
  if (source.fd || source.n === "?") return "";
  const effect = action?.action === "activate" ? activationText(action).effect : "";
  if (effect.includes("•")) return effect;
  const definition = view.definitions[String(source.cid ?? "")];
  const face = action?.face ? list(definition?.faces).findIndex(row => record(row).n === action.face) : -1;
  const { oracle, display } = visibleCardRules(source, definition, face >= 0 ? face : undefined);
  return display.text_mode === "override" ? String(display.text ?? "") : oracle;
}

interface Props {
  form: ChoiceForm;
  values: ChoiceValues;
  onChange: (values: ChoiceValues) => void;
  labelFor: (value: string) => string;
  view?: ProjectedView;
  tableTargets?: { field: string; groupIds: ReadonlySet<string> };
  onInspect?: (card: JsonValue, anchor?: HTMLElement) => void;
  onEndInspection?: () => void;
  modeText?: string;
  costLabels?: Readonly<Record<string, string>>;
}

function TriggerOrderCards({ field, value, onValue, labelFor, view }: {
  field: ChoiceField; value: JsonValue | undefined;
  onValue: (value: JsonValue) => void; labelFor: (ref: string) => string;
  view: ProjectedView;
}) {
  const order = list(value).map(String).reverse();
  const drag = useOrderDrag(order, next => onValue(next.reverse()));
  const artByRef = new Map(list(view.decision?.ctx.preview_cards).map((card) => [text(record(card).id), card]));
  const names = new Map(list(field.options).map(record).map((row) => [
    text(row.value), optionLabel(row.label, row.value, labelFor),
  ]));
  function rearrange(from: number, to: number) {
    if (from < 0 || to < 0 || to >= order.length || from === to) return;
    const next = [...order];
    const [moved] = next.splice(from, 1);
    next.splice(to, 0, moved);
    onValue(next.reverse());
  }
  return <fieldset className="choice-field trigger-order-field">
    <legend className="sr-only">Trigger resolution order</legend>
    <ol className="trigger-order-cards" aria-live="polite">
      {order.map((ref, index) => {
        const art = artByRef.get(ref);
        const label = names.get(ref) ?? labelFor(ref);
        const divider = label.indexOf(" — ");
        return (
          <li key={ref} {...drag(index)}>
            <i className="np-grip" aria-hidden="true" />
            <span className="trigger-order-position" aria-hidden="true">
              {index + 1}
              {art && <CardArtworkThumbnail value={art} view={view} />}
            </span>
            <div className="trigger-order-info">
              <small>{index === 0 ? "Resolves first" : index === order.length - 1 ? "Resolves last" : `Resolves #${index + 1}`}</small>
              <strong>{divider > 0 ? label.slice(0, divider) : label}</strong>
              {divider > 0 && <span><ManaText text={label.slice(divider + 3)} /></span>}
            </div>
            <div className="trigger-order-moves">
              <button type="button" className="link-button" disabled={index === 0}
                aria-label={`Move trigger ${index + 1} earlier in resolution`} onClick={() => rearrange(index, index - 1)}>↑</button>
              <button type="button" className="link-button" disabled={index === order.length - 1}
                aria-label={`Move trigger ${index + 1} later in resolution`} onClick={() => rearrange(index, index + 1)}>↓</button>
            </div>
          </li>
        );
      })}
    </ol>
  </fieldset>;
}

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
  onInspect?: Props["onInspect"];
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
      onMouseEnter: (event: React.MouseEvent<HTMLElement>) => inspect(ref, event.currentTarget),
      onMouseLeave: () => setPreview(null),
      onFocus: (event: React.FocusEvent<HTMLElement>) => inspect(ref, event.currentTarget),
      onBlur: (event: React.FocusEvent<HTMLElement>) => {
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

  const meridian=useContext(ChoiceDockContext).meridian;
  const rearranged=useRef<{ref:string;action:"select"|"up"|"down"}|null>(null);
  const organizer=useRef<HTMLDivElement>(null);
  const [openRef,setOpenRef]=useState("");
  useLayoutEffect(()=>{
    if(!rearranged.current||!organizer.current)return;
    const {ref,action}=rearranged.current;
    rearranged.current=null;
    const row=Array.from(organizer.current.querySelectorAll<HTMLElement>("[data-pile-card]")).find(el=>el.dataset.pileCard===ref);
    const control=row?.querySelector<HTMLElement>('[data-pile-action="'+action+'"]:not(:disabled)')??row?.querySelector("select");
    control?.focus({preventScroll:true});
    row?.scrollIntoView({block:"nearest",inline:"nearest"});
  },[value]);
  if(meridian && visual && view){
    const previewed=new Map(options.map((o,i)=>[text(o.value),i]));
    const top=groups.find(([,desc])=>desc.order==="top_to_bottom");
    const firstRef=top&&groupRefs(top[0])[0];
    const first=firstRef&&options[previewed.get(firstRef)??-1]?.available!==false&&previewed.has(firstRef)?firstRef:undefined;
    const show=(ref:string)=>{
      const item=visible?.get(ref);
      if(item!==undefined)onInspect?.(item);
    };
    return <div className="np-piles" ref={organizer} role="group" aria-label={text(field.label)||"Card order"}>
      {groups.map(([group,desc])=>{
        const content=groupRefs(group);
        const title=groupLabel(group,desc);
        const note=desc.order==="bottom_to_top"?"Bottommost first":desc.order==="graveyard_top_to_bottom"?"Top card first":
          desc.order==="top_to_bottom"?"Draw in this order":"In order";
        return <section key={group} className="np-pile" onDragOver={allowCardDrop} onDrop={e=>dropCard(e,group)}>
          <div className="np-pile-title"><strong>{title}</strong><span>{content.length}</span>
            {content.length>1&&<small>{note}</small>}</div>
          {!content.length&&<div className="np-pile-empty">Drop a card here or choose its destination.</div>}
          <ol aria-label={title+" group order. "+note}>
            {content.map((ref,index)=>{
              const optionIndex=previewed.get(ref);
              if(optionIndex===undefined)return null;
              const allowed=options[optionIndex].available!==false;
              const projected=allowed?visible?.get(ref):undefined;
              const card=record(projected);
              const def=typeof card.cid==="string"&&card.n!=="?"&&!card.fd?view.definitions[card.cid]:undefined;
              const label=allowed?cardLabel(ref):"Unavailable card";
              const mana=String(card.m??def?.m??"");
              const type=String(card.t??def?.t??"");
              const rules=String(card.o??def?.o_full??def?.o??"");
              const expanded=ref===openRef;
              return <li key={ref} data-pile-card={ref} data-card-ref={ref} draggable={allowed}
                  onDragStart={event=>{
                    draggedCard.current=ref;
                    event.dataTransfer.effectAllowed="move";event.dataTransfer.setData(orderedCardDragType,"card");
                  }}
                  onDragEnd={()=>{draggedCard.current=""}}
                  onDragOver={allowCardDrop} onDrop={event=>dropCard(event,group,ref)}
                  onFocus={()=>{if(allowed)show(ref)}} onMouseEnter={()=>{if(allowed)show(ref)}}>
                <button type="button" className="np-pile-print" disabled={!projected} aria-expanded={expanded}
                    aria-label={(expanded?"Collapse ":"Inspect ")+label} onClick={()=>setOpenRef(expanded?"":ref)}>
                  {projected&&<CardArtworkThumbnail value={projected} view={view} size="normal"/>}
                  {!projected&&<span>{label}</span>}
                </button>
                <div className="np-pile-meta">
                  <div className="np-pile-kicker">
                    {allowed && <i className="np-grip" aria-hidden="true" />}
                    {ref===first?<b>Next draw</b>:<span>{index+1} of {content.length}</span>}
                    {mana&&<ManaText text={mana}/>}
                  </div>
                  <strong>{label}</strong>
                  {type&&<span className="np-pile-type">{type}</span>}
                  {rules&&<div className="np-pile-rules" data-expanded={expanded||undefined}><ManaText text={rules}/></div>}
                  <div className="np-pile-actions">
                    <select data-testid={`choice-${text(field.name)}-${testValue(ref)}`} data-pile-action="select" disabled={!allowed}
                        aria-label={`Choose a destination for ${label}, looked-at card ${optionIndex+1} of ${options.length}`}
                        value={group} onChange={event=>{
                          rearranged.current={ref,action:"select"};moveBetween(ref,event.target.value);
                        }}>
                      {groups.map(([id,descriptor])=><option key={id} value={id}>{groupLabel(id,descriptor)}</option>)}
                    </select>
                    {content.length>1&&([-1,1] as const).map(move=><button key={move} type="button"
                      data-pile-action={move<0?"up":"down"} disabled={!allowed||index+move<0||index+move>=content.length}
                      aria-label={`Move ${label}, item ${index+1} of ${content.length}, ${move<0?"earlier":"later"} in ${title}`}
                      onClick={()=>{rearranged.current={ref,action:move<0?"up":"down"};reorder(group,index,move)}}>
                      {move<0?"↑":"↓"}
                    </button>)}
                  </div>
                </div>
              </li>
            })}
          </ol>
        </section>
      })}
      <span className="np-order-readout" role="status">{first?"Next draw is "+cardLabel(first):"No cards left on top"}</span>
    </div>;
  }

  if (meridian && !visual && view && groups.length===2 && groups.every(([,desc])=>desc.order==="any")
      && options.every(o=>o.available!==false)) {
    return <fieldset className="choice-field choice-partition">
      <legend><FieldLabel field={field}/></legend>
      <DestinationPiles view={view} label={cardLabel} move={moveBetween}
        groups={groups.map(([key,desc])=>({key,title:groupLabel(key,desc),cards:groupRefs(key)}))}/>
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

function manaCode(value: string) {
  return ["W", "U", "B", "R", "G", "C"].find(code =>
    code === value || spokenMana(`{${code}}`) === value.toLowerCase() + " mana");
}

function ManaPoolPayment({ field, value, onValue }: {
  field: ChoiceField;
  value: JsonValue | undefined;
  onValue: (value: JsonValue) => void;
}) {
  const { meridian } = useContext(ChoiceDockContext);
  const allocation = record(value);
  return (
    <details className="choice-field mana-pool">
      <summary><FieldLabel field={field} /></summary>
      <p>Leave all amounts at zero for automatic payment.</p>
      <ChoiceRows rows={list(field.rows).map(record)}>{row => {
        const id = text(row.id);
        const code = manaCode(text(row.color || row.label));
        return (
          <QuantityField key={id} className="choice-option" meridian={meridian} min={0} max={Number(row.maximum)}
            label={meridian && code ? <><ManaText text={`{${code}}`} />
              <span>{text(row.label).replace(/^[WUBRGC] · /, "")} ×{text(row.maximum)}</span></> : text(row.label)}
            accessibleName={text(row.label)} labelAfter
            value={Number(allocation[id] ?? 0)} onValue={raw => {
                const next = { ...allocation };
                const amount = Number(raw);
                if (amount === 0) delete next[id];
                else next[id] = amount;
                onValue(next);
            }} />
        );
      }}</ChoiceRows>
    </details>
  );
}

function offeredManaColors(field: ChoiceField, view?: ProjectedView): string[] {
  const decision = view?.decision;
  if (decision?.kind !== "semantic.choice" || decision.ctx.operation !== "choose_mana"
    || decision.ctx.selection !== "one_color") return [];
  const colors = list(decision.ctx.colors);
  const options = list(field.options).map((option) => record(option).value);
  const matches = options.length === colors.length && options.every((option, index): option is string =>
    typeof option === "string" && /^[WUBRG]$/.test(option) && option === colors[index],
  );
  return matches ? options : [];
}

function ManaColorChoice({ colors, value, onValue, named = false }: {
  named?: boolean;
  colors: string[];
  value: JsonValue | undefined;
  onValue: (value: string) => void;
}) {
  const group = useId();
  return <fieldset className="choice-field">
    <legend>{named ? "Color" : "Mana color"}</legend>
    <div className="mana-color-options">
      {colors.map((color) => {
        const symbol = `{${manaCode(color)}}`;
        const name = named ? spokenMana(symbol).replace(" mana", "") : spokenMana(symbol);
        return <label key={color} className="choice-option" title={name}>
          <input type="radio" name={group} value={color} aria-label={name}
            checked={value === color} onChange={() => onValue(color)} />
          <span className="mana-color-label" aria-hidden="true">
            <ManaText text={symbol} />
            <span className="mana-color-name">{name}</span>
          </span>
        </label>;
      })}
    </div>
  </fieldset>;
}

function ManaModes({
  field,
  value,
  onValue,
}: {
  field: ChoiceField;
  value: JsonValue | undefined;
  onValue: (value: JsonValue) => void;
}) {
  const { meridian } = useContext(ChoiceDockContext);
  const selected = JSON.stringify(value ?? {});
  const allowed = list(field.allowed_colors).map(String);
  if (allowed.length) {
    const total = Number(field.total ?? 0);
    const allocation = record(value);
    const assigned = Object.values(allocation).reduce<number>((sum, amount) => sum + Number(amount), 0);
    return (
      <fieldset className="choice-field mana-modes">
        <legend><FieldLabel field={field} /></legend>
        {field.count_parameter === "x" && <small>Announced X · {total}</small>}
        {meridian && !field.single_color
          ? <p className="choice-help" role="status">Any combination · {assigned} of {total} assigned</p>
          : <p>Add {total} mana{field.single_color ? " of one color" : " in any combination"}.</p>}
        {assigned > total && <button type="button" onClick={() => onValue({})}>Clear allocation</button>}
        <div className="mana-amounts">{allowed.map((color) => field.single_color ? (
          <label key={color} className="choice-option">
            <input type="radio" name={text(field.name)}
              checked={Number(allocation[color] ?? 0) === total && Object.keys(allocation).includes(color)}
              onChange={() => onValue({ [color]: total })} />
            {meridian ? <ManaText text={`{${color}}`} /> : <span>{color}</span>}
          </label>
        ) : <QuantityField key={color} className="choice-option" meridian={meridian}
          label={meridian ? <ManaText text={`{${color}}`} /> : <span>{color}</span>} accessibleName={`${color} mana to add`} labelAfter
          min={0} max={total} stepLimit={total - assigned + Number(allocation[color] ?? 0)}
          value={Number(allocation[color] ?? 0)} onValue={raw => onValue({ ...allocation, [color]: Number(raw) })} />)}
        </div>
      </fieldset>
    );
  }
  return (
    <fieldset className="choice-field mana-modes">
      <legend><FieldLabel field={field} /></legend>
      <div className="choice-options">
        {list(field.options).map((rawOption, index) => {
          const option = record(rawOption);
          const optionValue = option.value ?? {};
          return (
            <label key={JSON.stringify(optionValue)} className="choice-option">
              <input
                type="radio"
                name={text(field.name)}
                data-testid={`choice-${text(field.name)}-${index}`}
                checked={selected === JSON.stringify(optionValue)}
                onChange={() => onValue(structuredClone(optionValue))}
              />
              <span>{text(option.label)}</span>
            </label>
          );
        })}
      </div>
    </fieldset>
  );
}

export function TargetControl({
  field,
  values,
  onChange,
  labelFor,
  modeText,
  tableTargetGroups,
  fixedModes,
  view,
  onInspect,
  onEndInspection,
}: {
  field: ChoiceField;
  values: ChoiceValues;
  onChange: (values: ChoiceValues) => void;
  labelFor: (value: string) => string;
  modeText?: string;
  tableTargetGroups?: ReadonlySet<string>;
  fixedModes?: boolean;
  view?: ProjectedView;
  onInspect?: Props["onInspect"];
  onEndInspection?: Props["onEndInspection"];
}) {
  const cards = view && projectedChoiceCards(view);
  const schema = record(field.schema);
  const name = text(field.name || "targets");
  const modes = list(values.modes).map(String);
  const targets = record(values[name]);
  const legalModes = list(schema.legal_modes).map(String);
  const modeLabels = { ...modeEffects(modeText), ...record(schema.mode_labels) };
  const committedModes = new Map<string, number>();
  if (fixedModes) for (const mode of legalModes) {
    const printed = mode.replace(/^(mode_\d+)_repeat_\d+$/, "$1");
    const key = modeLabels[mode] && modeLabels[mode] !== modeLabels[printed] ? mode : printed;
    committedModes.set(key, (committedModes.get(key) ?? 0) + 1);
  }
  const targetModes = targetGroupModes(field);
  const minimumModes = Number(schema.min_modes ?? schema.mode_count ?? 1);
  const maximumModes = Number(schema.max_modes ?? schema.mode_count ?? 1);
  const allocation = selectedTargetAllocation(field, values);
  const reservedTotal = allocation?.refs.reduce((sum, ref) =>
    sum + Math.max(1, Number(allocation.shares[ref] ?? 0)), 0) ?? 0;
  const { meridian } = useContext(ChoiceDockContext);
  function toggleMode(mode: string, checked: boolean) {
    const next = updateModalTargetSelection(
      schema,
      modes,
      targets,
      mode,
      checked,
    );
    onChange({ ...values, modes: next.modes, [name]: next.targets });
  }
  function toggleTarget(group: ChoiceField, ref: string, checked: boolean) {
    const id = text(group.id || "target");
    const selected = list(targets[id]).map(String);
    const maximum = visibleTargetMaximum(group);
    if (checked && maximum === 0) return;
    let next = checked ? [...selected, ref] : selected.filter((item) => item !== ref);
    if (checked && next.length > maximum) {
      if (maximum !== 1) return;
      next = [ref];
    }
    const updated = { ...values, [name]: { ...targets, [id]: next } };
    if (allocation) delete updated[allocation.name];
    onChange(updated);
  }
  return (
    <fieldset className="choice-field target-control" data-mode-options={legalModes.length > 0 || undefined}>
      <legend>{legalModes.length > 0 ? "Modes" : <FieldLabel field={field} />}</legend>
      {fixedModes && legalModes.length > 0 ? (
        <div className="quoted-modes" role="group" aria-label="Modes included in this cost">
          {Array.from(committedModes, ([mode, count]) => <div key={mode}>
            {count > 1 && <strong>{count}× </strong>}
            <ManaText text={text(modeLabels[mode]) || modeLabel(mode, legalModes.indexOf(mode))} />
          </div>)}
        </div>
      ) : legalModes.length > 0 && (
        <>
          <p className="choice-help" aria-live="polite">
            {modes.length} selected · Choose {minimumModes === maximumModes ? minimumModes : `${minimumModes}–${maximumModes}`}
          </p>
          <div className="choice-options">
            {legalModes.map((mode, index) => (
              <label key={mode} className="choice-option">
                <input
                  type="checkbox"
                  data-testid={`choice-mode-${testValue(mode)}`}
                  checked={modes.includes(mode)}
                  disabled={maximumModes !== 1 && modes.length >= maximumModes && !modes.includes(mode)}
                  onChange={(event) => toggleMode(mode, event.target.checked)}
                />
                <span><ManaText text={text(modeLabels[mode]) || modeLabel(mode, index)} /></span>
              </label>
            ))}
          </div>
        </>
      )}
      {targetGroups(field, values).map((group) => {
        const id = text(group.id || "target");
        if (tableTargetGroups?.has(id)) return null;
        const selected = list(targets[id]).map(String);
        const maximum = visibleTargetMaximum(group);
        const full = maximum === 0 || (maximum > 1 && selected.length >= maximum
          && (group.maximum_from === "x" || group.min === 0));
        const mode = targetModes.get(id);
        const targetLabel = text(group.label || "Targets");
        const label = mode ? `${text(modeLabels[mode]) || modeLabel(mode, legalModes.indexOf(mode))} · ${targetLabel}` : targetLabel;
        const bySeat = new Map<string, string[]>();
        for (const ref of list(group.legal_refs).map(text)) {
          const seat = tableSeat(ref) ?? (view ? projectedCardSeat(view, cards?.get(ref) ?? null) : undefined) ?? "";
          bySeat.set(seat, [...(bySeat.get(seat) ?? []), ref]);
        }
        return (
          <div key={id} className="target-group" role="group" aria-label={label}>
            <strong><ManaText text={label} /> · {targetSelectionPrompt(group)}</strong>
            {group.maximum_from === "x" && group.max === 0 && selected.length === 0
              && <p className="choice-help">Set X above 0 to select targets.</p>}
            <div className="seat-target-options">
              {[...bySeat].sort(([a], [b]) => a.localeCompare(b)).map(([seat, refs]) =>
                <div key={seat} className="seat-target-group" role={seat ? "group" : undefined} data-seat={seat || undefined}
                  data-player-only={refs.length === 1 && refs[0] === seat ? "" : undefined}
                  aria-label={seat ? `Seat ${seat} targets` : undefined}>
                  <SeatLabel seat={seat} />
                  {refs.map((ref) => {
                    const card = cards?.get(ref);
                    const inspect = card !== undefined && onInspect
                      ? (event: { currentTarget: HTMLLabelElement }) => onInspect(card, event.currentTarget) : undefined;
                    return <label key={ref} className="choice-option" onMouseEnter={inspect} onFocus={inspect}
                      onMouseLeave={inspect ? onEndInspection : undefined} onBlur={inspect ? onEndInspection : undefined}>
                      <input
                        type="checkbox"
                        data-testid={`choice-target-${testValue(ref)}`}
                        checked={selected.includes(ref)}
                        disabled={full && !selected.includes(ref)}
                        onChange={(event) => toggleTarget(group, ref, event.target.checked)}
                      />
                      <span>{labelFor(ref)}</span>
                    </label>;
                  })}
                </div>)}
            </div>
          </div>
        );
      })}
      {allocation && allocation.refs.length > 0 && (
        <fieldset className="choice-field target-allocation">
          <legend>Divide {allocation.total} {allocation.counters ? "+1/+1 counters" : "damage"}</legend>
          {meridian && <p className="choice-help" role="status">
            {allocation.total - allocation.refs.reduce((sum, ref) => sum + Number(allocation.shares[ref] ?? 0), 0)} remaining
          </p>}
          <ChoiceRows rows={allocation.refs}>{ref => {
            const reserved = reservedTotal - Math.max(1, Number(allocation.shares[ref] ?? 0));
            return <QuantityField key={ref} className="choice-option" meridian={meridian}
                label={<span>{labelFor(ref)}</span>} accessibleName={labelFor(ref)}
                min={1} max={allocation.total} stepLimit={allocation.total - reserved} value={text(allocation.shares[ref])}
                onValue={raw => onChange({
                  ...values,
                  [allocation.name]: {
                    ...allocation.shares,
                    [ref]: raw === "" ? "" : Number(raw),
                  },
                })} />;
          }}</ChoiceRows>
        </fieldset>
      )}
    </fieldset>
  );
}

// Page the controls only. Original indices, validation and submission always
// refer to the entire issued field, including rows outside the visible page.
function AssignmentMap({
  values,
  field,
  value,
  onValue,
  labelFor,
}: {
  values: ChoiceValues;
  field: ChoiceField;
  value: JsonValue | undefined;
  onValue: (value: JsonValue) => void;
  labelFor: (value: string) => string;
}) {
  const selected = record(value);
  const source = record(values[text(field.source_assignment)]);
  const assigned = new Set(Object.values(selected).flatMap(entry =>
    Array.isArray(entry) ? entry.map(text) : [text(entry)]));
  const minimumGroups = record(field.minimum_group_sizes);
  return (
    <fieldset className="choice-field assignment-map">
      <legend><FieldLabel field={field} /></legend>
      {Object.entries(minimumGroups).map(([target, rawMinimum]) => (
        <p className="choice-help" key={target}>
          {labelFor(target)} requires either no assignments or at least{" "}
          {text(rawMinimum)}.
        </p>
      ))}
      <ChoiceRows rows={list(field.rows)}>{rawRow => {
        const row = record(rawRow);
        const key = text(row.value);
        const maximum = Number(row.maximum ?? 1);
        const unassignedSource = Boolean(field.source_assignment && !Object.hasOwn(source, key));
        const blocked = (option: ChoiceField) => unassignedSource || option.available === false ||
          Boolean(field.exclude_assigned && Object.hasOwn(source, text(option.value))) ||
          Boolean(field.distinct_options && assigned.has(text(option.value)));
        if (maximum > 1) {
          const chosen = Array.isArray(selected[key]) ? list(selected[key]).map(text) : text(selected[key]) ? [text(selected[key])] : [];
          return (
            <fieldset key={key} className="choice-field">
              <legend>{optionLabel(row.label, row.value, labelFor)}</legend>
              <p className="choice-help">Choose up to {maximum} {text(field.choice_label) || "attackers"}.</p>
              {list(row.options).map((rawOption) => {
                const option = record(rawOption);
                const ref = text(option.value);
                return <label key={ref} className="choice-option">
                  <input type="checkbox" data-testid={`choice-${text(field.name)}-${testValue(key)}-${testValue(ref)}`}
                    checked={chosen.includes(ref)} disabled={!chosen.includes(ref) && (chosen.length >= maximum || blocked(option))}
                    onChange={(event) => {
                      const refs = event.target.checked ? [...chosen, ref] : chosen.filter((value) => value !== ref);
                      const next = { ...selected };
                      if (refs.length) next[key] = refs;
                      else delete next[key];
                      onValue(next);
                    }} />
                  <span>{optionLabel(option.label, option.value, labelFor)}</span>
                </label>;
              })}
            </fieldset>
          );
        }
        return (
          <label key={key}>
            {optionLabel(row.label, row.value, labelFor)}
            <select
              data-testid={`choice-${text(field.name)}-${testValue(key)}`}
              value={text(selected[key])}
              disabled={unassignedSource && !selected[key]}
              onChange={(event) => {
                const next = { ...selected };
                if (event.target.value) next[key] = event.target.value;
                else delete next[key];
                onValue(next);
              }}
            >
              <option value="">Do not assign</option>
              {list(row.options).map((rawOption) => {
                const option = record(rawOption);
                return <option key={text(option.value)} value={text(option.value)}
                  disabled={selected[key] !== option.value && blocked(option)}>{optionLabel(option.label, option.value, labelFor)}</option>;
              })}
            </select>
          </label>
        );
      }}</ChoiceRows>
    </fieldset>
  );
}

function DamageAssignments({
  cards, onInspect, onEndInspection,
  field,
  value,
  onValue,
  labelFor,
}: {
  field: ChoiceField;
  value: JsonValue | undefined;
  onValue: (value: JsonValue) => void;
  labelFor: (value: string) => string;
  cards?: Map<string, JsonValue>;
  onInspect?: Props["onInspect"];
  onEndInspection?: Props["onEndInspection"];
}) {
  const { meridian } = useContext(ChoiceDockContext);
  function damageName(ref: string) {
    const card = cards?.get(ref);
    if (!card || !onInspect) return labelFor(ref);
    const inspect = () => onInspect(card);
    return <span data-damage-ref={ref} tabIndex={0} onFocus={inspect} onBlur={onEndInspection}
      onMouseEnter={inspect} onMouseLeave={onEndInspection}>{labelFor(ref)}</span>;
  }
  const sources = record(record(field.combat).damage_sources);
  const assignments = list(value).map(record);
  const editable = Object.entries(sources).filter(([source]) => !fixedDamageSource(field, source));
  const totals = new Map<string, number>();
  const shares = new Map<string, Map<string, number>>();
  for (const row of assignments) {
    const source = text(row.source);
    const amount = Number(row.amount ?? 0);
    totals.set(source, (totals.get(source) ?? 0) + amount);
    if (!shares.has(source)) shares.set(source, new Map());
    shares.get(source)!.set(text(row.target), amount);
  }
  function update(source: string, target: string, nextAmount: number) {
    const next = assignments.filter((row) => !(row.source === source && row.target === target));
    if (nextAmount > 0) next.push({ source, target, amount: nextAmount });
    onValue(next);
  }
  return (
    <fieldset className="choice-field damage-assignments">
      <legend><FieldLabel field={field} /></legend>
      <ChoiceRows rows={editable}>{([source, rawSource]) => {
        const sourceData = record(rawSource);
        const power = Number(sourceData.power ?? 0);
        const assigned = totals.get(source) ?? 0;
        const remaining = power - assigned;
        return (
          <div key={source} className="damage-source">
            <strong>{damageName(source)} assigns {power} damage</strong>
            <p className="choice-help" role="status">
              {assigned} assigned · {remaining < 0 ? `${-remaining} over the limit` : `${remaining} remaining`}
            </p>
            {sourceData.as_unblocked_recipient && (
              <p>Assign all damage to {damageName(text(sourceData.as_unblocked_recipient))}, or use the ordinary assignment to blockers.</p>
            )}
            {list(sourceData.targets).map((rawTarget) => {
              const target = text(rawTarget);
              const current = shares.get(source)?.get(target) ?? 0;
              const label = labelFor(target);
              return <QuantityField key={target} label={damageName(target)}
                accessibleName={meridian ? `${labelFor(source)} damage to ${label}` : label} meridian={meridian}
                min={0} max={power} stepLimit={remaining + current} value={current}
                onValue={raw => update(source, target, Number(raw))} />;
            })}
          </div>
        );
      }}</ChoiceRows>
    </fieldset>
  );
}

function QuantityMap({ field, value, onValue, labelFor }: {
  field: ChoiceField;
  value: JsonValue | undefined;
  onValue: (value: JsonValue) => void;
  labelFor: (value: string) => string;
}) {
  const { meridian } = useContext(ChoiceDockContext);
  const amounts = record(value);
  const budget = Number(field.exact_total ?? field.maximum_total);
  const total = Object.values(amounts).reduce<number>((sum, amount) => sum + Number(amount), 0);
  return (
    <fieldset className="choice-field target-allocation">
      <legend><FieldLabel field={field} /></legend>
      <p role={meridian ? "status" : undefined}>{total} of {budget} assigned{meridian ? ` · ${budget - total} remaining` : ""}</p>
      {Number(field.minimum_each) > 1 &&
        <small>Assign zero or at least {text(field.minimum_each)} to each.</small>}
      <ChoiceRows rows={list(field.options)}>{rawOption => {
        const option = record(rawOption);
        const ref = text(option.value);
        const current = Number(amounts[ref] ?? 0);
        const available = typeof option.maximum === "number" ? option.maximum : undefined;
        const label = available === undefined ? labelFor(ref) : text(option.label);
        return <QuantityField key={ref} className="choice-option" meridian={meridian}
            inputProps={{ "data-testid": `choice-${text(field.name)}-${testValue(ref)}` }}
            label={<span>{label}{available !== undefined && ` · ${available} available`}</span>} accessibleName={label} labelAfter
            min={0} max={Math.min(available ?? budget, Number(field.maximum_each ?? budget))} stepLimit={budget - total + current}
            value={current} onValue={raw => {
                const next = { ...amounts };
                const amount = Number(raw);
                if (amount === 0) delete next[ref];
                else next[ref] = amount;
                onValue(next);
            }} />;
      }}</ChoiceRows>
    </fieldset>
  );
}

export function ObjectMap({ view,
  field,
  value,
  onValue,
  labelFor,
}: { view?: ProjectedView;
  field: ChoiceField;
  value: JsonValue | undefined;
  onValue: (value: JsonValue) => void;
  labelFor: (value: string) => string;
}) {
  const selected = record(value);
  const options = list(field.options).map(record);
  const taken = new Set(Object.values(selected));
  const rawKeys = options.map(option => String(option.value));
  const optionKeys = new Set(rawKeys).size === options.length && !rawKeys.includes("")
    ? rawKeys : options.map((_, index) => String(index));
  const destinations = options;
  if(useContext(ChoiceDockContext).meridian && view && field.name==="destinations" && destinations.length===2
    && destinations.every(o=>o.available!==false && text(o.value))) {
    const keys=list(field.keys).map(text);
    return <fieldset className="choice-field choice-partition">
      <legend><FieldLabel field={field}/></legend>
      <DestinationPiles view={view} label={labelFor}
        groups={[{key:"",title:"Unassigned"},...destinations.map(o=>({key:text(o.value),title:text(o.label)||text(o.value)}))]
          .map(g=>({...g,cards:keys.filter(id=>text(selected[id])===g.key)}))}
        move={(id,key)=>{
          const next={...selected};
          if(key)next[id]=key;else delete next[id];
          onValue(next);
        }}/>
    </fieldset>;
  }
  return (
    <fieldset className="choice-field object-map">
      <legend><FieldLabel field={field} /></legend>
      {list(field.keys).length > choicePageSize && <small role="status">
        {Object.keys(selected).length} of {list(field.keys).length} assigned
        {field.minimum !== undefined && ` · ${text(field.minimum)} required`}
      </small>}
      <ChoiceRows rows={list(field.keys)}>{(rawKey, index) => {
        const key = text(rawKey);
        const attacker = field.name === "attacking" && /^attacking:\d+$/.test(key);
        return (
          <label key={key}>
            {attacker ? "Attacker " + (index + 1) : labelFor(key)}
            {field.name === "fight_pairs" && " · " + (index + 1)}
            <select
              data-testid={`choice-${text(field.name)}-${testValue(key)}`}
              value={Object.hasOwn(selected, key) ? optionKeys[options.findIndex(o => o.value === selected[key])] ?? "" : ""}
              onChange={(event) => {
                const next = { ...selected };
                const option = options[event.target.selectedIndex - 1];
                if (option) next[key] = option.value;
                else delete next[key];
                onValue(next);
              }}
            >
              <option value="">Choose…</option>
              {options.map((option, i) => {
                const used = field.distinct_options === true && selected[key] !== option.value && taken.has(option.value);
                return <option key={i} value={optionKeys[i]} disabled={option.available === false || used}>
                  {field.name === "fight_pairs" ? labelFor(text(option.value))
                    : attacker && tableSeat(option.value) ? "Seat " + tableSeat(option.value) : text(option.label)}
                </option>;
              })}
            </select>
          </label>
        );
      }}</ChoiceRows>
    </fieldset>
  );
}

function CopyTargets({
  field,
  value,
  onValue,
  labelFor,
}: {
  field: ChoiceField;
  value: JsonValue | undefined;
  onValue: (value: JsonValue) => void;
  labelFor: (value: string) => string;
}) {
  const { meridian } = useContext(ChoiceDockContext);
  const copies = list(field.copies).map(record);
  const submitted = field.single_copy ? [value ?? []] : list(value);
  function updateCopies(next: JsonValue[]) {
    onValue(field.single_copy ? next[0] ?? [] : next);
  }
  function selectedFor(
    entry: JsonValue | undefined,
    group: ChoiceField,
    groupCount: number,
  ): string[] {
    if (Array.isArray(entry)) {
      if (groupCount === 1) return entry.map(String);
      const legal = new Set(list(group.legal_refs).map(String));
      return entry.map(String).filter((ref) => legal.has(ref));
    }
    return list(record(entry)[text(group.id || "target")]).map(String);
  }
  function toggle(index: number, group: ChoiceField, ref: string, checked: boolean) {
    const groups = copyTargetGroups(copies[index]);
    const current = submitted[index];
    const grouped: Record<string, JsonValue> = {};
    for (const candidate of groups) {
      const id = text(candidate.id || "target");
      grouped[id] = selectedFor(current, candidate, groups.length);
    }
    const id = text(group.id || "target");
    const selected = list(grouped[id]).map(String);
    const maximum = Number(group.max ?? 1);
    let next = checked ? [...selected, ref] : selected.filter((item) => item !== ref);
    if (next.length > maximum) {
      if (maximum !== 1) return;
      next = [ref];
    }
    grouped[id] = next;
    const nextCopies = [...submitted];
    nextCopies[index] = grouped;
    updateCopies(nextCopies);
  }
  return (
    <fieldset className="choice-field copy-targets">
      <legend><FieldLabel field={field} /></legend>
      <ChoiceRows rows={copies}>{(copy, index) => {
        if (field.may_retain_each_default) {
          const slots = copyTargetSlots(copy);
          const selected = list(submitted[index]);
          return <div key={index} className="target-group">
            {(!meridian || copies.length > 1) && <strong>Copy {index + 1}</strong>}
            {slots.map((slot) => {
              const current = record(selected[slot.index]);
              const keeping = Object.hasOwn(current, "retain")
                || selected[slot.index] === slot.original;
              return <label key={slot.index} className="choice-option">
                {meridian && slots.length === 1 ? "Target" : `Target ${slot.index + 1}`}
                <select
                  data-testid={`choice-copy-${index}-slot-${slot.index}`}
                  value={keeping ? "__retain_original" : text(current.ref || selected[slot.index])}
                  onChange={(event) => {
                    const nextSelection = [...selected];
                    nextSelection[slot.index] = event.target.value === "__retain_original"
                      ? { retain: slot.index }
                      : { group: text(slot.group.id || "target"), ref: event.target.value };
                    const nextCopies = [...submitted];
                    nextCopies[index] = nextSelection;
                    updateCopies(nextCopies);
                  }}
                >
                  <option value="__retain_original">{meridian ? `Keep ${labelFor(slot.original)}` : `Keep original target (${labelFor(slot.original)})`}</option>
                  {list(slot.group.legal_refs).map((rawRef) => {
                    const ref = text(rawRef);
                    return <option key={ref} value={ref}>{meridian ? `Choose ${labelFor(ref)}` : `Choose current object (${labelFor(ref)})`}</option>;
                  })}
                </select>
              </label>;
            })}
            {slots.length === 0 && <span className="choice-help">This copy retains zero targets.</span>}
          </div>;
        }
        const groups = copyTargetGroups(copy);
        return (
          <div key={index} className="target-group">
            <strong>Copy {index + 1}</strong>
            {groups.length === 0 && <span className="choice-warning">This copy has no changeable targets.</span>}
            {groups.map((group) => {
              const id = text(group.id || "target");
              const selected = selectedFor(submitted[index], group, groups.length);
              return (
                <div key={id} className="target-group">
                  <span>{text(group.label || "Targets")} · {targetSelectionPrompt(group)}</span>
                  <div className="choice-options">
                    {list(group.legal_refs).map((rawRef) => {
                      const ref = text(rawRef);
                      return (
                        <label key={ref} className="choice-option">
                          <input
                            type="checkbox"
                            data-testid={`choice-copy-${index}-${testValue(id)}-${testValue(ref)}`}
                            checked={selected.includes(ref)}
                            disabled={!selected.includes(ref) && Number(group.max ?? 1) !== 1
                              && selected.length >= Number(group.max)}
                            onChange={(event) => toggle(index, group, ref, event.target.checked)}
                          />
                          <span>{labelFor(ref)}</span>
                        </label>
                      );
                    })}
                  </div>
                </div>
              );
            })}
          </div>
        );
      }}</ChoiceRows>
    </fieldset>
  );
}

function EntryCreatureTypePicker({ field, value, onValue, types }: {
  field: ChoiceField;
  value: JsonValue | undefined;
  onValue: (value: string) => void;
  types: Record<string, JsonValue>;
}) {
  const [query, setQuery] = useState("");
  const [showAll, setShowAll] = useState(false);
  const options = list(field.options).map(record);
  const filter = query.trim().toLowerCase();
  const preferred = options.some((option) => record(types[text(option.value)]).preferred === true);
  const showCatalog = showAll || Boolean(filter) || !preferred;
  const matches = options.flatMap((option) => {
    const ref = text(option.value);
    const type = record(types[ref]);
    const label = text(type.label ?? option.label ?? option.value);
    const visible = !type.label || showCatalog || type.preferred === true || ref === value;
    return visible && label.toLowerCase().includes(filter) ? [{ ref, label }] : [];
  });
  const radioName = useId();

  return <fieldset className="choice-field creature-type-choice">
    <legend>Creature type</legend>
    <div className="creature-type-tools">
      <label className="choice-filter">
        <span>Search all creature types</span>
        <input type="search" value={query} onChange={(event) => setQuery(event.target.value)}
          onKeyDown={(event) => { if (event.key === "Enter") event.preventDefault(); }} />
      </label>
      {preferred && !filter && <button type="button" className="secondary-button" aria-pressed={showAll}
        onClick={() => setShowAll((current) => !current)}>
        {showAll ? "Show types in your deck" : "Show all types"}
      </button>}
    </div>
    {!showCatalog && <small>Types in your deck</small>}
    {matches.length === 0 && <p role="status">No matching creature types.</p>}
    <div className="creature-type-options">
      {matches.map(({ ref, label }) => <label key={ref} className="choice-option">
        <input type="radio" name={radioName} value={ref} checked={ref === value} onChange={() => onValue(ref)} />
        {label}
      </label>)}
    </div>
  </fieldset>;
}

function ChoiceControl({
  field,
  values,
  onChange,
  labelFor,
  modeText,
  tableTargetGroups,
  fixedModes,
  view,
  cards,
  onInspect,
  onEndInspection,
}: {
  field: ChoiceField;
  values: ChoiceValues;
  onChange: (values: ChoiceValues) => void;
  labelFor: (value: string) => string;
  modeText?: string;
  tableTargetGroups?: ReadonlySet<string>;
  fixedModes?: boolean;
  view?: ProjectedView;
  cards?: Map<string, JsonValue>;
  onInspect?: Props["onInspect"];
  onEndInspection?: Props["onEndInspection"];
}) {
  const { meridian } = useContext(ChoiceDockContext);
  const name = text(field.name);
  const control = text(field.control);
  const value = values[name];
  const set = (next: JsonValue) => {
    const updated = { ...values, [name]: next };
    if (name === "x" && value !== next) delete updated[DAMAGE_ALLOCATION_FIELD];
    if ((name === "replacement" || name === "replacement_event") && value !== next) {
      if (name === "replacement_event") {
        const issued = record(view?.decision?.ctx.event_effect_options);
        const allowed = list(issued[text(next)]);
        if (allowed.length && !allowed.includes(updated.replacement)) updated.replacement = allowed[0];
      }
      delete updated.prevention_allocation;
      delete updated.card_name;
      delete updated.replacement_objects;
    }
    onChange(updated);
  };
  if (control === MANA_POOL_PAYMENT_FIELD) return <ManaPoolPayment field={field} value={value} onValue={set} />;
  if (control === "mana_modes") return <ManaModes field={field} value={value} onValue={set} />;
  if (control === "refs") return <RefOptions field={field} value={value} onValue={set} labelFor={labelFor}
    cards={cards} onInspect={onInspect} onEndInspection={onEndInspection}
    landOwnership={name === "objects" && view?.decision?.ctx.operation === "choose_untap_lands"
      ? record(view.decision.ctx.land_ownership) : undefined} />;
  if (control === "ordered_partition") return <OrderedPartition field={field} value={value} onValue={set} labelFor={labelFor} view={view} onInspect={onInspect} />;
  if (control === "targets") return <>
    <TargetControl fixedModes={fixedModes} modeText={modeText} field={field} values={values} onChange={onChange} labelFor={labelFor} tableTargetGroups={tableTargetGroups}
      view={view} onInspect={onInspect} onEndInspection={onEndInspection} />
    {!tableTargetGroups && selectedTargetCostLabel(field, values) && <p role="status">{selectedTargetCostLabel(field, values)}</p>}
  </>;
  if (control === "assignment_map") return <AssignmentMap values={values} field={field} value={value} onValue={set} labelFor={labelFor} />;
  if (control === "damage_assignments") return <DamageAssignments cards={cards} onInspect={onInspect} onEndInspection={onEndInspection}
    field={field} value={value} onValue={set} labelFor={labelFor} />;
  if (control === "object_map") return <ObjectMap view={view} field={field} value={value} onValue={set} labelFor={labelFor} />;
  if (control === "quantity_map") return <QuantityMap field={field} value={value} onValue={set} labelFor={labelFor} />;
  if (control === "boolean") {
    const legalValues = list(field.legal_values).filter(
      (candidate): candidate is boolean => typeof candidate === "boolean",
    );
    const options = legalValues.length ? legalValues : [false, true];
    const selected = typeof value === "boolean" ? value : options[0];
    return (
      <label className="choice-field">
        <FieldLabel field={field} />
        <select data-testid={`choice-${name}`} value={String(selected)} onChange={(event) => set(event.target.value === "true")}>
          {options.map((option) => <option key={String(option)} value={String(option)}>{option ? "Yes" : "No"}</option>)}
        </select>
      </label>
    );
  }
  if (control === "integer") {
    const x = meridian && name === "x";
    return <QuantityField className={x ? "choice-field mana-x" : "choice-field"} meridian={meridian}
      label={x && fieldTitle(field) === "X" ? <ManaText text="{X}" /> : <FieldLabel field={field} />}
      accessibleName={fieldTitle(field)} min={Number(field.minimum ?? 0)}
      max={field.maximum === undefined ? undefined : Number(field.maximum)}
      value={meridian ? text(value ?? 0) : Number(value ?? 0)}
      inputProps={{ "data-testid": `choice-${name}`, name, required: meridian && Boolean(field.required) }}
      onValue={raw => set(meridian && (raw === "" || raw === "-") ? "" : Number(raw))} />;
  }
  if (control === "text" && (name === "card_name" ||
      (name === "name" && (view?.decision?.ctx.operation === "choose_name" || /card name|name a card/i.test(text(field.label)))))) {
    const prompt = text(field.label) + " " + text(view?.decision?.ctx.prompt);
    const scope = /\bnonland\b/i.test(prompt) ? "nonland" : /\bland card name\b/i.test(prompt) ? "land" : "any";
    return <label className="choice-field"><FieldLabel field={field} />
      <CardNameInput name={name} value={text(value)} onChange={set} scope={scope}
        maxLength={field.max_length === undefined ? undefined : Number(field.max_length)} />
    </label>;
  }
  if (control === "text" && name === "number" && view?.decision?.ctx.operation === "secret_number_extremes") {
    return <label className="choice-field">
      <FieldLabel field={field} />
      <input data-testid="choice-number" type="text" inputMode="numeric" autoComplete="off" spellCheck={false}
        required={Boolean(field.required)} pattern="[0-9]+" title="Enter a whole number using digits 0–9"
        maxLength={field.max_length === undefined ? undefined : Number(field.max_length)}
        value={text(value)} onChange={(event) => set(event.target.value)} />
      <small>Private until everyone chooses. All numbers will be revealed together.</small>
    </label>;
  }
  if (control === "text") {
    return (
      <label className="choice-field"><FieldLabel field={field} />
        <input data-testid={`choice-${name}`} maxLength={field.max_length === undefined ? undefined : Number(field.max_length)} value={text(value)} onChange={(event) => set(event.target.value)} />
      </label>
    );
  }
  if (control === "select" && name === "choice" && field.required === true) {
    const colors = offeredManaColors(field, view);
    if (colors.length) return <ManaColorChoice colors={colors} value={value} onValue={set} />;
    if (meridian && view?.decision?.ctx.operation === "choose_color") {
      const options = list(field.options).map(record);
      const offered = options.map(option => text(option.value));
      if (offered.length && offered.every((color, i) => manaCode(color) &&
        manaCode(color) === manaCode(text(options[i].label)) && options[i].available !== false)) {
        return <ManaColorChoice named colors={offered} value={value} onValue={set} />;
      }
    }
  }
  if (control === "select" || control === "ref") {
    const sources = name === "replacement" && view?.decision?.kind === "replacement.order"
      ? new Map(list(view.decision.ctx.options).map((row) => {
        const { id, source } = record(row);
        return [text(id), text(source)];
      })) : undefined;
    const options = list(field.options).map(rawOption => {
      const option = record(rawOption);
      const rawValue = option.value;
      const source = sources?.get(text(rawValue));
      const subject = name === "aura_target" && view ? cards?.get(text(rawValue)) : undefined;
      const controller = subject && view ? projectedCardSeat(view, subject) : undefined;
      const owner = tableSeat(record(subject).owner) ?? controller;
      const resolve = (ref: string) => {
        const visible = labelFor(ref);
        if (ref === source && (!visible || visible === ref || visible === "?" || visible === "Unavailable object"))
          return "Unrevealed source";
        return visible;
      };
      const supplied = text(option.label);
      const label = source && supplied.startsWith(source + ":")
        ? resolve(source) + visibleObjectLabel(supplied.slice(source.length), resolve)
        : optionLabel(option.label, rawValue, resolve);
      const seat = name === "aura_target" ? tableSeat(rawValue) : undefined;
      const subjectLabel = subject && controller ? `${cardName(subject)} · ${owner === controller
        ? `Seat ${controller}` : `Seat ${controller} controls, Seat ${owner} owns`}` : seat ? `Seat ${seat}` : label;
      return { label: subjectLabel, value: rawValue, disabled: option.available === false };
    });
    if (control === "select") return <ScalarOptions name={name} label={fieldTitle(field) + (field.required ? " *" : "")}
      required={Boolean(field.required)} options={options} value={value} onChange={set} />;
    return (
      <label className="choice-field"><FieldLabel field={field} />
        <select data-testid={`choice-${name}`} value={text(value)} onChange={(event) => set(event.target.value)}>
          {!field.required && <option value="">None</option>}
          {options.map(option =>
            <option key={text(option.value)} value={text(option.value)}>{option.label}</option>)}
        </select>
      </label>
    );
  }
  if (control === "copy_targets") return <CopyTargets field={field} value={value} onValue={set} labelFor={labelFor} />;
  return field.required ? null
    : <p className="choice-warning">A newer browser build can show this optional control.</p>;
}

function PublicBallots({ decision }: { decision?: ProjectedView["decision"] }) {
  if (!decision) return null;
  const { ctx } = decision;
  const planar = ctx.operation === "public_planar_vote";
  if (!planar && ctx.operation !== "p2_b3_16_plea_for_power_vote" &&
      !(ctx.operation === "p2_b3_16_sail_into_the_west_vote" && ctx.stage === "vote")) return null;
  const ballots = planar ? list(ctx.choices).map(record).map(({ player, choice }) => [player, choice])
    : list(ctx.ballots).map(list);
  return <div className="choice-field" role="group" aria-label="Public vote">
    <strong><SeatLabel seat={decision.actor} /> · One public ballot</strong>
    {ballots.map(([seat, choice], index) =>
      <span key={index}><SeatLabel seat={text(seat)} /> voted for {text(choice)}</span>)}
  </div>;
}

export function ChoiceFormView({ form, values, onChange, labelFor, view, tableTargets, modeText, costLabels, onInspect, onEndInspection }: Props) {
  const costGroup = useId();
  if (form.v !== 1) return null;
  const variants = activeVariants(form, values);
  const selector = text(variants.field || "cost_option");
  const variantOptions = list(variants.options).map(record);
  const showPrices = variantOptions.some((option) => costLabels?.[text(option.value)]);
  const selectedCost = text(values[selector] ?? variants.default);
  const fixed = quotedModes(form, values);
  const changeCost = (value: string) => {
    const next = { ...values, [selector]: value };
    if (fixed) delete next.modes;
    onChange(choicesWithDefaults(form, next));
  };
  const fields = activeFields(form, values);
  const decisionKind = view?.decision?.kind;
  const { meridian } = useContext(ChoiceDockContext);
  const entryTypes = record(view?.decision?.ctx.entry_creature_types);
  const cardPicker = (field: ChoiceField) => usesCardChoiceGrid(field, view?.decision, meridian);
  const needsCards = fields.some((field) => cardPicker(field) || field.control === "damage_assignments" || field.control === "refs" || field.name === "aura_target");
  const cards = useMemo(() => view && needsCards ? projectedChoiceCards(view) : undefined, [view, needsCards]);
  return (
    <div className="choice-form-fields" onMouseLeave={onEndInspection}>
      {view?.decision?.ctx.secret_vote === true
        ? <div className="choice-field" role="group" aria-label="Secret vote">
            <strong>Secret vote</strong>
            <span>Only you can see your ballot until everyone votes.</span>
          </div>
        : <PublicBallots decision={view?.decision} />}
      {variantOptions.length > 1 && (showPrices ? (
        <fieldset className="choice-field" data-testid={`choice-${selector}`}>
          <legend>{text(variants.label || "Casting cost")}</legend>
          <div className="choice-options">
            {variantOptions.map((option) => {
              const value = text(option.value);
              const label = costLabels?.[value] ?? text(option.label);
              return <label key={value} className="choice-option">
                <input type="radio" name={costGroup} value={value} checked={selectedCost === value}
                  aria-label={spokenMana(label)} onChange={() => changeCost(value)} />
                <ManaText text={label} />
              </label>;
            })}
          </div>
        </fieldset>
      ) : (
        <label className="choice-field">
          {text(variants.label || "Casting cost")}
          <select
            data-testid={`choice-${selector}`}
            value={selectedCost}
            onChange={(event) => changeCost(event.target.value)}
          >
            {variantOptions.map((option) => <option key={text(option.value)} value={text(option.value)}>
              {optionLabel(option.label, option.value, labelFor)}</option>)}
          </select>
        </label>
      ))}
      {fields.map((field) => {
        const name = text(field.name);
        const onValue = (value: JsonValue) => onChange({ ...values, [name]: value });
        if (view && decisionKind === "trigger.order" && field.control === "refs" && field.ordered) {
          return <TriggerOrderCards key={name} field={field} value={values[name]} onValue={onValue} labelFor={labelFor}
            view={view} />;
        }
        if (name === "replacement" && list(field.options).some((raw) => entryTypes[text(record(raw).value)])) {
          return <EntryCreatureTypePicker key={name} field={field} value={values[name]} onValue={onValue} types={entryTypes} />;
        }
        if (view && cards && cardPicker(field)) {
          return <CardChoiceGrid key={name} field={field} value={values[name]}
            onValue={onValue} labelFor={labelFor} view={view} cards={cards} onInspect={onInspect} onEndInspection={onEndInspection} />;
        }
        if (view && field.control === "assignment_map" && (name === "attackers" || name === "blocks")) {
          return <CombatAssignment key={name} field={field} value={values[name]} onValue={onValue}
            view={view} labelFor={labelFor} onInspect={onInspect} />;
        }
        return <ChoiceControl modeText={modeText} key={name} field={field} values={values} onChange={onChange} labelFor={labelFor}
          fixedModes={field.control === "targets" && Boolean(fixed)}
          view={view} cards={cards} onInspect={onInspect} onEndInspection={onEndInspection} tableTargetGroups={tableTargets?.field === name ? tableTargets.groupIds : undefined} />;
      })}
    </div>
  );
}
