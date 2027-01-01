import { createContext, type KeyboardEvent, type ReactNode, useLayoutEffect, useRef, useState } from "react";
import "./adaptive-decision.css";
import "./tabletop/choiceSizing.css";

type ChoiceDock = {

  docked: boolean;
  reviewingCards: boolean;
  reviewCards?: (opener: HTMLButtonElement) => void;
};

export const ChoiceDockContext = createContext<ChoiceDock>({  docked: false, reviewingCards: false });

type DecisionMode = "inactive" | "choice" | "table";
type Preference = "expanded" | "inline";

export type DecisionPresentation = {
  expanded: boolean;
  docked?: boolean;
  toggle: () => void;
};

// Probe the actual wrapped controls. The surface is positioned independently
// of the board, so growing it never moves a card or changes a legal hit target.
function fitDock(surface: HTMLDialogElement) {
  const form = surface.querySelector("form.contextual-decision:not([hidden])");
  const fields = form?.querySelector<HTMLElement>(".contextual-fields");
  if (!form || !fields || !fields.querySelector(".choice-form-fields") ||
    form.matches(".combat-decision, .search-decision, .trigger-order-decision") ||
    fields.querySelector(".card-choice-layout, .inspected-library-cards, .choice-partition, .np-piles, .mana-pool, .mana-modes")) {
    surface.style.removeProperty("--choice-fit-width");
    return;
  }
  const scroll = fields.scrollTop;
  const dense = fields.querySelector(".seat-target-group, .choice-options, .copy-targets, .target-allocation");
  const sizes = dense ? [24, 34, 44, 56, 68] : [21, 28, 36];
  let best = sizes[0];
  let leastOverflow = Infinity;
  let previousWidth = 0;
  for (const width of sizes) {
    surface.style.setProperty("--choice-fit-width", width + "rem");
    const actual = surface.clientWidth;
    if (previousWidth === actual) break;
    previousWidth = actual;
    const overflow = fields.scrollHeight - fields.clientHeight + fields.scrollWidth - fields.clientWidth
      + form.scrollHeight - form.clientHeight + surface.scrollHeight - surface.clientHeight;
    if (overflow < leastOverflow) {
      leastOverflow = overflow;
      best = width;
    }
    if (overflow <= 1) break;
  }
  surface.style.setProperty("--choice-fit-width", best + "rem");
  fields.scrollTop = scroll;
  // Wrapping changes the focused option's row. Keep it in the field viewport
  // without moving the board or scrolling the rest of the page.
  const focused = document.activeElement;
  if (focused && fields.contains(focused)) {
    const target = (focused.closest(".choice-option") ?? focused).getBoundingClientRect();
    const viewport = fields.getBoundingClientRect();
    if (target.top < viewport.top) fields.scrollTop -= viewport.top - target.top;
    else if (target.bottom > viewport.bottom) fields.scrollTop += target.bottom - viewport.bottom;
  }
}

function jumpToTarget(event: KeyboardEvent<HTMLDialogElement>) {
  if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey ||
    (event.key !== "Home" && event.key !== "End")) return;
  const input = event.target;
  if (!(input instanceof HTMLInputElement) || input.type !== "checkbox") return;
  const options = input.closest(".target-group .seat-target-options")
    ?.querySelectorAll<HTMLInputElement>('input[type="checkbox"]:enabled');
  if (!options?.length) return;
  event.preventDefault();
  event.stopPropagation();
  const target = options[event.key === "Home" ? 0 : options.length - 1];
  target.focus({ preventScroll: true });
  (target.closest(".choice-option") ?? target).scrollIntoView({ block: "nearest", inline: "nearest" });
}

