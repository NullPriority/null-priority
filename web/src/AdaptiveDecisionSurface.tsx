import { type ReactNode, useLayoutEffect, useRef, useState } from "react";
import "./adaptive-decision.css";

type DecisionMode = "inactive" | "choice" | "table";
type Preference = "expanded" | "inline";
type Bounds = { width: number; height: number; requiredWidth: number; requiredHeight: number };

export type DecisionPresentation = {
  expanded: boolean;
  toggle: () => void;
};

function measureInline(dock: HTMLElement, surface: HTMLDialogElement): Bounds | null {
  const panel = surface.querySelector<HTMLElement>(".decision-panel");
  const width = dock.clientWidth;
  const height = dock.clientHeight;
  if (!panel || width <= 0 || height <= 0) return null;

  // Measure the existing form at the dock's width with its scroll caps removed.
  // Keep this synchronous so the user only sees the settled presentation.
  surface.style.setProperty("--decision-measure-width", width + "px");
  surface.dataset.measuring = "";
  try {
    const rect = panel.getBoundingClientRect();
    const borderWidth = panel.offsetWidth - panel.clientWidth;
    return {
      width,
      height,
      requiredWidth: Math.ceil(Math.max(rect.width, panel.scrollWidth + borderWidth)),
      requiredHeight: Math.ceil(rect.height),
    };
  } finally {
    delete surface.dataset.measuring;
    surface.style.removeProperty("--decision-measure-width");
  }
}

function sameBounds(before: Bounds | null, after: Bounds | null): boolean {
  return before === after || Boolean(before && after && before.width === after.width && before.height === after.height
    && before.requiredWidth === after.requiredWidth && before.requiredHeight === after.requiredHeight);
}

export function AdaptiveDecisionSurface({ decisionKey, mode, label, suspended, children }: {
  decisionKey: string;
  mode: DecisionMode;
  label: string;
  suspended?: boolean;
  children: (presentation: DecisionPresentation) => ReactNode;
}) {
  const dockRef = useRef<HTMLDivElement>(null);
  const surfaceRef = useRef<HTMLDialogElement>(null);
  const [measured, setMeasured] = useState<{ key: string; bounds: Bounds | null }>();
  const [preference, setPreference] = useState<{ key: string; value: Preference }>();
  const bounds = measured?.key === decisionKey ? measured.bounds : null;
  const overflow = Boolean(bounds && (
    bounds.requiredWidth > bounds.width + 1 || bounds.requiredHeight > bounds.height + 1
  ));
  const manual = preference?.key === decisionKey ? preference.value : undefined;
  const expanded = !suspended && mode === "choice"
    && (manual === "expanded" || (manual !== "inline" && overflow));
  const fit = mode !== "choice" ? mode : overflow ? "overflow" : "fit";

  useLayoutEffect(() => {
    const dock = dockRef.current;
    const surface = surfaceRef.current;
    if (!dock || !surface || mode === "inactive") return;
    let frame: number | undefined;
    function update() {
      frame = undefined;
      const next = measureInline(dock!, surface!);
      setMeasured((current) => current?.key === decisionKey && sameBounds(current.bounds, next)
        ? current : { key: decisionKey, bounds: next });
    }
    function schedule() {
      if (frame === undefined) frame = window.requestAnimationFrame(update);
    }

    const resize = new ResizeObserver(schedule);
    resize.observe(dock);
    const panel = surface.querySelector(".decision-panel");
    if (panel) resize.observe(panel);
    const content = new MutationObserver(schedule);
    content.observe(surface, { childList: true, subtree: true, characterData: true });
    surface.addEventListener("load", schedule, true);
    window.addEventListener("resize", schedule);
    window.visualViewport?.addEventListener("resize", schedule);
    document.fonts?.addEventListener("loadingdone", schedule);
    update();
    return () => {
      if (frame !== undefined) window.cancelAnimationFrame(frame);
      resize.disconnect();
      content.disconnect();
      surface.removeEventListener("load", schedule, true);
      window.removeEventListener("resize", schedule);
      window.visualViewport?.removeEventListener("resize", schedule);
      document.fonts?.removeEventListener("loadingdone", schedule);
    };
  }, [decisionKey, mode]);

  useLayoutEffect(() => {
    const surface = surfaceRef.current;
    if (!surface || surface.matches(":modal") === expanded) return;
    const focused = document.activeElement;
    if (surface.open) surface.close();
    if (expanded) surface.showModal();
    else surface.show();
    if (focused instanceof HTMLElement && surface.contains(focused)) {
      focused.focus({ preventScroll: true });
    }
  }, [expanded]);

  function returnToTable() {
    setPreference({ key: decisionKey, value: "inline" });
  }

  return <div className="decision-dock" data-testid="adaptive-decision" ref={dockRef}
    data-decision-presentation={expanded ? "fullscreen" : "inline"} data-decision-fit={fit}
    data-decision-active={mode !== "inactive" || undefined}
    data-available-width={bounds?.width} data-available-height={bounds?.height}
    data-required-width={bounds?.requiredWidth} data-required-height={bounds?.requiredHeight}>
    <dialog ref={surfaceRef} className="adaptive-decision-surface" open
      role={expanded ? "dialog" : "presentation"} aria-label={expanded ? label : undefined}
      onCancel={(event) => {
        if (event.target !== event.currentTarget) return;
        event.preventDefault();
        returnToTable();
      }}>
      {children({
        expanded,
        toggle: expanded ? returnToTable : () => setPreference({ key: decisionKey, value: "expanded" }),
      })}
    </dialog>
  </div>;
}
