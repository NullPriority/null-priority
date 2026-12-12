import { type KeyboardEvent, type RefObject, useRef } from "react";
import type { ProjectedView } from "./protocol";

type StagedInteraction = {
  actionId: string;
  view: ProjectedView | null;
  opener?: HTMLElement;
};

export function dismissInlineChoiceOnEscape(event: KeyboardEvent, dismissChoice: () => void) {
  if (event.key !== "Escape") return;
  event.preventDefault();
  dismissChoice();
}

export function useStagedChoiceFocus(
  viewRef: RefObject<ProjectedView | null>,
  tableRef: RefObject<HTMLElement | null>,
  hasParkedAction: boolean,
  meridian = false,
) {
  const stagedChoiceRef = useRef<HTMLFormElement | null>(null);
  const stagedInteraction = useRef<StagedInteraction | null>(null);

  function focusOpenedChoice(actionId: string, view: ProjectedView | null, opener?: HTMLElement) {
    const interaction = { actionId, view, opener };
    stagedInteraction.current = interaction;
    const previousFocus = document.activeElement;

    window.requestAnimationFrame(() => {
      const staged = stagedChoiceRef.current;
      const focus = document.activeElement;
      if (stagedInteraction.current !== interaction || viewRef.current !== view || !staged || staged.contains(focus)) return;
      // The adaptive dialog may put native focus on the panel rather than inside the form.
      if (focus !== document.body && focus !== previousFocus && focus !== staged.closest("#decision-tray")) return;
      const field = meridian ? staged.querySelector<HTMLElement>(
        'input:not([type="hidden"]):not(:disabled), select:not(:disabled), [data-keyboard-choice]:not(:disabled)',
      ) : null;
      (field ?? staged.querySelector<HTMLElement>("button:not(:disabled)"))?.focus({ preventScroll: true });
    });
  }

  function restoreChoiceLauncher(actionId: string | undefined, view: ProjectedView | null) {
    const interaction = stagedInteraction.current;
    const opener = interaction?.opener;
    const focusAtClose = document.activeElement;
    if (!interaction || (!meridian && (!opener || interaction.view !== view)) || interaction.actionId !== actionId
      || !stagedChoiceRef.current?.contains(focusAtClose)) return;
    const offerId = `action-${interaction.actionId}`;

    window.requestAnimationFrame(() => {
      const table = tableRef.current;
      const focus = document.activeElement;
      if (!table || stagedInteraction.current !== interaction || viewRef.current !== view
        || stagedChoiceRef.current) return;
      const tray = table.querySelector<HTMLElement>("#decision-tray");
      if (focus !== document.body && focus !== opener && focus !== focusAtClose && focus !== tray) return;
      if (opener && table.contains(opener) && !opener.matches(':disabled, [aria-disabled="true"]')
        && (!meridian || opener.getClientRects().length > 0)) {
        opener.focus({ preventScroll: true });
      } else if (meridian) {
        const card = opener?.dataset.fanEntry ?? opener?.dataset.cardRef;
        const escaped = card && CSS.escape(card);
        const survivor = escaped && [...table.querySelectorAll<HTMLElement>(`[data-fan-entry="${escaped}"], [data-card-ref="${escaped}"]`)]
          .find(node => node.getClientRects().length > 0 && !node.matches(':disabled, [aria-disabled="true"]'));
        (survivor || tray)?.focus({ preventScroll: true });
      } else if (opener?.dataset.testid === offerId) {
        tray?.querySelector<HTMLElement>(`[data-testid="${CSS.escape(offerId)}"]:not(:disabled)`)
          ?.focus({ preventScroll: true });
      } else if (opener?.dataset.cardRef) {
        // Returning to the table can remount the card that launched the draft.
        const candidates = table.querySelectorAll<HTMLElement>(
          `.actionable[data-card-ref="${CSS.escape(opener.dataset.cardRef)}"][tabindex="0"]:not([aria-disabled="true"])`,
        );
        if (candidates.length === 1) candidates[0].focus({ preventScroll: true });
      }
    });
  }

  function focusCurrentChoice() {
    window.requestAnimationFrame(() => {
      const tray = tableRef.current?.querySelector<HTMLElement>(hasParkedAction ? ".manual-cast-draft" : "#decision-tray");
      const first = tray?.querySelector<HTMLElement>("button:not(:disabled), input:not(:disabled), select:not(:disabled)");
      (first ?? tray)?.focus({ preventScroll: true });
    });
  }

  return { stagedChoiceRef, focusCurrentChoice, focusOpenedChoice, restoreChoiceLauncher };
}
