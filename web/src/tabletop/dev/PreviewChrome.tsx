import { useId, useLayoutEffect, useRef, useState, type CSSProperties } from "react";
import {
  generalHolds, nextPhase, nextPreviewVisit, openingVisit, phases, scopes, stepLabel, steps, togglePreviewStop,
  type Scope, type Step, type Stops, type Visit,
} from "./previewPriority";
import styles from "./showcase.module.css";
import { PriorityButtonCluster } from "../PriorityButtonCluster";

export type PreviewEvent = Readonly<{ seat: string; text: string }>;

export function usePreviewTable(interactive: boolean, onEvent?: (event: PreviewEvent) => void) {
  const [visit, setVisit] = useState<Visit>(openingVisit);
  const [available, setAvailable] = useState(interactive);
  const [stops, setStops] = useState<Stops>({});
  const [holds, setHolds] = useState<string[]>([]);

  function advance(target?: Step) {
    const next = nextPreviewVisit(visit, stops, target);
    setVisit(next);
    onEvent?.({ seat: next.seat, text: next.held ? "Held priority · " + stepLabel(next.step) : stepLabel(next.step) });
  }

  return {
    visit, available, stops, holds, interactive,
    toggleStop(step: Step, scope: Scope) { setStops(current => togglePreviewStop(current, step, scope)); },
    toggleHold(hold: string) {
      setHolds(current => current.includes(hold) ? current.filter(item => item !== hold) : [...current, hold]);
    },
    pass() {
      setAvailable(false);
      onEvent?.({ seat: visit.seat, text: "Passed priority in the sample" });
    },
    advance,
    rewind() {
      setVisit(openingVisit);
      setAvailable(interactive);
      onEvent?.({ seat: "A", text: "Rewound to first main in the sample" });
    },
    finish(label: string) {
      setAvailable(false);
      onEvent?.({ seat: visit.seat, text: label });
    },
  };
}

type PreviewTable = ReturnType<typeof usePreviewTable>;

export function PreviewPhases({ table }: { table: PreviewTable }) {
  const [open, setOpen] = useState<{ phase: typeof phases[number]; launcher: HTMLButtonElement }>();
  const menu = useRef<HTMLDivElement>(null);
  const menuId = useId();

  useLayoutEffect(() => {
    const panel = menu.current;
    if (!open || !panel) return;
    if (!panel.matches(":popover-open")) panel.showPopover();
    panel.querySelector<HTMLElement>("button")?.focus();
  }, [open]);

  const columnWidth = open?.phase.steps.length === 3 ? 510 : 180;
  const bounds = open?.launcher.getBoundingClientRect();
  const viewportWidth = open?.launcher.ownerDocument.defaultView?.innerWidth ?? 1366;
  const x = Math.max(12, Math.min(bounds?.left ?? 12, viewportWidth - columnWidth - 12));

  return <div className={styles.phaseBar} aria-label={`Turn ${table.visit.turn} phases`}>
    <span className={styles.turn}>Turn {table.visit.turn} · {table.visit.seat}</span>
    <ol>
      {phases.map(phase => <li key={phase.label} aria-current={phase.steps.some(step => step === table.visit.step) ? "step" : undefined}
        data-has-stop={phase.steps.some(step => table.stops[step]?.length) || undefined}>
        <button type="button" aria-expanded={open?.phase === phase} aria-controls={open?.phase === phase ? menuId : undefined}
          onClick={event => open?.phase === phase ? menu.current?.hidePopover() : setOpen({ phase, launcher: event.currentTarget })}>{phase.label}</button>
      </li>)}
    </ol>
    {open && <div ref={menu} popover="auto" id={menuId} className={styles.phaseMenu}
      role="group" aria-label={open.phase.label + " priority stops"}
      style={{ "--menu-x": x + "px", "--menu-y": (bounds?.bottom ?? 40) + 6 + "px", "--menu-columns": open.phase.steps.length } as CSSProperties}
      onToggle={event => {
        if (event.newState !== "closed") return;
        setOpen(undefined);
        if (open.launcher.ownerDocument.activeElement === open.launcher.ownerDocument.body) open.launcher.focus();
      }}>
      {open.phase.steps.map(step => <fieldset key={step}>
        <legend>{stepLabel(step)}</legend>
        <div className={styles.scopeButtons}>
          {scopes.map(scope => <button type="button" key={scope}
            aria-pressed={table.stops[step]?.includes(scope) ?? false}
            onClick={() => table.toggleStop(step, scope)}>{scope}</button>)}
        </div>
      </fieldset>)}
    </div>}
  </div>;
}

