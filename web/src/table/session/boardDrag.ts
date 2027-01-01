import type { RefObject } from "react";
import type { JsonValue, LegalAction } from "../../generated/protocol";
import { asRecord } from "../../CardSurface";
import { isCardDropAction } from "../../tablePresentation";

export function createCardDropHandler(options: {
  blocked: boolean;
  lastDroppedCardRef: RefObject<string>;
  state: () => JsonValue | undefined;
  actions: (ref: string) => readonly LegalAction[];
  choose: (actions: LegalAction[]) => void;
  notify: (message: string) => void;
}) {
  const { lastDroppedCardRef } = options;
  return (ref: string) => {
    if (options.blocked || lastDroppedCardRef.current === ref) return;
    lastDroppedCardRef.current = ref;
    window.setTimeout(() => {
      if (lastDroppedCardRef.current === ref) lastDroppedCardRef.current = "";
    }, 250);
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
