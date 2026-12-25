import { useLayoutEffect, type RefObject } from "react";

/**
 * Keeps an anchored overlay positioned by running `place` in a layout effect
 * and re-running it when the panel resizes, the window resizes, or an ancestor
 * scrolls inside `doc`.
 */
export function useAnchoredPlacement<T extends HTMLElement>(
  ref: RefObject<T | null>,
  doc: Document,
  place: (node: T, win: Window) => void,
  deps: readonly unknown[] = [],
) {
  useLayoutEffect(() => {
    const node = ref.current;
    const win = doc.defaultView;
    if (!node || !win) return;

    const run = () => place(node, win);
    const observer = new win.ResizeObserver(run);
    observer.observe(node);
    run();
    win.addEventListener("resize", run);
    doc.addEventListener("scroll", run, true);
    return () => {
      observer.disconnect();
      win.removeEventListener("resize", run);
      doc.removeEventListener("scroll", run, true);
    };
  }, [ref, doc, ...deps]);
}