export function PreviewActivity({ events }: { events: readonly PreviewEvent[] }) {
  return <section className={styles.activity} aria-label="Activity">
    <h2 className={styles.sectionTitle}>Activity</h2>
    <ol className={styles.activityList} tabIndex={0} aria-label="Sample activity events">
      {events.map((entry, index) => <li key={events.length - index}><b>{entry.seat}</b>{entry.text}</li>)}
    </ol>
  </section>;
}

export function PreviewPriority({ table }: { table: PreviewTable }) {
  const advance = nextPhase(table.visit.step);
  return <footer className={styles.action} role="group" aria-label="Priority action">
    {table.available ? <PriorityButtonCluster
      primary={<button type="button" onClick={table.pass}>Pass priority</button>}
      secondary={table.visit.seat === "A" && <>
        {advance && <button type="button" onClick={() => table.advance(advance.target)}>{advance.label}</button>}
        <button type="button" onClick={() => table.advance()}>End turn</button>
      </>} /> : <div className={styles.emptyAction} aria-hidden="true" />}
  </footer>;
}

export function PreviewPriorityStops({ table }: { table: PreviewTable }) {
  const [stopsOpen, setStopsOpen] = useState(false);
  const configured = steps.filter(step => table.stops[step.id]?.length);
  return <>
    <button className={styles.stops} type="button" aria-expanded={stopsOpen}
      onClick={() => setStopsOpen(!stopsOpen)}>Priority stops</button>
    {stopsOpen && <section className={styles.stopPanel} aria-label="Priority stops">
      <strong>Phase stops</strong>
      {table.visit.held && <p className={styles.held}>Holding · {stepLabel(table.visit.step)} · Seat {table.visit.seat}</p>}
      {configured.length ? <ul>
        {configured.map(step => <li key={step.id}>{step.label} <span>{table.stops[step.id]?.join(", ")}</span></li>)}
      </ul> : <p>Choose a phase above to add a stop.</p>}
      <fieldset>
        <legend>General holds</legend>
        {generalHolds.map(hold => <label key={hold}><input type="checkbox" checked={table.holds.includes(hold)}
          onChange={() => table.toggleHold(hold)} />{hold}</label>)}
      </fieldset>
    </section>}
  </>;
}

type Modal = "menu" | "rewind" | "concede" | "leave";

export function PreviewMatchControls({ table }: { table: PreviewTable }) {
  const [modal, setModal] = useState<Modal>();
  const dialog = useRef<HTMLDialogElement>(null);
  const launcher = useRef<HTMLButtonElement>(null);
  const heading = useId();

  useLayoutEffect(() => {
    const panel = dialog.current;
    if (!modal || !panel) return;
    if (!panel.open) panel.showModal();
    panel.querySelector<HTMLElement>("[data-preview-safe]")?.focus();
  }, [modal]);

  function open(next: Modal, source: HTMLButtonElement) {
    launcher.current = source;
    setModal(next);
  }

  function finish() {
    if (modal === "rewind") table.rewind();
    else table.finish(modal === "concede" ? "Conceded the sample match" : "Left the sample match");
    dialog.current?.close();
  }

  const title = modal === "rewind" ? "Rewind" : modal === "concede" ? "Concede"
    : modal === "leave" ? "Leave game" : "Game menu";
  return <div className={styles.matchControls}>
    <button type="button" onClick={event => open("rewind", event.currentTarget)}>Rewind</button>
    <button type="button" onClick={event => open("menu", event.currentTarget)}>Game menu</button>
    {modal && <dialog ref={dialog} className={styles.matchDialog} aria-labelledby={heading}
      onClose={() => {
        setModal(undefined);
        launcher.current?.focus({ preventScroll: true });
      }}>
      <h2 id={heading}>{title}</h2>
      {modal === "menu" ? <div className={styles.matchChoices}>
        <button type="button" onClick={() => setModal("concede")}>Concede</button>
        <button type="button" onClick={() => setModal("leave")}>Leave game</button>
      </div> : <p>{modal === "rewind" ? "Return the sample to Turn 8 · First main."
        : modal === "concede" ? "Concede the sample match?" : "Leave the sample match?"}</p>}
      <footer>
        <button type="button" data-preview-safe onClick={() => dialog.current?.close()}>{modal === "menu" ? "Close" : "Cancel"}</button>
        {modal !== "menu" && <button type="button" className={styles.pass} onClick={finish}>{title}</button>}
      </footer>
    </dialog>}
  </div>;
}
