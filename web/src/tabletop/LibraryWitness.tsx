import { useLayoutEffect, useRef, useState } from "react";
import { list, record } from "../choices";
import { consecutiveMotion, type BoardMotion } from "./motion/planCues";
import { perspectiveBounds, perspectivePoint, placementFace, type CardPlacement, type Size } from "./scene/boardLayout";
import styles from "./libraryWitness.module.css";
import type { Sleeve } from "./sleeveArt";
import { SleeveLight } from "./SleeveLight";

type Observation = { id: string; count: number; open: boolean; seen: boolean; flip?: number };
export type Witness = { top?: Observation; light?: Sleeve; animate: boolean; projection?: Size };

// Project the rectangular artwork into the same four corners as the upper
// slab. Keep the eye, count and well label in the readable screen plane.
export function faceTransform(row: CardPlacement, size?: Size) {
  if (!size) return;
  const height = placementFace(row);
  const box = perspectiveBounds(row, size, height);
  const left = perspectivePoint(row, size, height).x - box.x;
  const bottom = row.y + row.height;
  const low = perspectivePoint({x:row.x, y:bottom}, size, height).x - box.x;
  const span = perspectivePoint({x:row.x + row.width, y:row.y}, size, height).x - box.x - left;
  const ratio = span / (perspectivePoint({x:row.x + row.width, y:bottom}, size, height).x - box.x - low);
  const m = [span / box.width,0,0,0, (low * ratio - left) / box.height,ratio,0,(ratio - 1) / box.height, 0,0,1,0, left,0,0,1];
  return "matrix3d("+m.join(",")+")";
}

// Keep a single bit of public history only while this exact projected
// identity remains the top card. Never keep the name, artwork or position
// after the principal loses access, including a resync or role change.
export function useLibraryHistory(motion?: BoardMotion) {
  const last = useRef<{ motion: BoardMotion; rows: Map<string, Observation> }>(undefined);
  const before = last.current;
  const rows = new Map<string, Observation>();
  const same = before && motion && before.motion.scope === motion.scope && before.motion.view === motion.view;
  const follows = before && motion && (same || consecutiveMotion(before.motion, motion));
  if (motion) for (const [seat, row] of Object.entries(record(motion.view.state.players))) {
    const player = record(row), top = record(list(player.known_top)[0]);
    if (typeof top.id !== "string" || typeof top.n !== "string" || top.n === "?" || top.fd
      || typeof player.lib_n !== "number" || player.lib_n <= 0) continue;
    const prev = follows ? before?.rows.get(seat) : undefined;
    if (same && prev) { rows.set(seat, prev); continue; }
    const open = player.public_top === true;
    const retained = prev?.id === top.id && prev.count === player.lib_n && prev.seen;
    const fresh = motion.view.receivedAt === undefined || performance.now() - motion.view.receivedAt <= 400;
    const flip = follows && fresh && !document.hidden && (prev?.id !== top.id || open && !prev.open)
      ? motion.view.packetNumber : undefined;
    rows.set(seat, { id: top.id, count: player.lib_n, open, seen: open || retained, flip });
  }
  useLayoutEffect(() => { last.current = motion && { motion, rows }; });
  return rows;
}

export function visibleTop(row: CardPlacement, witness?: Witness) {
  const top = witness?.top;
  if (!top || !row.card || row.card.faceDown || row.card.id !== top.id || top.count !== row.count) return;
  return top.open ? "Revealed" : top.seen ? "Previously revealed" : "Known";
}

export function LibraryWitness({ row, witness, sleeve }: { row: CardPlacement; witness: Witness; sleeve: string }) {
  const label = visibleTop(row, witness);
  const [done, finish] = useState<number>();
  const [failed, mark] = useState<string[]>([]);
  const flip = witness.top?.flip;
  const turning = label && row.card?.artKey !== "waiting-for-print" && row.card?.artKey !== "withheld-print"
    && witness.animate && flip !== undefined && done !== flip;
  const prior = label === "Previously revealed";
  const projection = (turning || prior || witness.light) ? { transformOrigin:"0 0", transform:faceTransform(row,witness.projection) } : undefined;
  const source = [row.card?.art, row.card?.fallbackArt].find(src => src && !failed.includes(src));
  return <>
    {turning && <span style={projection} className={styles.under} aria-hidden="true" data-library-turn={label} key={flip}
      onAnimationEnd={() => finish(flip)}>
      <img alt="" draggable={false} className={styles.underlay} src={sleeve}/>
      <span className={styles.turn}>
        <img alt="" draggable={false} className={styles.back} src={sleeve}/>
        {source ? <img alt="" draggable={false} src={source} className={styles.front} onError={() => mark(old => [...old.slice(-1), source])} />
          : <span className={styles.front}>{row.card?.name}</span>}
      </span>
    </span>}
    {prior && <span className={styles.known} style={projection} aria-hidden="true">
      <img className={styles.underlay} alt="" src={sleeve} draggable={false}/>
      <span>{row.card?.name}</span>
    </span>}
    {label && <span className={styles.eye} data-library-visibility={label} title={label + " · " + row.card?.name} aria-hidden="true">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
        <path d="M2 12Q12 -2 22 12Q12 26 2 12Z"/><circle cx="12" cy="12" r="3.2"/>
        {prior && <path d="M3 3L21 21" />}
      </svg>
    </span>}
    {witness.light && witness.animate && !row.card && Boolean(row.count) &&
      <span key={row.count} style={projection} className={styles.glint} aria-hidden="true"><SleeveLight sleeve={witness.light}/></span>}
  </>;
}
