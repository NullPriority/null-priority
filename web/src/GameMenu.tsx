import { useId, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import "./game-menu.css";
import { FullscreenToggle } from "./FullscreenToggle";
import { BugReport } from "./BugReport";
import type { useTablePriority } from "./useTablePriority";
import type { GameLifecycle, SystemStatus } from "./api";

export type MoveFeedback = { interactionId: string; action: string; receipt: string; revision: number; roundTripMs: number };

export function BuildIdentity({ system }: { system: SystemStatus | null }) {
  const database = system?.card_data.database;
  const dateLabel = (timestamp: string | null | undefined) => timestamp ? new Date(timestamp).toLocaleDateString() : "Unavailable";
  return <dl data-testid="build-identity">
    <div><dt>Browser build</dt><dd>{__QUORUNE_CLIENT_BUILD__}</dd></div>
    <div><dt>Server build</dt><dd>{system?.build ?? "Unavailable"}</dd></div>
    <div><dt>Oracle card data</dt><dd>{dateLabel(database?.oracle_updated_at)}</dd></div>
    <div><dt>Card rulings</dt><dd>{dateLabel(database?.rulings_updated_at)}</dd></div>
  </dl>;
}

export function GameMenu({ system, lifecycle, decision, move, disabled, priority, gameId, onConcede, quick, settings, children, summaryId }: {
  system: SystemStatus | null;
  lifecycle: GameLifecycle | null;
  decision?: string;
  move: MoveFeedback | null;
  disabled: boolean;
  gameId: string;
  priority: Pick<ReturnType<typeof useTablePriority>,
    "canScheduleConcession" | "scheduledConcession" | "scheduleConcession" | "cancelConcession">;
  onConcede?: () => void;
  quick?: ReactNode;
  settings?: ReactNode;
  children?: ReactNode;
  summaryId?: string;
}) {
  const [section, setSection] = useState<"match" | "display" | "about">("match");
  const trigger = useRef<HTMLElement>(null);
  const [expanded, setExpanded] = useState(false);
  useLayoutEffect(() => {
    const item = trigger.current;
    const bar = item?.closest<HTMLElement>(".game-shell[data-tabletop] .game-topbar");
    if (!expanded || !bar || !item) return;
    const owner = item.ownerDocument.defaultView!;
    const place = () => item.parentElement?.style.setProperty("--meridian-menu-top",
      Math.max(0, Math.ceil(bar.getBoundingClientRect().bottom) + 4) + "px");
    const changes = new ResizeObserver(place);
    changes.observe(bar);
    owner.addEventListener("resize", place);
    place();
    return () => { changes.disconnect(); owner.removeEventListener("resize", place); };
  }, [expanded]);
  const client = __QUORUNE_CLIENT_BUILD__;
  const server = system?.build ?? "Unavailable";
  const database = system?.card_data.database;

  function exportFeedback() {
    const evidence = {
      client,
      server,
      protocol: system?.protocol ?? null,
      data: { oracle: database?.oracle_updated_at ?? null, rulings: database?.rulings_updated_at ?? null },
      viewport: { width: window.innerWidth, height: window.innerHeight, pixelRatio: window.devicePixelRatio },
      decision: decision ?? null,
      move,
      lastTableSaveMs: lifecycle?.persistence.last_authoritative_seconds == null
        ? null : Math.round(lifecycle.persistence.last_authoritative_seconds * 1000),
    };
    const url = URL.createObjectURL(new Blob([JSON.stringify(evidence, null, 2)], { type: "application/json" }));
    const download = document.createElement("a");
    download.href = url;
    download.download = "quorune-playtest-feedback.json";
    download.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  return <details className="game-menu" onToggle={event => setExpanded(event.currentTarget.open)} onKeyDown={(event) => {
    const disclosure = event.currentTarget;
    if (event.key !== "Escape" || event.defaultPrevented || !disclosure.open
      || !(event.target instanceof Node) || !disclosure.contains(event.target)) return;
    event.preventDefault();
    event.stopPropagation();
    disclosure.open = false;
    trigger.current?.focus({ preventScroll: true });
  }}>
    <summary id={summaryId} ref={trigger} data-testid="open-game-menu" onClick={event => {
      if (!event.currentTarget.parentElement?.hasAttribute("open")) setSection("match");
    }}>Game menu</summary>
    <div className="game-menu-panel">
      <div className="game-menu-tabs" role="group" aria-label="Game menu sections">
        {([["match", "Match"], ["display", "Table settings"], ["about", "About"]] as const).map(([value, text]) =>
          <button key={value} type="button" className="secondary-button" aria-pressed={section === value}
            onClick={() => setSection(value)}>{text}</button>)}
      </div>
      <div className="game-menu-content">
        <section aria-label="Match controls" hidden={section !== "match"}>
          {quick && <div className="game-menu-quick">{quick}</div>}
          <div className="match-menu-actions">
            <BugReport gameId={gameId} lifecycle={lifecycle} />
            {priority.canScheduleConcession && <DeferredConcessionControl scheduled={priority.scheduledConcession}
              onSchedule={priority.scheduleConcession} onCancel={priority.cancelConcession} />}
            {children}
          </div>
          {onConcede && <div className="game-menu-danger">
            <button type="button" className="action-button danger" data-testid="action-concede"
              disabled={disabled} onClick={(event) => {
                event.currentTarget.closest(".game-menu")?.removeAttribute("open");
                onConcede();
              }}>Concede game</button>
          </div>}
        </section>
        <section aria-label="Table settings" hidden={section !== "display"}>{settings}</section>
        <section aria-label="About Null Priority" hidden={section !== "about"}>
          <BuildIdentity system={system} />
          <button type="button" className="secondary-button" onClick={exportFeedback}>Export playtest feedback</button>
        </section>
      </div>
    </div>
  </details>;
}

function DeferredConcessionControl({ scheduled, onSchedule, onCancel }: {
  scheduled: boolean; onSchedule: () => void; onCancel: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const title = useId();
  return <>
    <button type="button" className="secondary-button" onClick={() => {
      if (scheduled) onCancel();
      else dialog.current?.showModal();
    }}>{scheduled ? "Cancel scheduled concession" : "Concede on my next turn"}</button>
    <dialog ref={dialog} className="choice-dialog table-form-dialog" aria-labelledby={title}>
      <header><h2 id={title}>Concede on my next turn</h2></header>
      <p>Pass your priority until your next turn begins. Required choices still wait for your answer.</p>
      <form method="dialog" onSubmit={onSchedule}>
        <footer>
          <button type="button" className="secondary-button" onClick={() => dialog.current?.close()}>Cancel</button>
          <button type="submit">Schedule concession</button>
        </footer>
      </form>
    </dialog>
  </>;
}

export function GameMenuQuickActions({ showInspection, onInspect, onLog, onResults }: {
  showInspection: boolean; onInspect: () => void; onLog: () => void; onResults?: () => void;
}) {
  return <>
    <button type="button" className="secondary-button" data-testid="inspect-game"
      aria-expanded={showInspection} onClick={onInspect}>Inspect match</button>
    <FullscreenToggle />
    <button type="button" className="secondary-button" data-testid="open-recent-activity" aria-haspopup="dialog"
      onClick={onLog}>Game log</button>
    {onResults && <button type="button" className="secondary-button" onClick={event => {
      event.currentTarget.closest(".game-menu")?.removeAttribute("open");
      onResults();
      window.requestAnimationFrame(() => document.querySelector<HTMLButtonElement>(".session-outcomes .outcome-toggle")?.focus());
    }}>Recent results</button>}
  </>;
}

export function OpponentBoardsControl({ seats, selected, onChange, onOpen }: {
  seats: readonly string[];
  selected: readonly string[];
  onChange: (seat: string, checked: boolean) => void;
  onOpen: () => boolean;
}) {
  return <details className="board-detach">
    <summary>Detach boards</summary>
    <div className="board-detach-options">
      {seats.map(seat => <label key={seat} data-seat={seat}>
        <input type="checkbox" checked={selected.includes(seat)} onChange={event => onChange(seat, event.currentTarget.checked)} />
        Seat {seat}
      </label>)}
      <button type="button" disabled={!seats.some(seat => selected.includes(seat))} onClick={event => {
        if (!onOpen()) return;
        event.currentTarget.closest(".board-detach")?.removeAttribute("open");
        event.currentTarget.closest(".game-menu")?.removeAttribute("open");
      }}>Open detached boards</button>
    </div>
  </details>;
}
