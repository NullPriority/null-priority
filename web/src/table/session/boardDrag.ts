import type { Dispatch, RefObject, SetStateAction } from "react";
import type { JsonValue, LegalAction } from "../../generated/protocol";
import { asRecord } from "../../CardSurface";
import { isCardDropAction } from "../../tablePresentation";

export function createCardDropHandler(options: {
  blocked: boolean;
  lastDroppedCardRef: RefObject<string>;
  draggedCardRef: RefObject<string>;
  state: () => JsonValue | undefined;
  actions: (ref: string) => readonly LegalAction[];
  choose: (actions: LegalAction[]) => void;
  notify: (message: string) => void;
}) {
  const { lastDroppedCardRef, draggedCardRef } = options;
  return (ref: string) => {
    if (options.blocked || lastDroppedCardRef.current === ref) return;
    lastDroppedCardRef.current = ref;
    window.setTimeout(() => {
      if (lastDroppedCardRef.current === ref) lastDroppedCardRef.current = "";
    }, 250);
    draggedCardRef.current = "";
    const actions = options.actions(ref).filter(isCardDropAction);
    if (actions.length) {
      options.choose(actions);
      return;
    }
    const explanations = asRecord(asRecord(options.state()).action_explanations);
    const message = asRecord(explanations[ref]).message;
    options.notify(typeof message === "string"
      ? message
      : "No server-authorized action is available for this card in the current decision window.");
  };
}

export function watchBoardDrag({ draggedCardRef, dragOverOwnBattlefieldRef, cardDropHandlerRef, setDragRelease }: {
  draggedCardRef: RefObject<string>;
  dragOverOwnBattlefieldRef: RefObject<boolean>;
  cardDropHandlerRef: RefObject<(ref: string) => void>;
  setDragRelease: Dispatch<SetStateAction<number>>;
}) {
  const overOwnBattlefield = (target: EventTarget | null) =>
    target instanceof Element && Boolean(target.closest("[data-own-battlefield='true']"));
  const beginCardDrag = (target: EventTarget | null) => {
    if (!(target instanceof Element)) return;
    const card = target.closest<HTMLElement>("[data-card-ref][draggable='true']:not([data-attack-source='true'])");
    if (card?.dataset.cardRef) {
      draggedCardRef.current = card.dataset.cardRef;
    }
  };
  const finishCardDrag = (overBattlefield: boolean) => {
    const ref = draggedCardRef.current;
    if (!ref) {
      dragOverOwnBattlefieldRef.current = false;
      return;
    }
    if (ref && overBattlefield) cardDropHandlerRef.current(ref);
    dragOverOwnBattlefieldRef.current = false;
    setDragRelease((value) => value + 1);
    window.setTimeout(() => { draggedCardRef.current = ""; }, 0);
  };
  const trackNativeDrag = (event: globalThis.DragEvent) => {
    beginCardDrag(event.target);
    dragOverOwnBattlefieldRef.current = overOwnBattlefield(event.target);
  };
  const finishNativeDrop = (event: globalThis.DragEvent) => {
    finishCardDrag(overOwnBattlefield(event.target));
  };
  const finishNativeDrag = () => {
    finishCardDrag(dragOverOwnBattlefieldRef.current);
  };
  const finishPointerDrag = (event: PointerEvent) => {
    const target = document.elementFromPoint(event.clientX, event.clientY);
    finishCardDrag(overOwnBattlefield(target));
  };
  const beginPointerDrag = (event: PointerEvent) => {
    if (event.button === 0) beginCardDrag(event.target);
  };
  window.addEventListener("pointerdown", beginPointerDrag);
  window.addEventListener("dragover", trackNativeDrag);
  window.addEventListener("drop", finishNativeDrop);
  window.addEventListener("dragend", finishNativeDrag);
  window.addEventListener("pointerup", finishPointerDrag);
  return () => {
    window.removeEventListener("pointerdown", beginPointerDrag);
    window.removeEventListener("dragover", trackNativeDrag);
    window.removeEventListener("drop", finishNativeDrop);
    window.removeEventListener("dragend", finishNativeDrag);
    window.removeEventListener("pointerup", finishPointerDrag);
  };
}
