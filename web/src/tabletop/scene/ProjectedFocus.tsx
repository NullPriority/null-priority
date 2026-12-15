import { useLayoutEffect, useRef } from "react";
import { followSlab, slabOutline } from "./slabProjection";

// Keep the button's native focus ring until the renderer has supplied real corners.
export function ProjectedFocus() {
  const path = useRef<SVGPathElement>(null);
  useLayoutEffect(() => {
    const line = path.current!;
    const field = line.closest<HTMLElement>("[data-field-renderer]")!;
    let detach: (() => void) | undefined;
    function sync() {
      detach?.();
      const button = field.querySelector<HTMLElement>("button[data-scene-key]:focus");
      const canvas = field.querySelector<HTMLCanvasElement>("[data-field-paint] canvas:not([data-terrain-bridge])");
      if (!button?.dataset.sceneKey || !canvas) return;
      let box = canvas.getBoundingClientRect();
      const observer = new ResizeObserver(() => { box = canvas.getBoundingClientRect(); });
      observer.observe(canvas);
      const stop = followSlab(canvas, button.dataset.sceneKey, corners => {
        const d = slabOutline(corners, {left:0, top:0, width:box.width, height:box.height}, 3);
        line.setAttribute("d", d);
        button.toggleAttribute("data-projected-focus", Boolean(d));
      });
      detach = () => {
        observer.disconnect();
        stop();
        line.removeAttribute("d");
        button.removeAttribute("data-projected-focus");
        detach = undefined;
      };
    }
    const clear = () => detach?.();
    field.addEventListener("focusin", sync);
    field.addEventListener("focusout", clear);
    sync();
    return () => {
      clear();
      field.removeEventListener("focusin", sync);
      field.removeEventListener("focusout", clear);
    };
  }, []);
  return <svg aria-hidden="true" data-focus-ring="" width="100%" height="100%">
    <path ref={path} fill="none" stroke="white" strokeWidth="2.5" />
  </svg>;
}
