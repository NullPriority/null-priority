import { asRecord, cardName } from "./CardSurface";
import type { JsonValue, LegalAction } from "./generated/protocol";
import { cardActionCost, visibleActionLabel } from "./tablePresentation";
import { type KeyboardEvent as ReactKeyboardEvent, useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from "react";
import { ManaText } from "./ManaText";
import "./table-command-palette.css";

type CommandGroup = "Actions" | "Panels" | "Cards";

export type TableCommand = {
  id: string;
  group: CommandGroup;
  label: string;
  detail?: string;
  keywords?: string;
  select: () => void;
};

const groups: readonly CommandGroup[] = ["Actions", "Panels", "Cards"];
const resultsPerGroup = 18;

export function TableCommandPalette({ getCommands, open, onOpenChange, blocked, hideTrigger = false, shortcutsEnabled = true }: {
  getCommands: () => TableCommand[];
  open: boolean;
  onOpenChange: (open: boolean) => void;
  blocked: boolean;
  hideTrigger?: boolean;
  shortcutsEnabled?: boolean;
}) {
  const titleId = useId();
  const dialog = useRef<HTMLDialogElement>(null);
  const search = useRef<HTMLInputElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const opener = useRef<HTMLElement | null>(null);
  const [query, setQuery] = useState("");
  const commands = useMemo(() => open ? getCommands() : [], [getCommands, open]);
  const tokens = query.trim().toLocaleLowerCase().split(/\s+/).filter(Boolean);
  const matching = tokens.length ? commands.filter(({ label, detail, keywords }) => {
    const text = [label, detail, keywords].filter(Boolean).join(" ").toLocaleLowerCase();
    return tokens.every((token) => text.includes(token));
  }) : commands;

  useEffect(() => {
    if (!open) return;
    if (dialog.current?.open) search.current?.focus({ preventScroll: true });
    else onOpenChange(false);
  }, [onOpenChange, open]);

  useLayoutEffect(() => {
    if (!open || !blocked) return;
    dialog.current?.close();
    onOpenChange(false);
    opener.current = null;
  }, [blocked, onOpenChange, open]);

  function launch(from: EventTarget | null) {
    const panel = dialog.current;
    if (blocked || !panel || panel.open || document.querySelector('dialog:modal, [aria-modal="true"]')) return false;
    opener.current = from instanceof HTMLElement && from !== document.body ? from : trigger.current;
    setQuery("");
    panel.showModal();
    onOpenChange(true);
    return true;
  }

  useEffect(() => {
    if (!shortcutsEnabled) return;
    function shortcut(event: KeyboardEvent) {
      if (event.defaultPrevented || event.isComposing || event.repeat || event.altKey || event.shiftKey
        || (!event.ctrlKey && !event.metaKey) || event.key.toLowerCase() !== "k") return;
      if (event.target instanceof HTMLElement
        && (event.target.isContentEditable || event.target.closest("input, textarea, select"))) return;
      if (launch(document.activeElement)) event.preventDefault();
    }
    document.addEventListener("keydown", shortcut);
    return () => document.removeEventListener("keydown", shortcut);
  }, [blocked, onOpenChange, shortcutsEnabled]);

  function close(restoreFocus: boolean) {
    dialog.current?.close();
    onOpenChange(false);
    if (restoreFocus) {
      const target = opener.current?.isConnected ? opener.current : trigger.current;
      target?.focus({ preventScroll: true });
    }
    opener.current = null;
  }

  function handleKeyDown(event: ReactKeyboardEvent<HTMLDialogElement>) {
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      close(true);
      return;
    }
    const inSearch = event.target === search.current;
    const results = Array.from(dialog.current?.querySelectorAll<HTMLButtonElement>("[data-command-result]") ?? []);
    const index = results.findIndex((button) => button === event.target);
    if (index === -1 && !inSearch) return;
    const step = event.key === "ArrowDown" || (event.key === "Enter" && inSearch) ? 1 : event.key === "ArrowUp" ? -1 : 0;
    if (!step || !results.length) return;
    event.preventDefault();
    const next = inSearch ? step > 0 ? results[0] : results.at(-1)
      : results[(index + step + results.length) % results.length];
    next?.focus();
  }

  return <>
    {!hideTrigger && <button type="button" ref={trigger} className="table-control-toggle" data-testid="open-table-command-palette"
      aria-haspopup="dialog" aria-keyshortcuts="Control+K Meta+K" title="Command palette (Ctrl or ⌘ + K)"
      disabled={blocked} onClick={(event) => launch(event.currentTarget)}>Commands</button>}
    <dialog ref={dialog} className="table-command-palette" aria-labelledby={titleId} data-testid="table-command-palette"
      onKeyDown={handleKeyDown} onCancel={(event) => { event.preventDefault(); close(true); }}>
      <header>
        <h2 id={titleId}>Command palette</h2>
        <button type="button" className="secondary-button" onClick={() => close(true)}>Close</button>
      </header>
      <label>
        <span>Search actions, cards and panels</span>
        <input ref={search} type="search" value={query} autoComplete="off" onChange={(event) => setQuery(event.target.value)} />
      </label>
      <div className="table-command-results">
        {!matching.length && <p role="status">No matching commands.</p>}
        {groups.map((group) => {
          const entries = matching.filter((command) => command.group === group);
          if (!entries.length) return null;
          return <section key={group} role="group" aria-label={group}>
            <h3>{group}</h3>
            {entries.slice(0, resultsPerGroup).map((command) =>
              <button type="button" key={command.id} className="table-command-result"
                data-command-result="" onClick={() => { close(false); command.select(); }}>
                <span><ManaText text={command.label} /></span>
                {command.detail && <small><ManaText text={command.detail} /></small>}
              </button>)}
            {entries.length > resultsPerGroup && <p>Showing {resultsPerGroup} of {entries.length}. Refine your search for more.</p>}
          </section>;
        })}
      </div>
    </dialog>
  </>;
}

