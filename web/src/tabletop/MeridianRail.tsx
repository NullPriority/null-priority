import { useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { TableResizeHandle } from "../TableResizeHandle";
import styles from "./meridianRail.module.css";

export function MeridianRail({ viewer, activity, stack }: { viewer: ReactNode; activity: ReactNode; stack: ReactNode }) {
  const surface = useRef<HTMLDivElement>(null);
  const [height, setHeight] = useState(0);
  const [size, setSize] = useState<number>();
  useLayoutEffect(() => {
    const node = surface.current;
    if (!node) return;
    const measure = () => setHeight(node.clientHeight);
    const resize = new ResizeObserver(measure);
    resize.observe(node);
    measure();
    return () => resize.disconnect();
  }, []);

  const available = Math.max(0, height - 8);
  const minimum = Math.min(108, Math.round(available * .28));
  const maximum = Math.max(minimum, available - Math.min(148, Math.round(available * .32)));
  const reset = Math.max(minimum, Math.min(maximum, Math.round(available * .40) + 24));
  const viewerHeight = Math.max(minimum, Math.min(maximum, size ?? reset));
  return <div className={styles.split} ref={surface} style={{ "--meridian-viewer-height": viewerHeight + "px" } as CSSProperties}>
    <div className={styles.viewer} data-meridian-viewer-slot>{viewer}</div>
    <TableResizeHandle label="Resize card viewer and activity" axis="y" value={viewerHeight} minimum={minimum} maximum={maximum}
      reset={reset} property="--meridian-live-viewer-height" measureFrom="[data-meridian-viewer-slot]" onResize={setSize} />
    <div id="meridian-stack-activity" tabIndex={-1} role="group" aria-label={stack ? "Stack" : "Activity"}
      className={styles.lower} data-meridian-activity-slot>
      <div hidden={Boolean(stack)}>{activity}</div>
      {stack && <div>{stack}</div>}
    </div>
  </div>;
}
