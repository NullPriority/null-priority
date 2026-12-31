import type { Rect } from "../scene/boardLayout";
import type { ActiveArrival } from "./usePermanentArrivals";
import { arrivalContact } from "./planPermanentArrivals";
import styles from "./arrivalOverlay.module.css";

export function ArrivalOverlay({ active, project }: {
  active: readonly ActiveArrival[];
  project: (row: ActiveArrival["row"]) => Rect;
}) {
  const text = (cue: ActiveArrival) => cue.count > 1 ? cue.count + " tokens entered" : "Entered";
  return <>
    <div className={styles.layer} aria-hidden="true">
      {active.filter(cue => !cue.companion).map(cue => {
        const { x, y, width, height } = project(cue.row);
        return <div key={cue.key} className={styles.note} data-arrival-ref={cue.ref} data-arrival-count={cue.count}
          data-arrival-mode={cue.still ? "still" : "scene"} data-arrival-style={cue.style} data-token-arrival={cue.token || undefined}
          data-landing-destination={cue.token && cue.awaitingContact ? cue.ref : undefined}
          style={{ left: x, top: y, width, height }}>
          {!cue.still && cue.delay > 0 && !cue.awaitingContact && <i className={styles.contact}
            style={{ animationDelay: cue.delay + arrivalContact + "ms" }} />}
          {(cue.still || cue.count > 1) && !cue.awaitingContact && <span style={cue.token && !cue.still && cue.delay
            ? { animationDelay: cue.delay + arrivalContact + "ms" } : undefined}>{text(cue)}</span>}
        </div>;
      })}
    </div>
    <span className={styles.announcement} role="status">{active.filter(cue => cue.still).map(text).join(". ")}</span>
  </>;
}
