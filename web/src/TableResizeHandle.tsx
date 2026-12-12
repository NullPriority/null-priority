import { useRef } from "react";

export function TableResizeHandle({ label, axis, value, minimum, maximum, reset, property, onResize, measureFrom }: {
  label: string;
  axis: "x" | "y";
  value: number;
  minimum: number;
  maximum: number;
  reset: number;
  property: string;
  measureFrom?: string;
  onResize: (size: number) => void;
}) {
  const drag = useRef<{ element: HTMLElement; start: number; size: number } | null>(null);
  const clamp = (size: number) => Math.round(Math.max(minimum, Math.min(maximum, size)));
  const coordinate = (event: { clientX: number; clientY: number }) => axis === "x" ? -event.clientX : event.clientY;
  const measure = (element: HTMLElement) => {
    const selector = measureFrom ?? (axis === "x" ? ":scope > .table-sidebar" : undefined);
    const region = selector ? element.querySelector<HTMLElement>(selector) : element;
    const bounds = region?.getBoundingClientRect();
    return (axis === "x" ? bounds?.width : bounds?.height) ?? value;
  };
  function cancel() {
    drag.current?.element.style.removeProperty(property);
    drag.current = null;
  }

  return <div className={`table-resize-handle table-resize-${axis}`} role="separator" tabIndex={0}
    aria-label={label} aria-orientation={axis === "x" ? "vertical" : "horizontal"}
    aria-valuemin={minimum} aria-valuemax={maximum} aria-valuenow={value}
    title={`${label}. Double-click to switch between default and maximum size.`}
    onDoubleClick={() => onResize(value === maximum ? reset : maximum)}
    onPointerDown={(event) => {
      const element = event.currentTarget.parentElement;
      if (!element || event.button !== 0 || drag.current) return;
      event.currentTarget.setPointerCapture(event.pointerId);
      drag.current = { element, start: coordinate(event), size: measure(element) };
    }}
    onPointerMove={(event) => {
      const current = drag.current;
      if (current) current.element.style.setProperty(property, clamp(current.size + coordinate(event) - current.start) + "px");
    }}
    onPointerUp={(event) => {
      const current = drag.current;
      if (!current) return;
      cancel();
      if (coordinate(event) !== current.start) onResize(clamp(current.size + coordinate(event) - current.start));
    }}
    onLostPointerCapture={cancel}
    onKeyDown={(event) => {
      const element = event.currentTarget.parentElement;
      const adjust = event.key === (axis === "x" ? "ArrowLeft" : "ArrowDown") ? 20
        : event.key === (axis === "x" ? "ArrowRight" : "ArrowUp") ? -20 : 0;
      if (!element || !adjust && event.key !== "Home" && event.key !== "End") return;
      event.preventDefault();
      onResize(clamp(adjust ? measure(element) + adjust : event.key === "Home" ? minimum : maximum));
    }} />;
}
