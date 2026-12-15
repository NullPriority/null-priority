import type { LegalAction } from "./generated/protocol";
import { PRIORITY_STOPS, type PriorityStop } from "./tableAutomation";
import type { TablePreferences } from "./tablePreferences";
import { PriorityStopOptions } from "./TurnStatus";
import type { useTablePriority } from "./useTablePriority";
import { useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { tableSeat } from "./SeatLabel";
import { newStackStops } from "./tabletop/priorityActivity.ts";
import "./priority-controls.css";

export function PriorityControls({ priority, personalTurn, preferences, activations, onToggleStop, onClearStops, onChange, loopControls, opponentSeats = [], compact = false, accountDefaults }: {
  personalTurn?: number;
  priority: ReturnType<typeof useTablePriority>;
  preferences: TablePreferences;
  activations: LegalAction[];
  onToggleStop: (stop: PriorityStop) => void;
  onClearStops: () => void;
  onChange: <K extends keyof TablePreferences>(key: K, value: TablePreferences[K]) => void;
  loopControls?: ReactNode;
  opponentSeats?: readonly string[];
  compact?: boolean;
  accountDefaults?: { load: () => void; save: () => void; retry: () => void; saving: boolean; problem: boolean };
}) {
  const [scope, setScope] = useState("all");
  const [open, setOpen] = useState(false);
  const [savingDefaults, setSavingDefaults] = useState(false);
  const summary = priority.stopSummary;
  const panel = useRef<HTMLDivElement>(null);
  const seat = tableSeat(scope);
  const selected = seat ? preferences.seatPriorityStops[seat] ?? [] : preferences.priorityStops;
  const count = priority.phaseStopCount;
  const stackStops = newStackStops(preferences);
  const hasActivityStops = preferences.holdCounterableSpells || preferences.holdGraveyard || (compact
    ? preferences.holdCreatureCast || preferences.holdOtherCast || stackStops.spells || stackStops.abilities || preferences.holdTargetedCreatures || preferences.holdOpponentAttacks
    : preferences.holdNewStack);
  useLayoutEffect(() => {
    const anchor = summary.current;
    const menu = panel.current;
    if (!open || !anchor || !menu) return;
    const shell = anchor.closest(".game-shell");
    const header = shell?.querySelector(".game-topbar");
    const dock = anchor.closest(".table-bottom-dock");
    const gap = 8;
    function place() {
      if (!anchor || !menu) return;
      const button = anchor.getBoundingClientRect();
      const headerBottom = header?.getBoundingClientRect().bottom ?? 0;
      const above = button.top - Math.max(headerBottom, 0) - 2 * gap;
      const below = window.innerHeight - button.bottom - 2 * gap;
      const fitsAbove = above >= menu.scrollHeight || above >= below;
      const width = menu.getBoundingClientRect().width;
      menu.style.left = `${Math.max(gap, Math.min(button.right, window.innerWidth - gap) - width)}px`;
      menu.style.top = fitsAbove ? "auto" : `${button.bottom + gap}px`;
      menu.style.bottom = fitsAbove ? `${window.innerHeight - button.top + gap}px` : "auto";
      menu.style.maxHeight = `${Math.max(0, fitsAbove ? above : below)}px`;
    }
    const observer = new ResizeObserver(place);
    observer.observe(anchor);
    if (header) observer.observe(header);
    if (dock) observer.observe(dock);
    const doc = anchor.ownerDocument;
    const details = anchor.closest("details");
    function dismissOutside(event: Event) {
      if (details?.open && !event.composedPath().includes(details)) details.open = false;
    }
    if (compact) {
      doc.addEventListener("pointerdown", dismissOutside, true);
      doc.addEventListener("focusin", dismissOutside, true);
    }
    window.addEventListener("resize", place);
    window.addEventListener("scroll", place, true);
    place();
    return () => {
      observer.disconnect();
      doc.removeEventListener("pointerdown", dismissOutside, true);
      doc.removeEventListener("focusin", dismissOutside, true);
      window.removeEventListener("resize", place);
      window.removeEventListener("scroll", place, true);
    };
  }, [open, summary, compact]);

  function toggle(stop: PriorityStop) {
    if (!seat) { onToggleStop(stop); return; }
    const next = selected.includes(stop) ? selected.filter((entry) => entry !== stop) : [...selected, stop];
    onChange("seatPriorityStops", { ...preferences.seatPriorityStops, [seat]: next });
  }
  const phaseEditor = <>
    {opponentSeats.length > 0 && <label>Turn scope
      <select aria-label="Priority stop turn" disabled={priority.sync.discovering} value={scope} onChange={(event) => setScope(event.target.value)}>
        <option value="all">Any seat’s turn</option>
        {opponentSeats.map(id => <option key={id} value={id}>Seat {id}’s turn</option>)}
      </select>
    </label>}
    <PriorityStopOptions selected={selected} onToggle={toggle} seatScoped={Boolean(seat)} disabled={priority.sync.discovering} />
  </>;
  const otherStops = <>
    <label><input type="checkbox" checked={preferences.holdGraveyard}
      onChange={(event) => onChange("holdGraveyard", event.target.checked)} /> Graveyard activity</label>
    <label><input type="checkbox" checked={preferences.passWithOptionalActivations}
      onChange={(event) => onChange("passWithOptionalActivations", event.target.checked)} /> Auto-pass through optional activations</label>
    {activations.map((action) => <label key={action.id}>
      <input type="checkbox" checked={priority.isSkippingActivation(action)}
        onChange={(event) => priority.skipActivation(action, event.target.checked)} />
      Skip unchanged this game · {action.label ?? "Ability"}
    </label>)}
  </>;
  const phaseSummary = compact ? PRIORITY_STOPS.flatMap(({ id, label }) => {
    if (preferences.priorityStops.includes(id)) return [{ label, scope: "Every seat" }];
    const seats = Object.entries(preferences.seatPriorityStops).filter(([, stops]) => stops.includes(id)).map(([seat]) => seat).sort();
    return seats.length ? [{ label, scope: (seats.length === 1 ? "Seat " : "Seats ") + seats.join(", ") }] : [];
  }) : [];
  const phaseStop = compact ? priority.phaseStop : undefined;
  const shortcuts = <>
    {priority.sync.conflict ? <>
      <small role="status">Match stops changed elsewhere.</small>
      <button type="button" className="link-button" onClick={priority.sync.useMatchStops}>Use match stops</button>
      <button type="button" className="link-button" onClick={priority.sync.applyMyStops}>Apply my stops</button>
    </> : priority.sync.error ? <>
      {compact && <small role="status">Match stops not applied.</small>}
      <button type="button" className="link-button" onClick={priority.sync.retry}>Retry syncing priority stops</button>
    </> : !priority.sync.synced ? <small role="status">Syncing priority stops…</small>
      : compact && <small role="status" data-testid="priority-stop-sync">{priority.sync.required ? "Synced with match" : "Managed by this browser"}</small>}
    {compact && priority.sync.receipt && <small data-testid="priority-stop-revision" title={priority.sync.receipt.revision}>
      Revision {priority.sync.receipt.revision.slice(0, 8)} · {priority.sync.receipt.applies_after.decision_id
        ? "After decision " + priority.sync.receipt.applies_after.decision_id
        : "After state " + priority.sync.receipt.applies_after.state_revision}
    </small>}
    {phaseStop && (phaseStop.released || priority.held === phaseStop.label) &&
      <small role="status" data-testid="priority-stop-visit">
        {phaseStop.released ? "Released" : "Priority held"} · Seat {phaseStop.seat} · Turn {personalTurn ?? phaseStop.turn} · {phaseStop.label}
      </small>}
    {priority.seeking && <small role="status">Passing until {priority.seeking}</small>}
    {priority.held ? (!phaseStop || priority.held !== phaseStop.label) && <small role="status">Priority held · {priority.held}</small>
      : priority.armed && <small role="status">{priority.waitingOnRequiredChoice ? "A decision is required" : "Passing priority until your turn"}</small>}
    {priority.advancingPhase && <small role="status">{priority.waitingOnRequiredChoice ? "A decision is required" : "Advancing to the requested phase"}</small>}
    {priority.advancingToFirstMain && <small role="status">{priority.waitingOnRequiredChoice ? "A decision is required" : "Passing to first main"}</small>}
    {(priority.canYieldSource || priority.sourceYieldEnabled) && <button type="button" className="table-control-toggle"
      aria-pressed={priority.sourceYieldEnabled} onClick={priority.toggleSourceYield}
      title="Yield to this source's same ability when it is on top and no response is available.">
      {priority.sourceYieldEnabled ? "Cancel source yield" : "Yield to this source"}</button>}
    {(priority.canResolveStack || priority.resolvingStack) && <button type="button" className="table-control-toggle resolve-stack-toggle"
      aria-pressed={priority.resolvingStack} onClick={priority.toggleStackResolve}
      title="Pass your priority on the current stack. Stop for a new response or required choice.">
      {priority.resolvingStack ? "Cancel resolve stack" : "Resolve stack"}</button>}
    {priority.turnNumber > 0 && <button type="button" className="table-control-toggle" aria-pressed={priority.turnYieldSelected}
      disabled={!priority.routineYield && !priority.armed && !priority.canArmPassTurn && !priority.scheduledConcession}
      title={priority.routineYield ? "Stop passing and hold your next priority"
        : priority.protectionHeld ? "Continue passing past this threat" : "Pass until your turn, pausing for possible protection"}
      onClick={priority.toggleTurnYield}>{priority.scheduledConcession ? "Cancel scheduled concession"
        : priority.armed || priority.routineYield ? "Cancel pass turn"
        : (priority.advancingToFirstMain || priority.advancingPhase) && !priority.held ? "Cancel advance"
          : priority.turnYieldSelected && priority.held ? "Pass turn anyway" : "Pass turn"}</button>}
  </>;
  return <div className="turn-yield turn-yield-dock">
    {!compact && loopControls}
    <details className="priority-controls" onToggle={(event) => setOpen(event.currentTarget.open)}
      onKeyDown={event => {
        if (!compact || event.key !== "Escape" || !event.currentTarget.open || event.defaultPrevented) return;
        event.preventDefault();
        event.stopPropagation();
        event.currentTarget.open = false;
        summary.current?.focus({ preventScroll: true });
      }}>
      <summary ref={summary} data-priority-stops>Priority stops{count > 0 &&
        <span className="priority-stop-count" aria-label={`${count} selected`}>{count}</span>}</summary>
      <div className="priority-controls-panel" ref={panel}>
        {!compact && phaseEditor}
        {compact && (phaseSummary.length > 0
          ? <ul className="configured-priority-stops" aria-label="Configured phase stops">
            {phaseSummary.map(({ label, scope }) => <li key={label}><span>{label}</span><small>{scope}</small></li>)}
          </ul> : <small>No phase stops set.</small>)}
        <button type="button" className="secondary-button"
          disabled={priority.sync.discovering || !count && !hasActivityStops}
          onClick={onClearStops}>Clear all priority stops</button>
        {accountDefaults && <>
          <small>Choose a stop to pass until it occurs. Stops reset each game.</small>
          <button type="button" className="link-button" disabled={accountDefaults.saving || priority.sync.discovering}
            onClick={accountDefaults.load}>Load saved stops</button>
          <button type="button" className="link-button" disabled={accountDefaults.saving}
            onClick={() => { setSavingDefaults(true); accountDefaults.save(); }}>Save stop preset</button>
          {savingDefaults && (accountDefaults.saving ? <small role="status">Saving stop preset…</small>
            : accountDefaults.problem ? <>
              <small role="status">Stop preset not saved.</small>
              <button type="button" className="link-button" onClick={accountDefaults.retry}>Retry saving preset</button>
            </> : <small role="status">Stop preset saved.</small>)}
        </>}
        {compact ? <>
          <label><input type="checkbox" checked={preferences.holdTargetedCreatures}
            onChange={(event) => onChange("holdTargetedCreatures", event.target.checked)} /> Target my creatures</label>
          <label><input type="checkbox" checked={preferences.holdOpponentAttacks}
            onChange={(event) => onChange("holdOpponentAttacks", event.target.checked)} /> Attack me</label>
          <label><input type="checkbox" checked={stackStops.spells}
            onChange={(event) => onChange("holdNewSpells", event.target.checked)} /> New spell</label>
          <label><input type="checkbox" checked={!!preferences.holdCreatureCast}
            onChange={event=>onChange("holdCreatureCast",event.target.checked)} /> Opponent casts a creature</label>
          <label><input type="checkbox" checked={!!preferences.holdOtherCast}
            onChange={event=>onChange("holdOtherCast",event.target.checked)} /> Opponent casts a noncreature spell</label>
          <label><input type="checkbox" checked={stackStops.abilities}
            onChange={(event) => onChange("holdNewAbilities", event.target.checked)} /> New ability</label>
        </> : <label><input type="checkbox" checked={preferences.holdNewStack}
          onChange={(event) => onChange("holdNewStack", event.target.checked)} /> New spells and abilities</label>}
        <label><input type="checkbox" checked={preferences.holdCounterableSpells}
          onChange={(event) => onChange("holdCounterableSpells", event.target.checked)} />
          {compact ? "Counterable spell or ability" : "Counterable spells"}</label>
        {compact ? <details className="additional-priority-stops">
          <summary>More stop options</summary>
          {phaseEditor}
          {otherStops}
        </details> : otherStops}
        {compact && <div className="priority-compact-shortcuts">{shortcuts}</div>}
      </div>
    </details>
    {!compact && shortcuts}
  </div>;
}
