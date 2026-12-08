import { useEffect, useLayoutEffect, useRef, useState, type PointerEvent } from "react";
import { createPortal } from "react-dom";
import "./artwork-hover-preview.css";

export function useArtworkHover(src?: string) {
  const [shown, setShown] = useState<string>();
  const point = useRef({ x: 0, y: 0 });
  const pointerInside = useRef(false);
  const popup = useRef<HTMLImageElement>(null);

  function move(x: number, y: number) {
    point.current = { x, y };
    if (!popup.current) return;
    const { offsetWidth: width, offsetHeight: height } = popup.current;
    const left = x + 18 + width <= window.innerWidth ? x + 18 : x - width - 18;
    popup.current.style.left = `${Math.max(8, Math.min(left, window.innerWidth - width - 8))}px`;
    popup.current.style.top = `${Math.max(8, Math.min(y + 12, window.innerHeight - height - 8))}px`;
  }

  function show(x: number, y: number, image = src) {
    move(x, y);
    setShown(image);
  }

  function hide() { pointerInside.current = false; setShown(undefined); }

  useLayoutEffect(() => { if (shown) move(point.current.x, point.current.y); }, [shown]);
  useEffect(() => { setShown(pointerInside.current ? src : undefined); }, [src]);
  useEffect(() => {
    if (!shown) return;
    function escape(event: KeyboardEvent) { if (event.key === "Escape") hide(); }
    window.addEventListener("keydown", escape);
    window.addEventListener("scroll", hide, true);
    window.addEventListener("resize", hide);
    return () => {
      window.removeEventListener("keydown", escape);
      window.removeEventListener("scroll", hide, true);
      window.removeEventListener("resize", hide);
    };
  }, [shown]);

  return {
    show, hide, move, active: Boolean(shown),
    pointerHandlers: {
      onPointerEnter(event: PointerEvent) {
        if (event.pointerType !== "mouse") return;
        pointerInside.current = true;
        show(event.clientX, event.clientY);
      },
      onPointerMove(event: PointerEvent) { if (event.pointerType === "mouse") move(event.clientX, event.clientY); },
      onPointerLeave: hide,
      onPointerDown: hide,
    },
    preview: shown ? createPortal(<img className="artwork-template-hover" ref={popup} src={shown}
      alt="" aria-hidden="true" data-testid="artwork-hover-preview" />, document.body) : null,
  };
}
