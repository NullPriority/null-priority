import type { LanePlacement } from "./scene/boardLayout";
import styles from "./lanePager.module.css";

type Props = {
  lane: LanePlacement;
  caption: string;
  payment?: boolean;
  combat?: "attacker" | "blocker" | "defender";
  onPage: (lane: string, page: number) => void;
};

// Use the browser picker for touch, keyboard and large page counts. Its
// closed label stays short while the open options explain each match.
export function LanePager({lane, caption, payment, combat, onPage}: Props) {
  const types = lane.picker;
  const heading = types ? <label className={styles.picker} data-lane-types="">
    <span aria-hidden="true">{caption}</span>
    <select aria-label={"Seat " + lane.seat + " permanent type"} value={types.current.index}
      onChange={e => onPage(types.key,Number(e.target.value))}>
      {types.options.map(item => <option key={item.kind} value={item.index}>
        {item.label} ({item.count}){item.eligible ? combat ? " · " + combat : payment ? " · Payment" : " · Target" : item.selected ? " · Selected" : ""}
      </option>)}
    </select>
  </label> : <span data-lane-caption title={lane.label}>{caption}</span>;
  if (lane.pages <= 1) return heading;
  const current = lane.current;
  const available = lane.choices?.some(page => page.eligible);
  const matches = lane.choices?.[current].eligible;
  const kind = combat ?? (payment ? "payment" : "target");
  function describe(page: number) {
    const counts = lane.choices?.[page];
    const state = lane.landStates?.[page];
    const label = "Page " + (page + 1) + " of " + lane.pages + (state ? " · " + state : "");
    if (!counts) return label;
    const n = counts.eligible;
    const details = n ? n + " " + (payment ? "eligible for payment" : kind + (n === 1 ? "" : "s")) : "";
    return [label, details, counts.selected ? counts.selected + " selected" : ""].filter(Boolean).join(" · ");
  }
  return <>{heading}<div className={styles.pager} data-fan-occluder="" data-lane-pages={lane.pages}
    data-lane-match={available ? kind : undefined} data-on-match={matches || undefined}>
    <button type="button" aria-label={"Previous " + lane.label + " page"} disabled={current === 0}
      onClick={() => onPage(lane.key, current - 1)}>‹</button>
    <label className={styles.picker} title={describe(current)}>
      <span aria-hidden="true">{current + 1}/{lane.pages}</span>
      <select aria-label={lane.label + " page"} value={current}
        onChange={e => onPage(lane.key, Number(e.target.value))}>
        {Array.from({length:lane.pages}, (_, i) => <option key={i} value={i}>{describe(i)}</option>)}
      </select>
    </label>
    <button type="button" aria-label={"Next " + lane.label + " page"} disabled={current+1 >= lane.pages}
      onClick={() => onPage(lane.key,current+1)}>›</button>
  </div></>;
}