export function collectTableCommands({
  choiceDetail, actions, manualMana, actionWindow, visibleCards, stack,
  openStack, openLog, focusCurrentChoice, selectPaletteOffer, pinInspector,
}: {
  choiceDetail?: string;
  actions: readonly LegalAction[];
  manualMana: boolean;
  actionWindow: Parameters<typeof visibleActionLabel>[1];
  visibleCards: ReadonlyMap<string, JsonValue>;
  stack: readonly JsonValue[];
  openStack: () => void;
  openLog: () => void;
  focusCurrentChoice: () => void;
  selectPaletteOffer: (actionId: string) => void;
  pinInspector: (card: JsonValue) => void;
}): TableCommand[] {
  const entries: TableCommand[] = [
    { id: "stack", group: "Panels", label: "Open stack", select: openStack },
    { id: "activity", group: "Panels", label: "Open game log", select: openLog },
  ];
  if (choiceDetail !== undefined) {
    entries.push({ id: "current-choice", group: "Panels", label: "Open current choice",
      detail: choiceDetail, select: focusCurrentChoice });
  }
  for (const action of actions) {
    if (action.mana_ability === true && !manualMana) continue;
    entries.push({ id: action.id, group: "Actions", label: visibleActionLabel(action, actionWindow),
      detail: cardActionCost([action]), keywords: action.action, select: () => selectPaletteOffer(action.id) });
  }
  const cards = new Map(visibleCards);
  for (const item of stack) {
    const { id } = asRecord(item);
    if (typeof id === "string") cards.set(id, item);
  }
  for (const [id, card] of cards) {
    const { n: name } = asRecord(card);
    if (typeof name !== "string" || !name || name === "?") continue;
    entries.push({ id, group: "Cards", label: `Inspect ${cardName(card)}`, select: () => pinInspector(card) });
  }
  return entries;
}
