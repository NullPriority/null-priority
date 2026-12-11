import type { LegalAction } from "./generated/protocol";
import type { PriorityStop } from "./tableAutomation";
import type { TablePreferences } from "./tablePreferences";
import { PriorityStopOptions } from "./TurnStatus";
import type { useTablePriority } from "./useTablePriority";
import { useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { tableSeat } from "./SeatLabel";
import "./priority-controls.css";

export function PriorityControls({ priority, preferences, activations, onToggleStop, onClearStops, onChange, loopControls, opponentSeats = [] }: {
  priority: ReturnType<typeof useTablePriority>;
  preferences: TablePreferences;
  activations: LegalAction[];
  onToggleStop: (stop: PriorityStop) => void;
  onClearStops: () => void;
  onChange: <K extends keyof TablePreferences>(key: K, value: TablePreferences[K]) => void;
  loopControls?: ReactNode;
  opponentSeats?: readonly string[];
}) {
  const [scope, setScope] = useState("all");
  const [open, setOpen] = useState(false);
  const summary = useRef<HTMLElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const seat = tableSeat(scope);
  const selected = seat ? preferences.seatPriorityStops[seat] ?? [] : preferences.priorityStops;
  const count = preferences.priorityStops.length + Object.values(preferences.seatPriorityStops).flat().length;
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
    window.addEventListener("resize", place);
    window.addEventListener("scroll", place, true);
    place();
    return () => {
      observer.disconnect();
      window.removeEventListener("resize", place);
      window.removeEventListener("scroll", place, true);
    };
  }, [open]);

  function toggle(stop: PriorityStop) {
    if (!seat) { onToggleStop(stop); return; }
    const next = selected.includes(stop) ? selected.filter((entry) => entry !== stop) : [...selected, stop];
    onChange("seatPriorityStops", { ...preferences.seatPriorityStops, [seat]: next });
  }
  return <div className="turn-yield turn-yield-dock">
    {loopControls}
    <details className="priority-controls" onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary ref={summary}>Priority stops{count > 0 &&
        <span className="priority-stop-count" aria-label={`${count} selected`}>{count}</span>}</summary>
      <div className="priority-controls-panel" ref={panel}>
        {opponentSeats.length > 0 && <label>Turn scope
          <select aria-label="Priority stop turn" value={scope} onChange={(event) => setScope(event.target.value)}>
            <option value="all">Any seat’s turn</option>
            {opponentSeats.map((id) => <option key={id} value={id}>Seat {id}’s turn</option>)}
          </select>
        </label>}
        <PriorityStopOptions selected={selected} onToggle={toggle} seatScoped={Boolean(seat)} />
        <button type="button" className="secondary-button"
          disabled={!count && !preferences.holdNewStack && !preferences.holdCounterableSpells && !preferences.holdGraveyard}
          onClick={onClearStops}>Clear all priority stops</button>
        <label><input type="checkbox" checked={preferences.holdNewStack}
          onChange={(event) => onChange("holdNewStack", event.target.checked)} /> New spells and abilities</label>
        <label><input type="checkbox" checked={preferences.holdCounterableSpells}
          onChange={(event) => onChange("holdCounterableSpells", event.target.checked)} /> Counterable spells</label>
        <label><input type="checkbox" checked={preferences.holdGraveyard}
          onChange={(event) => onChange("holdGraveyard", event.target.checked)} /> Graveyard activity</label>
        <label><input type="checkbox" checked={preferences.passWithOptionalActivations}
          onChange={(event) => onChange("passWithOptionalActivations", event.target.checked)} /> Auto-pass through optional activations</label>
        {activations.map((action) => <label key={action.id}>
          <input type="checkbox" checked={priority.isSkippingActivation(action)}
            onChange={(event) => priority.skipActivation(action, event.target.checked)} />
          Skip unchanged this game · {action.label ?? "Ability"}
        </label>)}
      </div>
    </details>
    {priority.sync.error
      ? <button type="button" className="link-button" onClick={priority.sync.retry}>Retry syncing priority stops</button>
      : !priority.sync.synced && <small role="status">Syncing priority stops…</small>}
    {priority.held ? <small role="status">Priority held · {priority.held}</small>
      : priority.armed && <small role="status">{priority.waitingOnRequiredChoice ? "A decision is required" : "Passing priority until your turn"}</small>}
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
      disabled={!priority.armed && !priority.canArmPassTurn && !priority.scheduledConcession}
      title={priority.protectionHeld ? "Continue passing past this threat" : "Pass until your turn, pausing for possible protection"}
      onClick={priority.toggleTurnYield}>{priority.scheduledConcession ? "Cancel scheduled concession"
        : priority.armed ? "Cancel pass turn"
        : priority.advancingToFirstMain && !priority.held ? "Cancel advance"
          : priority.turnYieldSelected && priority.held ? "Pass turn anyway" : "Pass turn"}</button>}
  </div>;
}
