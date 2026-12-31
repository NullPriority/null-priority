import { useLayoutEffect, useRef, useState } from "react";
import { record } from "../choices";
import { consecutiveMotion, recentPublicEvents, type BoardMotion } from "./motion/planCues";
import { perspectiveBounds, perspectivePoint, placementFace, type CardPlacement, type Size } from "./scene/boardLayout";
import styles from "./libraryWitness.module.css";
import type { Sleeve } from "./sleeveArt";
import { SleeveLight } from "./SleeveLight";
import { observeTop, type Observation } from "./motion/knownTop";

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
  const shuffled = new Set<string>();
  if (before && motion && follows && !same) for (const event of recentPublicEvents(before.motion, motion)) {
    const receipt = record(event.motion);
    if (event.c === "library.shuffle" && receipt.v === 1 && receipt.kind === "shuffle"
      && typeof receipt.seat === "string") shuffled.add(receipt.seat);
  }
  if (motion) for (const [seat, row] of Object.entries(record(motion.view.state.players))) {
    const prev = follows && !shuffled.has(seat) ? before?.rows.get(seat) : undefined;
    const fresh = motion.view.receivedAt === undefined || performance.now() - motion.view.receivedAt <= 400;
    const flip = follows && fresh && !document.hidden && !shuffled.has(seat) ? motion.view.packetNumber : undefined;
    const top = same && prev ? prev : observeTop(row, prev, flip);
    if (top) rows.set(seat, top);
  }
  useLayoutEffect(() => { last.current = motion && { motion, rows }; });
  return rows;
}

export function visibleTop(row: CardPlacement, witness?: Witness) {
  const top = witness?.top;
  if (!top || !row.card || row.card.faceDown || row.card.id !== top.id || top.count !== row.count) return;
  return top.open ? "Revealed" : top.seen ? "Previously revealed" : "Known";
}

export function LibraryWitness({ row, witness, sleeve, traveling }: {
  row: CardPlacement; witness: Witness; sleeve: string; traveling?: boolean;
}) {
  const label = visibleTop(row, witness);
  const [done, finish] = useState<number>();
  const [failed, mark] = useState<string[]>([]);
  const [decoded, ready] = useState<string>();
  const [landed, setLanded] = useState(false);
  const flip = witness.top?.flip;
  useLayoutEffect(() => {
    if (!label || !witness.animate || document.hidden) setLanded(false);
    else if (traveling) setLanded(true);
  }, [traveling, label, witness.animate]);
  if (traveling) return null;
  // The destination already paints the viewer's actual print in either
  // renderer. Dissolve the incoming sleeve over it without a second flip.
  const reveal = landed && label && witness.animate && !document.hidden;
  const known = witness.top?.known ?? 0;
  const turning = !reveal && label && row.card?.artKey !== "waiting-for-print" && row.card?.artKey !== "withheld-print"
    && witness.animate && flip !== undefined && done !== flip;
  const prior = label === "Previously revealed";
  const projection = (reveal || turning || prior || witness.light) ? { transformOrigin:"0 0", transform:faceTransform(row,witness.projection) } : undefined;
  const source = [row.card?.art, row.card?.fallbackArt].find(src => src && !failed.includes(src));
  return <>
    {reveal && <img alt="" draggable={false} src={sleeve} style={projection} className={styles.reveal}
      data-library-reveal={label} aria-hidden="true" data-waiting={row.card?.artKey === "waiting-for-print" || undefined}
      onAnimationEnd={() => { finish(flip); setLanded(false); }} />}
    {turning && <span style={projection} className={styles.under} aria-hidden="true" data-library-turn={label} key={flip}
      onAnimationEnd={() => finish(flip)}>
      <img alt="" draggable={false} className={styles.underlay} src={sleeve}/>
      <span className={styles.turn} style={source && source !== decoded ? { animationPlayState: "paused" } : undefined}>
        <img alt="" draggable={false} className={styles.back} src={sleeve}/>
        {source ? <img key={source} alt="" draggable={false} src={source} className={styles.front} decoding="sync"
          onLoad={event => { if (event.currentTarget.naturalWidth) ready(source); }}
          onError={() => mark(old => [...old.slice(-1), source])} />
          : <span className={styles.front}>{row.card?.name}</span>}
      </span>
    </span>}
    {prior && <span className={styles.known} style={projection} aria-hidden="true">
      <img className={styles.underlay} alt="" src={sleeve} draggable={false}/>
      <span>{row.card?.name}</span>
    </span>}
    {label && <span className={styles.eye} data-library-visibility={label} data-known-top-count={known}
      title={label + " · " + row.card?.name + (known > 1 ? " · Inspect top " + known : "")} aria-hidden="true">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
        <path d="M2 12Q12 -2 22 12Q12 26 2 12Z"/><circle cx="12" cy="12" r="3.2"/>
        {prior && <path d="M3 3L21 21" />}
      </svg>
      {known > 1 && <span>{known}</span>}
    </span>}
    {witness.light && witness.animate && !row.card && Boolean(row.count) &&
      <span key={row.count} style={projection} className={styles.glint} aria-hidden="true"><SleeveLight sleeve={witness.light}/></span>}
  </>;
}
