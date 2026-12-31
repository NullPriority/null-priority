import { useId, useRef, useState, type CSSProperties } from "react";
import { cardImageUrl } from "./CardSurface";
import { roomPrint, type DungeonVisit } from "./dungeonVisit";
import styles from "./dungeonCard.module.css";

function MapFace({ visit }: { visit: DungeonVisit }) {
  const print = roomPrint(visit);
  const [failed, setFailed] = useState<string>();
  const url = print && cardImageUrl({
    n: visit.dungeon, cid: print.cid, printing: { scryfall_id: print.printing },
  }, "normal", 0, { allowDefault: false, preview: true, previewWidth: 488 });
  return <span className={styles.map} aria-hidden="true">
    {url && print && failed !== url ? <>
      <img src={url} alt="" draggable={false} onError={() => setFailed(url)} />
      <svg viewBox="0 0 488 680" data-room-marker={visit.room}>
        <rect className={styles.halo} x={print.x} y={print.y} width={print.width} height={print.height} rx="7"/>
        <rect className={styles.outline} x={print.x} y={print.y} width={print.width} height={print.height} rx="7"/>
        <path d="M-21 -14 8 0 -21 14Z" transform={`translate(${print.x} ${print.y + print.height / 2})`}/>
      </svg>
    </> : <span className={styles.fallback}><span>◆</span>{visit.dungeon}</span>}
  </span>;
}

export function DungeonCard({ visit, seat, style }: {
  visit: DungeonVisit; seat: string; style?: CSSProperties;
}) {
  const id = useId();
  const button = useRef<HTMLButtonElement>(null);
  const label = `Seat ${seat} · ${visit.dungeon} · ${visit.room}`;
  return <>
    <button ref={button} type="button" className={style ? styles.card : styles.compact} style={style}
      data-dungeon-seat={seat} data-current-room={visit.room} aria-label={label} title={label}
      aria-haspopup="dialog" popoverTarget={id} onClick={event => event.stopPropagation()}>
      <MapFace visit={visit} />
      <span className={styles.caption}><span aria-hidden="true">◆ </span>{visit.room}</span>
    </button>
    <section id={id} popover="auto" role="dialog" aria-label={label} className={styles.details}
      onClick={event => event.stopPropagation()} onPointerDown={event => event.stopPropagation()}>
      <header><span>Seat {seat} · Dungeon</span>
        <button type="button" aria-label="Close dungeon map" popoverTarget={id} popoverTargetAction="hide"
          onClick={() => button.current?.focus({ preventScroll: true })}>×</button>
      </header>
      <h2>{visit.dungeon}</h2>
      <MapFace visit={visit} />
      <div className={styles.current} aria-live="polite"><strong>◆ {visit.room}</strong>
        <p>{visit.exits.length ? "Paths to " + visit.exits.join(" · ") : "Final room"}</p>
      </div>
    </section>
  </>;
}
