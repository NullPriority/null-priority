import type { Sleeve } from "./sleeveArt";
import styles from "./sleeveLight.module.css";

// A finite compositor pass on mount and library changes. No canvas uploads,
// per-card animation loops, renderer invalidations or game timers.
export function SleeveLight({ sleeve }: { sleeve: Sleeve }) {
  return <span aria-hidden="true" className={styles.light} data-sleeve={sleeve.style} data-rank={sleeve.rank ?? 0} />;
}
