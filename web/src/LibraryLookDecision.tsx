import { useEffect, useId, useRef, useState } from "react";
import { projectedChoiceCards } from "./CardChoiceGrid";
import { asRecord, CardInspector, CardTile } from "./CardSurface";
import { OrderedPartition } from "./ChoiceForm";
import {
  choiceCompatibilityErrors, initialChoices, list, orderedPartitionNames,
  prepareChoicesForSubmission, record, type ChoiceField, type ChoiceValues,
} from "./choices";
import type { ChoiceForm, JsonValue } from "./generated/protocol";
import type { ProjectedView } from "./protocol";
import { ManaText } from "./ManaText";
import { SeatLabel } from "./SeatLabel";
import "./library-look-decision.css";

type LibraryLook = "scry" | "surveil";

export function libraryLookOperation(operation: JsonValue | undefined, form: ChoiceForm): LibraryLook | undefined {
  if (operation !== "scry" && operation !== "surveil") return undefined;
  const [field] = form.fields;
  if (form.fields.length !== 1 || field.name !== "cards" || field.control !== "ordered_partition") return undefined;
  const groups = record(field.partitions);
  const alternate = operation === "scry" ? "bottom" : "graveyard";
  return Object.keys(groups).length === 2 && record(groups.top).order === "top_to_bottom"
    && record(groups[alternate]).order === (operation === "scry" ? "bottom_to_top" : "graveyard_top_to_bottom")
    ? operation : undefined;
}

export function LibraryLookDecision({
  operation, form, view, disabled, submitting, labelFor, onInspect, onSubmit, docked, hidden,
}: {
  operation: LibraryLook;
  form: ChoiceForm;
  view: ProjectedView;
  disabled: boolean;
  submitting: boolean;
  docked?: boolean;
  hidden?: boolean;
  labelFor: (ref: string) => string;
  onInspect?: (card: JsonValue) => void;
  onSubmit: (choices: ChoiceValues) => void;
}) {
  const [values, setValues] = useState(() => initialChoices(form));
  const [errors, setErrors] = useState<string[]>([]);
  const [minimized, setMinimized] = useState(false);
  const dialogRef = useRef<HTMLDialogElement>(null);
  const headingRef = useRef<HTMLHeadingElement>(null);
  const showRef = useRef<HTMLButtonElement>(null);
  const titleId = useId();
  const decision = view.decision!;
  const field = form.fields[0] as ChoiceField;
  const options = list(field.options);
  const oneCard = options.length === 1;
  const singleOption = oneCard ? record(options[0]) : {};
  const singleRef = String(singleOption.value ?? "");
  const singleCard = oneCard ? projectedChoiceCards(view).get(singleRef) : undefined;
  const destinations = orderedPartitionNames(field);
  const title = operation === "scry" ? "Scry" : "Surveil";
  const source = asRecord(decision.ctx.presentation).source;
  const compatibility = choiceCompatibilityErrors(form, values);
  const visibleErrors = compatibility.length ? compatibility : errors;

  useEffect(() => {
    if (docked) return;
    if (minimized) {
      showRef.current?.focus();
      return;
    }
    const dialog = dialogRef.current!;
    dialog.showModal();
    headingRef.current?.focus();
    return () => dialog.close();
  }, [minimized, docked]);

  function commit(next: ChoiceValues) {
    if (disabled || minimized) return;
    const { errors: problems, choices } = prepareChoicesForSubmission(form, next);
    setErrors(problems);
    if (choices) onSubmit(choices);
  }

  if (minimized) return <form className="contextual-decision compact-decision" data-testid="contextual-decision" aria-label={title}
    hidden={hidden || undefined} inert={hidden || undefined} style={hidden ? { display: "none" } : undefined}
    onSubmit={(event) => event.preventDefault()}>
    <header><h2>{title} pending</h2></header>
    <footer><button ref={showRef} type="button" className="secondary-button" aria-expanded="false"
      onClick={() => setMinimized(false)}>Show choice</button></footer>
  </form>;

  const formBody = (
    <form className="library-look-form" data-single-inspection={docked&&oneCard||undefined} data-testid="contextual-decision" aria-label={title}
      hidden={hidden || undefined} inert={hidden || undefined} style={hidden ? { display: "none" } : undefined}
      onSubmit={(event) => { event.preventDefault(); if (!oneCard) commit(values); }}>
      <header>
        <div className="decision-context"><SeatLabel seat={decision.actor} />
          {typeof source === "string" && source !== title && <span><ManaText text={source} /></span>}
        </div>
        <h2 id={titleId} ref={headingRef} tabIndex={-1}>{title}</h2>
        {oneCard && <p>{operation === "scry" ? "Put the card on top or on the bottom of your library."
          : "Leave the card on top of your library or put it into your graveyard."}</p>}
      </header>
      <div className="library-look-body">
        {oneCard ? <div className="scry-preview library-look-single">
          {singleCard !== undefined ? docked ? <CardInspector value={singleCard} view={view} imageSize="normal" showCurrentKeywords foldRepeatedKeywords/> :
            <CardTile value={singleCard} view={view} compact onInspect={onInspect} />
            : <strong>{String(singleOption.label ?? labelFor(singleRef))}</strong>}
        </div> : <OrderedPartition field={field} value={values.cards} labelFor={labelFor} view={view} visual onInspect={onInspect}
          onValue={(cards) => { setValues({ cards }); setErrors([]); }} />}
      </div>
      {visibleErrors.length > 0 && <p className="choice-warning" role="alert">{visibleErrors.join(" ")}</p>}
      <footer>
        {oneCard ? destinations.map((group) => <button key={group} type="button" disabled={disabled || compatibility.length > 0}
          onClick={() => commit({ cards: Object.fromEntries(destinations.map((name) => [name, name === group ? [singleRef] : []])) })}>
          {group === "top" ? "Top" : operation === "scry" ? "Bottom" : "Graveyard"}
        </button>) : <button type="submit" data-testid="submit-choice" disabled={disabled || compatibility.length > 0}>
          {submitting ? "Submitting…" : "Confirm order"}
        </button>}
        {!docked && <button type="button" className="secondary-button" aria-expanded="true" disabled={submitting}
          onClick={() => setMinimized(true)}>Minimize choice</button>}
        {oneCard && submitting && <small role="status">Submitting…</small>}
      </footer>
    </form>
  );
  return docked ? formBody : <dialog className="library-look-dialog" aria-labelledby={titleId} ref={dialogRef}
    onCancel={(event) => { event.preventDefault(); if (!submitting) setMinimized(true); }}>{formBody}</dialog>;
}
