import { useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { presentTurn, type MacroPhase, type TurnPresentationInput } from "../tablePresentation";
import { tableSeat } from "../SeatLabel";
import { PRIORITY_STOPS, type PriorityStop } from "../tableAutomation";
import type { OpponentView, TablePreferences } from "../tablePreferences";
import type { TableRenderer } from "../table/session/tablePort";
import styles from "./meridianTurnBar.module.css";
import { beforePriorityDestination, type PriorityDestination } from "./priorityAdvance";
import { MasterVolume } from "./audio/AudioControls";

type Seat = Exclude<OpponentView, "all">;
type StopColumn = Readonly<{ label: string; steps: readonly PriorityStop[] }>;

const combatColumns: readonly StopColumn[] = [
  { label: "After attackers", steps: ["declare_attackers"] },
  { label: "After blockers", steps: ["declare_blockers"] },
  { label: "After damage", steps: ["first_strike_damage", "combat_damage"] },
];

function columns(phase: MacroPhase): readonly StopColumn[] {
  if (phase === "combat") return combatColumns;
  const stops = PRIORITY_STOPS.filter(stop => stop.phase === phase && stop.id !== "before_my_turn");
  return stops.map(stop => ({ label: stop.label, steps: [stop.id] }));
}

function pressed(preferences: TablePreferences, steps: readonly PriorityStop[], seat?: Seat) {
  const active = steps.filter(step => preferences.priorityStops.includes(step)
    || Boolean(seat && preferences.seatPriorityStops[seat]?.includes(step))).length;
  return active && active < steps.length ? "mixed" as const : active > 0;
}

function toggleStops(preferences: TablePreferences, steps: readonly PriorityStop[], seats: readonly Seat[], seat?: Seat): TablePreferences {
  const global = new Set(preferences.priorityStops);
  const scoped = { ...preferences.seatPriorityStops };
  const enable = pressed(preferences, steps, seat) !== true;
  function writeScope(id: Seat, step: PriorityStop, hold: boolean) {
    const current = new Set(scoped[id]);
    if (hold) current.add(step);
    else current.delete(step);
    scoped[id] = [...current];
  }
  for (const step of steps) {
    if (!seat) {
      if (enable) global.add(step);
      else global.delete(step);
    } else if (!enable && global.delete(step)) {
      for (const id of seats) writeScope(id, step, id !== seat);
    } else {
      writeScope(seat, step, enable);
    }
  }
  return { ...preferences, priorityStops: [...global], seatPriorityStops: scoped };
}

const jumpTo: Partial<Record<MacroPhase, PriorityDestination>> = {
  main1: "precombat_main", combat: "combat", main2: "postcombat_main", end: "ending",
};

export function MeridianTurnBar({ value, toolbar, preferences, seats, onUpdate, holding, onAdvance }: {
  value: TurnPresentationInput;
  toolbar: ReactNode;
  preferences: TablePreferences;
  seats: readonly string[];
  onUpdate?: (update: (before: TablePreferences) => TablePreferences) => void;
  holding?: string;
  onAdvance?: (target: PriorityDestination) => void;
}) {
  const turn = presentTurn(value);
  const seat = tableSeat(value.activeSeat);
  const opening = value.turnSequence === 0;
  const number = value.personalTurn ?? (value.turnSequence === 1 ? 1 : undefined);
  const label = opening ? "Opening hands" : number ? `Turn ${number} · ${seat ?? "Table"}`
    : seat ? `Seat ${seat}’s turn` : "Turn";
  const short = opening ? "Start" : number ? `T${number} · ${seat ?? "–"}` : seat ?? "–";
  const availableSeats = seats.flatMap(seat => tableSeat(seat) ?? []);
  const launcher = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState<MacroPhase>();
  const stops = open ? columns(open) : [];
  const future = open && jumpTo[open];
  const destination = future && beforePriorityDestination(value.phase, future) ? future : undefined;

  useLayoutEffect(() => {
    const button = launcher.current;
    const panel = menu.current;
    if (!open || !button || !panel) return;
    const box = button.getBoundingClientRect();
    if (!panel.matches(":popover-open")) panel.showPopover();
    panel.style.top = box.bottom + 5 + "px";
    panel.style.left = Math.max(8, Math.min(box.left, window.innerWidth - panel.offsetWidth - 8)) + "px";
    panel.querySelector<HTMLButtonElement>("button")?.focus({ preventScroll: true });
  }, [open]);

  return <section className={styles.hud} data-testid="turn-status" data-meridian-turn aria-label="Current turn and priority">
    <div className={styles.timeline}>
      <div className={styles.turnInfo}>
        <strong data-testid="active-turn-label" data-seat={seat} data-turn-sequence={value.turnSequence}
          data-short={short}>{label}</strong>
        <small data-testid="priority-label" data-seat={tableSeat(value.prioritySeat)}
          data-visible={!opening && !turn.terminal || undefined} data-short={tableSeat(value.prioritySeat)
            ? "Priority " + value.prioritySeat : "Resolving"} title={holding ?? turn.priority}>
          {holding ?? turn.priority}
        </small>
      </div>
      <ol className={styles.phases} data-testid="phase-rail" aria-label="Turn phases">
        {turn.rail.filter(phase => phase.id !== "untap").map(phase => {
          const inCombat = phase.id === "combat" && phase.state === "current";
          const steps = columns(phase.id).flatMap(column => column.steps);
          const marked = steps.some(step => preferences.priorityStops.includes(step)
            || availableSeats.some(seat => preferences.seatPriorityStops[seat]?.includes(step)));
          return <li key={phase.id} data-current-combat={inCombat || undefined}>
            <button type="button" disabled={!onUpdate} data-held-phase={marked || undefined}
              aria-current={phase.state === "current" ? "step" : undefined}
              aria-expanded={onUpdate ? open === phase.id : undefined}
              aria-label={inCombat ? phase.label : undefined}
              aria-description={inCombat ? turn.exactStep : onUpdate ? "Set priority stops for " + phase.label : undefined}
              title={phase.state === "current" ? turn.exactStep : undefined}
              onClick={event => {
                if (open === phase.id) menu.current?.hidePopover();
                else { launcher.current = event.currentTarget; setOpen(phase.id); }
              }}>{phase.label}{inCombat && <span className={styles.combatStep}>{turn.exactStep}</span>}</button>
          </li>;
        })}
      </ol>
      <small hidden data-testid="exact-step-label">{turn.exactStep}</small>
    </div>
    <MasterVolume />
    <div className={styles.toolbar}>{toolbar}</div>
    {open && onUpdate && <div ref={menu} className={styles.phaseMenu} data-testid="meridian-phase-stops"
      aria-label={(open === "combat" ? "Combat" : turn.rail.find(phase => phase.id === open)?.label) + " priority stops"}
      role="group" popover="auto" onToggle={event => { if (event.newState === "closed") setOpen(undefined); }}
      onKeyDown={event => {
        if (event.key !== "Escape") return;
        event.preventDefault();
        event.stopPropagation();
        menu.current?.hidePopover();
        launcher.current?.focus({ preventScroll: true });
      }}>
      {stops.map(({ label, steps }) => <div key={label} role="group" aria-label={label}>
        <strong>{label}</strong>
        <div className={styles.scopes}>
          {availableSeats.map(seat => <button type="button" key={seat} data-seat={seat}
            aria-pressed={pressed(preferences, steps, seat)}
            onClick={() => onUpdate(before => toggleStops(before, steps, availableSeats, seat))}>{seat}</button>)}
          <button type="button" aria-pressed={pressed(preferences, steps)}
            onClick={() => onUpdate(before => toggleStops(before, steps, availableSeats))}>Every</button>
        </div>
      </div>)}
      {onAdvance && destination && <button className={styles.advance} type="button"
        onClick={() => { menu.current?.hidePopover(); launcher.current?.focus({preventScroll:true}); onAdvance(destination); }}>
        Pass to {turn.rail.find(item => item.id === open)?.label}
      </button>}
    </div>}
  </section>;
}

export function MeridianAutomation({ autoMana, holdPriority, onManaToggle, onPriorityToggle, guided, manaLocked }: {
  guided?: boolean;
  manaLocked?: boolean;
  autoMana: boolean; holdPriority: boolean; onManaToggle: () => void; onPriorityToggle: () => void;
}) {
  return <div className={styles.automation} role="group" aria-label="Play automation">
    <button type="button" aria-pressed={autoMana} disabled={manaLocked} onClick={onManaToggle}
      data-testid="auto-mana-top-toggle">{autoMana ? "Auto-mana" : "Manual mana"}</button>
    {!guided && <button type="button" aria-pressed={holdPriority} onClick={onPriorityToggle}
      data-testid="hold-priority-toggle">{holdPriority ? "Pass priority" : "Hold priority"}</button>}
  </div>;
}

export function useEnterMeridian(tabletop: boolean, onChange?: (renderer: TableRenderer) => void) {
  const restoreFocus = useRef(false);
  useLayoutEffect(() => {
    if (!tabletop || !restoreFocus.current) return;
    restoreFocus.current = false;
    const bar = document.querySelector("[data-meridian-turn]");
    const next = bar?.querySelector<HTMLButtonElement>("[aria-current='step']")
      ?? bar?.querySelector<HTMLButtonElement>("[data-testid='phase-rail'] button");
    next?.focus({ preventScroll: true });
  }, [tabletop]);

  if (tabletop || !onChange) return undefined;
  return () => {
    restoreFocus.current = true;
    onChange("tabletop");
  };
}
