import avatars from "../../../../docs/design/tabletop-ui-v2/avatars.webp";
import styles from "./showcase.module.css";

export function SeatFigure({ portrait, life, hand }: { portrait: number; life: number; hand?: number }) {
  return <span className={styles.seatFigure} data-seat-figure>
    <span className={styles.avatar} aria-hidden="true"
      style={{ backgroundImage: `url(${avatars})`, backgroundPosition: `${portrait * 100 / 3}% center` }} />
    <strong className={styles.life} aria-label={life + " life"}>{life}</strong>
    {hand != null && <span className={styles.seatHand} aria-label={hand + " cards in hand"}>{hand} in hand</span>}
  </span>;
}
