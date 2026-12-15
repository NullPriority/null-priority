import { useLayoutEffect, useRef, useState } from "react";

// The action rail and lazy hand can mount in either order. Do not depend
// on scene compilation, which can take longer than the deal itself.
export function useOpeningReadiness(handSize: number, collapsed: boolean) {
  const control = useRef<HTMLButtonElement>(null);
  const [ready, setReady] = useState(handSize === 0);
  useLayoutEffect(() => {
    const root = control.current?.closest<HTMLElement>(".game-shell");
    const owner = root?.ownerDocument.defaultView;
    if (collapsed) {
      setReady(false);
      return;
    }
    if (ready || !root || !owner) return;
    let deadline: number | undefined;
    let frame = 0;
    const check = () => {
      frame = 0;
      const cards = root.querySelectorAll<HTMLElement>("#meridian-hand [data-fan-entry]");
      if (!cards.length) return;
      const visible = Array.from(cards).filter(card => card.getClientRects().length);
      if (!visible.length) return;
      if (visible.every(card => card.querySelector<HTMLImageElement>("[data-fan-face] img")?.complete)) {
        setReady(true);
      } else if (deadline === undefined) {
        // Wait only for visible prints. On a slow network the labeled
        // cards are still inspectable, and missing art must not trap a seat.
        deadline = owner.setTimeout(() => setReady(true), 1250);
      }
    };
    const schedule = () => { if (!frame) frame = owner.requestAnimationFrame(check); };
    const observer = new MutationObserver(schedule);
    observer.observe(root, {childList:true, subtree:true, attributes:true, attributeFilter:["src","data-fan-entry"]});
    root.addEventListener("load", schedule, true);
    root.addEventListener("error", schedule, true);
    owner.addEventListener("resize", schedule);
    schedule();
    return () => {
      observer.disconnect();
      owner.clearTimeout(deadline);
      owner.cancelAnimationFrame(frame);
      root.removeEventListener("load", schedule, true);
      root.removeEventListener("error", schedule, true);
      owner.removeEventListener("resize", schedule);
    };
  }, [ready, collapsed]);
  return {control, ready};
}
