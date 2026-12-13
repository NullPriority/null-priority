import { useLayoutEffect, useEffect, useRef, useState, type HTMLAttributes, type RefObject } from "react";
import { tableKeyboardActivation } from "../keyboardActivation";

export function useCompactBoards() {
  const [compactBoards, setCompactBoards] = useState(() =>
    window.matchMedia("(max-height: 520px), (max-width: 650px)").matches);
  useEffect(() => {
    const query = window.matchMedia("(max-height: 520px), (max-width: 650px)");
    const update = () => setCompactBoards(query.matches);
    query.addEventListener("change", update);
    return () => query.removeEventListener("change", update);
  }, []);

  return compactBoards;
}

// Preserve the drawing-buffer height while the terminal toolbar replaces
// the live timeline. Resizing it here also rebuilds the floor and shadows.
export function useLoopHeader(enabled: boolean, playing: boolean) {
  const ref = useRef<HTMLElement>(null);
  const measured = useRef(0);
  useLayoutEffect(() => {
    const bar = ref.current;
    if (!enabled || !bar) return;
    if (playing && measured.current) {
      bar.style.minHeight = measured.current + "px";
      return () => { bar.style.removeProperty("min-height"); };
    }
    const observe = () => { measured.current = bar.getBoundingClientRect().height; };
    const observer = new ResizeObserver(observe);
    observer.observe(bar);
    observe();
    return () => observer.disconnect();
  }, [enabled, playing]);
  return ref;
}

export function useSessionInput(tabletop: boolean): HTMLAttributes<HTMLElement> {
  const blockedKeyboardSubmit = useRef(false);
  const lastAbilityClick = useRef<{ time: number; x: number; y: number } | null>(null);
  if (!tabletop) return {};
  return {
      onKeyDownCapture: event => {
        const target = event.target instanceof Element ? event.target : null;
        const editable = Boolean(target?.closest("textarea, select, [contenteditable]:not([contenteditable='false']), input:not([type='checkbox'],[type='radio'],[type='button'],[type='submit'],[type='reset'])"));
        const activation = tableKeyboardActivation(event.nativeEvent, editable);
        if (!activation) return;
        blockedKeyboardSubmit.current = activation !== "allow"
          || Boolean(editable && event.key === "Enter" && target?.closest("#decision-tray"));
        if (activation === "block") {
          event.preventDefault();
          event.stopPropagation();
        }
      },
      onKeyUpCapture: event => {
        if (event.key === "Enter" || event.key === " ") blockedKeyboardSubmit.current = false;
      },
      onClickCapture: event => {
        const target = event.target instanceof Element ? event.target : null;
        if (!event.detail) return;
        const last = lastAbilityClick.current;
        if (target?.closest("[data-ability] button")) {
          lastAbilityClick.current = { time: event.timeStamp, x: event.clientX, y: event.clientY };
        } else if (last && target?.closest("[data-meridian-action-cluster]") && event.timeStamp - last.time < 500
          && Math.hypot(event.clientX - last.x, event.clientY - last.y) < 28) {
          event.preventDefault();
          event.stopPropagation();
        }
      },
      onPointerDownCapture: () => { blockedKeyboardSubmit.current = false; },
      onSubmitCapture: event => {
        if (!blockedKeyboardSubmit.current) return;
        event.preventDefault();
        event.stopPropagation();
      },
  };
}

type Dialog = RefObject<HTMLElement | null>;
export function useChoiceTrap({ activityFullscreen, confirmConcession, actionChoices, zoneBrowser, pinnedCardRef,
  choiceDialogRef, actionPickerRef, zoneDialogRef, previewDialogRef, setPinnedCardRef, setZoneBrowser,
  dismissChoice, setActionChoices, decisionId }: {
  activityFullscreen: boolean; confirmConcession: boolean; actionChoices: readonly unknown[];
  zoneBrowser: unknown; pinnedCardRef: string | null;
  choiceDialogRef: Dialog; actionPickerRef: Dialog; zoneDialogRef: Dialog; previewDialogRef: Dialog;
  setPinnedCardRef: (value: null) => void; setZoneBrowser: (value: null) => void; dismissChoice: () => void;
  setActionChoices: (value: []) => void; decisionId?: string;
}) {
  useEffect(() => {
    if (activityFullscreen || (!confirmConcession && actionChoices.length === 0 && !zoneBrowser && !pinnedCardRef)) return;
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const oldOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const focusFrame = window.requestAnimationFrame(() => {
      const dialog = choiceDialogRef.current ?? actionPickerRef.current ?? zoneDialogRef.current ?? previewDialogRef.current;
      dialog?.querySelector<HTMLElement>("input:not(:disabled), select:not(:disabled), button:not(:disabled)")?.focus({ preventScroll: true });
    });
    function keydown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        event.preventDefault();
        if (pinnedCardRef) {
          setPinnedCardRef(null);
          return;
        }
        if (zoneBrowser) {
          setZoneBrowser(null);
          return;
        }
        dismissChoice();
        setActionChoices([]);
        return;
      }
      const dialog = choiceDialogRef.current ?? actionPickerRef.current ?? zoneDialogRef.current ?? previewDialogRef.current;
      if (event.key !== "Tab" || !dialog) return;
      const controls = [...dialog.querySelectorAll<HTMLElement>("input:not(:disabled), select:not(:disabled), textarea:not(:disabled), button:not(:disabled), [tabindex]:not([tabindex='-1'])")];
      if (!controls.length) return;
      const first = controls[0];
      const last = controls.at(-1)!;
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }
    document.addEventListener("keydown", keydown);
    return () => {
      window.cancelAnimationFrame(focusFrame);
      document.removeEventListener("keydown", keydown);
      document.body.style.overflow = oldOverflow;
      previous?.focus({ preventScroll: true });
    };
  }, [confirmConcession, actionChoices, decisionId, zoneBrowser, pinnedCardRef, activityFullscreen]);
}
