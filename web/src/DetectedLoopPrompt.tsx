import { useState } from "react";
import type { DetectedLoop, LoopResponse } from "./api";
import { CardInspector, FloatingTablePreview, cardName } from "./CardSurface";
import type { JsonValue } from "./generated/protocol";
import { ManaText } from "./ManaText";
import { QuantityField } from "./QuantityField";
import type { ProjectedView } from "./protocol";

function LoopStepCard({ card, view, onInspect }: { card: JsonValue; view: ProjectedView; onInspect: () => void }) {
  const [hover, setHover] = useState<HTMLButtonElement | null>(null);
  const [focus, setFocus] = useState<HTMLButtonElement | null>(null);
  const anchor = hover ?? focus;
  return <>
    <button type="button" className="link-button loop-step-card" onClick={onInspect}
      onMouseEnter={(event) => setHover(event.currentTarget)} onMouseLeave={() => setHover(null)}
      onFocus={(event) => setFocus(event.currentTarget)} onBlur={() => setFocus(null)}>{cardName(card)}</button>
    {anchor && <FloatingTablePreview anchor={anchor}><CardInspector value={card} view={view} previewOnly /></FloatingTablePreview>}
  </>;
}

export function DetectedLoopPrompt({ loop, seat, disabled, error, onResponse, view, cards, onInspect, meridian }: {
  loop: DetectedLoop;
  seat: string;
  disabled: boolean;
  error: string;
  onResponse: (response: LoopResponse) => void;
  view: ProjectedView;
  cards: ReadonlyMap<string, JsonValue>;
  onInspect: (card: JsonValue) => void;
  meridian?: boolean;
}) {
  const proposer = loop.proposer === seat;
  const [count, setCount] = useState(String(loop.max_repeats));
  const [holdAt, setHoldAt] = useState<string>();
  const [holdStep, setHoldStep] = useState("");
  const [finish, setFinish] = useState(false);
  const [targetOrder, setTargetOrder] = useState(() => (loop.eligible_targets ?? []).slice());
  const response = loop.responses[seat];
  const requested = Number(count);
  const limit = loop.repeat_count;
  const agreed = limit === null ? null : Math.min(limit, ...Object.values(loop.responses));
  const stopInNextRepeat = agreed !== null
    && !loop.boundary_holds?.some((actor) => loop.responses[actor] === agreed)
    && Object.keys(loop.hold_steps ?? {}).some((actor) => loop.responses[actor] === agreed);
  const holdInput = holdAt ?? (limit === null ? "" : String(limit));
  const holdLabel = holdStep ? "Hold during repeat" : "Hold after repeat";
  const hold = Number(holdInput);
  const offered = requested > 0 && requested <= loop.max_repeats && Number.isSafeInteger(requested);
  const validHold = limit !== null && holdInput !== "" && Number.isSafeInteger(hold)
    && hold >= 1 && hold <= limit;
  const intervalVote = loop.interval_consent ? { approve_interval: true as const } : {};
  const prioritySteps = loop.steps?.flatMap((step, index) => {
    if (!step.window) return [];
    const source = cards.get(step.source);
    return [{ ...step, label: source ? `Step ${index + 1} · ${cardName(source)}` : `Step ${index + 1}` }];
  }) ?? [];
  const votedStep = prioritySteps.find(({ window }) => window === loop.hold_steps?.[seat]);
  const mana = loop.kind === "mana";
  const tokens = loop.kind === "tokens";
  const counterTokens = loop.kind === "counter_tokens";
  const recast = loop.kind === "recast";
  const life = loop.kind === "life";
  const combat = loop.kind === "combat";
  const mill = loop.kind === "mill";
  const draw = loop.kind === "draw";
  const extraTurns = loop.kind === "extra_turns";
  const turnsPerRepeat = loop.turns_per_repeat ?? 1;
  const drawCount = loop.draw_count ?? 1;
  const sacrificeTokens = loop.kind === "sacrifice_tokens";
  const manaGain = Object.entries(loop.mana_gain ?? {}).map(([color, amount]) =>
    amount === 1 ? `{${color}}` : `${amount} × {${color}}`).join(" ");

  const waiting = loop.stage === "executing" || (loop.stage === "offer" ? !proposer : proposer || response !== undefined);
  return <div className="detected-loop" data-testid="detected-loop" data-awaiting={meridian && waiting || undefined}>
    {!(meridian && waiting) && <div className="decision-copy loop-overview">
      <h2>{sacrificeTokens ? "Sacrifice loop" : mill ? "Mill loop" : draw ? "Draw and damage loop" : extraTurns ? "Extra turn loop" : combat ? "Extra combat loop" : mana ? (loop.entry_damage ? "Blink and damage loop" : "Mana loop") : counterTokens ? "Token and counter loop" : tokens ? (loop.entry_damage ? "Token and damage loop" : "Token loop") : recast ? "Recast loop" : life ? "Life loop" : "Damage loop"}</h2>
      <p>{mana ? <>Seat {loop.proposer} adds <ManaText text={manaGain} /> per repeat{loop.casts_per_repeat ? ` over ${loop.casts_per_repeat} casts` : ""}.</>
        : tokens ? `Seat ${loop.proposer} creates ${loop.tokens?.join(", ")} tokens each repeat.`
        : counterTokens ? `Seat ${loop.proposer} creates a ${loop.tokens?.[0]} and places a +1/+1 counter each repeat.`
        : recast ? `Seat ${loop.proposer} sacrifices and recasts ${loop.recast_card} each repeat.`
        : life ? `Seat ${loop.target} loses ${loop.life_loss} life, and Seat ${loop.proposer} gains ${loop.life_gain} life each repeat.`
        : combat ? `Seat ${loop.target} takes ${loop.life_loss} combat damage each repeat.${loop.life_gain ? ` Seat ${loop.proposer} gains ${loop.life_gain} life.` : ""}`
        : mill ? `Seat ${loop.target} mills ${loop.mill_count} cards and loses ${loop.life_loss} life each repeat.`
        : draw ? `Seat ${loop.proposer} draws ${drawCount === 1 ? "a card" : `${drawCount} cards`} and deals ${loop.life_loss} damage to Seat ${loop.target} each repeat.`
        : extraTurns ? `${loop.advances_turns ? "Play" : "Queue"} ${turnsPerRepeat === 1 ? "an extra turn" : `${turnsPerRepeat} extra turns`} for Seat ${loop.target} each repeat.`
        : sacrificeTokens ? `Seat ${loop.proposer} queues one targeted ability each repeat.`
        : loop.queued_damage ? `Each repeat queues ${loop.queued_damage} damage to Seat ${loop.target}. All ${loop.deferred_abilities} abilities stay on the stack.`
        : loop.deferred_abilities ? `Seat ${loop.target} takes ${loop.life_loss} damage each repeat. ${loop.deferred_abilities === 1
          ? "One ability stays on the stack" : `${loop.deferred_abilities} abilities stay on the stack`} each time.`
        : `Seat ${loop.proposer} proposes repeating the sequence to deal 1 damage per repeat.`}</p>
      {loop.entry_damage && <p data-testid="loop-entry-damage">
        Each repeat deals {loop.entry_damage.amount} damage to seats {loop.entry_damage.opponents.join(", ")}.
      </p>}
      {limit !== null && <p data-testid="loop-repeat-total"><strong>{limit} {limit === 1 ? "repeat" : "repeats"} selected</strong></p>}
      {Boolean(loop.steps?.length) && <ol className="loop-action-list" aria-label="Actions in one repeat">
        {loop.steps?.map(({ source, description }, index) => {
          const card = cards.get(source);
          return <li key={index}>
            {card && <><LoopStepCard card={card} view={view} onInspect={() => onInspect(card)} />{" · "}</>}
            <ManaText text={description} />
          </li>;
        })}
      </ol>}
      {loop.segments && loop.segments.length > 0
        ? <ol>{loop.segments.map(({ target, repeats }) => (
          <li key={target}>Seat {target} · {repeats} {repeats === 1 ? "repeat" : "repeats"}</li>
        ))}</ol>
        : loop.target && <p>Target · Seat {loop.target}</p>}
    </div>}
    <div className="loop-ballot-controls">
    {meridian && waiting && <strong>{limit !== null ? `${limit} repeats` : "Loop proposal"}</strong>}
    {meridian && waiting && Boolean(loop.segments?.length) && <div className="loop-targets">{loop.segments?.map(segment =>
      <span key={segment.target}>Seat {segment.target} × {segment.repeats}</span>)}</div>}
    {error && <p role="alert">{error}</p>}
    {loop.stage === "executing" ? <p role="status">
      {stopInNextRepeat ? "Applying the approved sequence up to the requested window in repeat " + ((agreed ?? 0) + 1) + "..."
        : agreed === 0 ? "Returning to ordinary priority before the first repeat."
        : `Applying ${agreed ?? 0} of ${limit ?? 0} selected repeats…`}
    </p>
      : loop.stage === "offer" && proposer ? <>
        {targetOrder.length > 0 && <label>
          <input type="checkbox" checked={finish} disabled={disabled} onChange={(event) => setFinish(event.target.checked)} />
          Plan a loop for each remaining opponent
        </label>}
        {finish ? <fieldset>
          <legend>Target order</legend>
          {targetOrder.map((target, index) => <label key={index}>
            Opponent {index + 1}
            <select value={target} disabled={disabled} onChange={(event) => {
              const selected = event.target.value;
              setTargetOrder((current) => current.map((seat, position) =>
                position === index ? selected : seat === selected ? current[index] : seat));
            }}>
              {targetOrder.map((seat) => <option key={seat} value={seat}>Seat {seat}</option>)}
            </select>
          </label>)}
        </fieldset> : <QuantityField label="Repeat count" accessibleName="Repeat count" meridian={meridian}
          min={1} max={loop.max_repeats} value={count} inputProps={{ disabled }} onValue={setCount} />}
        <div className="action-row">
          <button type="button" disabled={disabled || (finish ? targetOrder.length === 0 : !offered)}
            onClick={() => onResponse(finish
              ? { id: loop.id, targets: targetOrder, approve_interval: true }
              : { id: loop.id, repeat_count: requested, approve_interval: true })}>Offer shortcut</button>
          <button type="button" className="secondary-button" disabled={disabled}
            onClick={() => onResponse({ id: loop.id, cancel: true })}>Play normally</button>
        </div>
      </> : loop.stage === "offer" ? <p role="status">Waiting for Seat {loop.proposer} to choose a repeat count.</p>
      : proposer ? <>
        <p role="status">Waiting for opponents to respond to {limit} repeats.</p>
        <button type="button" className="secondary-button" disabled={disabled}
          onClick={() => onResponse({ id: loop.id, cancel: true })}>Cancel loop</button>
      </> : response !== undefined ? <p role="status">
        {votedStep ? `You requested a priority window in repeat ${response + 1}. ${votedStep.label}`
          : response === 0 ? "You chose to stop before the first repeat."
          : loop.boundary_holds?.includes(seat) ? "You requested priority after " + response + " repeats."
          : "You approved " + response + " of " + limit + " repeats."} Waiting for the table.
      </p>
      : limit !== null && <>
        {loop.interval_consent && <p>Approve the shown actions up to your chosen stop. The shortcut stops at the first requested point or if the sequence changes. With unanimous interval approval, saved priority stops resume afterward.</p>}
        <div className="action-row">
          <button type="button" disabled={disabled}
            onClick={() => onResponse({ id: loop.id, pass_repeats: limit, ...intervalVote })}>Approve all {limit} repeats</button>
          <button type="button" className="secondary-button" disabled={disabled}
            onClick={() => onResponse({ id: loop.id, pass_repeats: 0, ...intervalVote })}>Stop before the loop</button>
        </div>
        <div className="loop-hold-fields">
          <QuantityField label={holdLabel} accessibleName={holdLabel} meridian={meridian}
            min={1} max={limit} value={holdInput} inputProps={{ disabled }} onValue={setHoldAt} />
        {prioritySteps.length > 0 && <label>Priority window
          <select value={holdStep} disabled={disabled} onChange={(event) => setHoldStep(event.target.value)}>
            <option value="">Between repeats</option>
            {prioritySteps.map(({ window, label }) =>
              <option value={window} key={window}>{label}</option>)}
          </select>
        </label>}</div>
        <div className="loop-confirm-row">
        {validHold && (holdStep ? <p>Request priority at the selected window in repeat {hold}.</p>
          : <p>Request ordinary priority after {hold} of {limit} repeats.</p>)}
        <button type="button" className="secondary-button" disabled={disabled || !validHold}
          onClick={() => { if (validHold) onResponse(holdStep
            ? { id: loop.id, pass_repeats: hold - 1, hold_step: holdStep, ...intervalVote }
            : { id: loop.id, pass_repeats: hold, hold_after: true, ...intervalVote }); }}>Approve up to this hold</button>
        </div>
      </>}
    </div>
  </div>;
}
