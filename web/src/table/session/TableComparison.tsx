import type { TableSnapshot } from "./selectTableSnapshot";
import styles from "./comparison.module.css";

export default function TableComparison({ snapshot }: { snapshot: TableSnapshot }) {
  return <aside className={styles.comparison} inert aria-hidden="true" data-testid="table-comparison"
    data-view-revision={snapshot.epoch.revision}>
    <strong>Table comparison</strong>
    <span>{snapshot.phase} · {snapshot.step} · Stack {snapshot.stackDepth}</span>
    <ul>
      {snapshot.seats.map(seat => <li key={seat.seat} data-seat={seat.seat} data-permanent-count={seat.battlefield}>
        <b>{seat.seat}</b><span>{seat.life ?? "?"} life</span><span>{seat.battlefield} on field</span>
      </li>)}
    </ul>
  </aside>;
}