export function AdaptiveDecisionSurface({ decisionKey, mode, label, suspended, onReturnToField, children }: {
  decisionKey: string;
  mode: DecisionMode;
  label: string;
  suspended?: boolean;

  onReturnToField?: () => void;
  children: (presentation: DecisionPresentation) => ReactNode;
}) {
  const dockRef = useRef<HTMLDivElement>(null);
  const surfaceRef = useRef<HTMLDialogElement>(null);
  const toggleRef = useRef<HTMLButtonElement>(null);
  const reviewOpener = useRef<{ key: string; button: HTMLButtonElement } | null>(null);
  const [preference, setPreference] = useState<{ key: string; value: Preference }>();
  const [reviewKey, setReviewKey] = useState<string>();
  const manual = preference?.key === decisionKey ? preference.value : undefined;
  const reviewingCards = Boolean(!suspended && mode === "choice" && reviewKey === decisionKey);
  const wide = Boolean(!suspended && mode === "choice" && manual !== "inline" && !reviewingCards);
  const collapsed = Boolean(mode === "choice" && manual === "inline");
  const modal = reviewingCards;
  const expanded = wide || modal;

  useLayoutEffect(() => {
    const surface = surfaceRef.current;
    if (!surface || surface.matches(":modal") === modal) return;
    const focused = document.activeElement;
    if (surface.open) surface.close();
    if (modal) surface.showModal();
    else surface.show();
    if (reviewingCards) {
      const option = surface.querySelector<HTMLButtonElement>('.card-choice-button[aria-pressed="true"]')
        ?? surface.querySelector<HTMLButtonElement>(".card-choice-button:not(:disabled)");
      (option ?? toggleRef.current)?.focus();
      return;
    }
    if (reviewOpener.current) {
      const opener = reviewOpener.current;
      // A nested modal can temporarily suspend review without closing it.
      if (opener.key === decisionKey && reviewKey === decisionKey) return;
      reviewOpener.current = null;
      if (opener.key === decisionKey) {
        const trigger=opener.button.isConnected ? opener.button : surface.querySelector<HTMLButtonElement>("[data-library-review]");
        trigger?.focus({preventScroll:true});
      }
      return;
    }
    if (focused instanceof HTMLElement && surface.contains(focused)) {
      focused.focus({ preventScroll: true });
    }
  }, [decisionKey, modal, reviewKey, reviewingCards]);

  useLayoutEffect(() => {
    const surface = surfaceRef.current;
    const shell = surface?.closest(".game-shell");
    const header = shell?.querySelector(".game-topbar");
    if (!wide || !surface) return;
    // Keep the guide visible during assignment, search and other wide choices.
    // Both tutorial types can change height independently of the phase rail.
    const guide = shell?.querySelector(".live-lesson");
    const place = () => {
      if (header) {
        const bottom = Math.max(header.getBoundingClientRect().bottom, guide?.getBoundingClientRect().bottom ?? 0);
        surface.style.setProperty("--meridian-choice-top", Math.ceil(bottom) + "px");
      }
      fitDock(surface);
    };
    const resize = new ResizeObserver(place);
    if (header) resize.observe(header);
    else if (shell) resize.observe(shell);
    const changes = new MutationObserver(place);
    changes.observe(surface, { subtree: true, childList: true, characterData: true });
    document.fonts?.addEventListener("loadingdone", place);
    if (guide) resize.observe(guide);
    window.addEventListener("resize", place);
    place();
    return () => {
      resize.disconnect();
      changes.disconnect();
      document.fonts?.removeEventListener("loadingdone", place);
      surface.style.removeProperty("--choice-fit-width");
      window.removeEventListener("resize", place);
      surface.style.removeProperty("--meridian-choice-top");
    };
  }, [wide, decisionKey]);

  function returnToTable() {
    if (reviewingCards) {
      setReviewKey(undefined);
      return;
    }
    if (wide && onReturnToField) {
      onReturnToField();
      return;
    }
    setPreference({ key: decisionKey, value: "inline" });
    if (wide) toggleRef.current?.focus({ preventScroll: true });
  }

  return <div className="decision-dock" data-testid="adaptive-decision" ref={dockRef}
    data-decision-presentation={reviewingCards ? "card-review" : wide ? "wide-dock" : collapsed ? "collapsed-dock" : "inline"} data-decision-fit={mode}
    data-decision-active={mode !== "inactive" || undefined}>
    <dialog ref={surfaceRef} className="adaptive-decision-surface" open
      inert={suspended || undefined}
      role={modal ? "dialog" : wide || collapsed ? "region" : "presentation"} aria-label={expanded || collapsed ? label : undefined}
      onKeyDown={reviewingCards ? event => {
        if (event.key !== "Escape") return;
        event.preventDefault();
        event.stopPropagation();
        returnToTable();
      } : wide ? jumpToTarget : undefined}
      onCancel={(event) => {
        if (event.target !== event.currentTarget) return;
        event.preventDefault();
        returnToTable();
      }}>
      {(wide || collapsed || reviewingCards) && <header className="meridian-choice-header">
        {!reviewingCards && <strong>{label}</strong>}
        <button ref={toggleRef} type="button" className="link-button" onClick={wide || reviewingCards ? returnToTable
          : () => setPreference({ key: decisionKey, value: "expanded" })}>
          {reviewingCards ? "Back to choices" : wide ? "Show battlefield" : "Return to choice"}
        </button>
      </header>}
      <ChoiceDockContext.Provider value={{
         docked: wide || collapsed || reviewingCards, reviewingCards,
        reviewCards: wide ? (opener) => {
          reviewOpener.current = { key: decisionKey, button: opener };
          setReviewKey(decisionKey);
        } : undefined,
      }}>
        {children({
          expanded,
          docked: true,
          toggle: expanded ? returnToTable : () => setPreference({ key: decisionKey, value: "expanded" }),
        })}
      </ChoiceDockContext.Provider>
    </dialog>
  </div>;
}
