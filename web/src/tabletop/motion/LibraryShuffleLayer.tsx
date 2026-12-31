import { useLayoutEffect, useRef } from "react";
import { reducedMotionQuery } from "../../reducedMotion";
import { meridianCardBackImage } from "../cardBack";
import { consecutiveMotion, type BoardMotion } from "./planCues";
import { libraryShuffles, riffleStart, shuffleDuration } from "./libraryShuffle";
import styles from "./libraryShuffle.module.css";

type Props = {
  motion?: BoardMotion;
  motionEnabled: boolean;
  sleeves: ReadonlyMap<string, { image: string }>;
};

function riffle(layer: HTMLElement, anchor: HTMLElement, seat: string, sleeve: string, delay: number) {
  const bounds = layer.getBoundingClientRect(), box = anchor.getBoundingClientRect();
  const { width, height } = box;
  if (!width || !height || box.right < bounds.left || box.left > bounds.right
    || box.bottom < bounds.top || box.top > bounds.bottom) return;
  const x = box.left - bounds.left, y = box.top - bounds.top;
  // Bring edge piles inboard so both halves stay in the play area.
  const inset = width * .82;
  const dx = Math.max(inset - x, Math.min(0, bounds.width - x - width - inset));
  const dy = (y > bounds.height / 2 ? -1 : 1) * height * .28;
  const pack = layer.ownerDocument.createElement("div");
  pack.className = styles.pack;
  pack.dataset.libraryShuffle = seat;
  Object.assign(pack.style, { left: x + "px", top: y + "px", width: width + "px", height: height + "px" });
  if (anchor.dataset.libraryPlane) {
    pack.style.transformOrigin = "0 0";
    pack.style.transform = anchor.dataset.libraryPlane;
  }
  layer.append(pack);
  const animations: Animation[] = [];
  // A bounded number of packets, independent of the number of cards.
  // Alternate their inner edges down, then square both halves together.
  for (let i = 0; i < 8; i++) {
    const side = i % 2 ? 1 : -1;
    const card = layer.ownerDocument.createElement("img");
    card.draggable = false;
    card.alt = "";
    card.src = sleeve;
    pack.append(card);
    const pose = (spread: number, lift: number, tilt: number, turn: number, height: number) =>
      "translate3d(" + (dx * lift + side * width * spread) + "px," + (dy * lift - i * .8 * lift) + "px,"
      + (height + i * .8) + "px) rotateX(" + (lift * 12) + "deg) rotateY(" + side * tilt + "deg) rotateZ(" + side * turn + "deg)";
    const release = (riffleStart + i * 38) / shuffleDuration;
    const rest = pose(0, 0, 0, 0, 0);
    const split = pose(.53, 1, 24, 9, 31);
    animations.push(card.animate([
      { transform: rest, opacity: 0, offset: 0 },
      { transform: pose(.025, .17, 3, 1, 10), opacity: 1, offset: .055, easing: "ease-out" },
      { transform: split, offset: .25 },
      { transform: split, offset: release, easing: "ease-in" },
      { transform: pose(.32, 1, 2, 3, 14), offset: release + .12, easing: "ease-out" },
      { transform: pose(.21, .9, 0, 2, 13), offset: .79, easing: "ease-in-out" },
      { transform: rest, opacity: 1, offset: .96 },
      { transform: rest, opacity: 0, offset: 1 },
    ], { duration: shuffleDuration, delay, fill: "both" }));
  }
  return () => {
    animations.forEach(animation => animation.cancel());
    pack.remove();
  };
}

export function LibraryShuffleLayer({ motion, motionEnabled, sleeves }: Props) {
  const layer = useRef<HTMLDivElement>(null);
  const prior = useRef<BoardMotion | undefined>(undefined);
  const active = useRef(new Map<string, () => void>());

  useLayoutEffect(() => {
    const node = layer.current!, owner = node.ownerDocument.defaultView!;
    const reduced = reducedMotionQuery(owner);
    const clear = () => active.current.forEach(cancel => cancel());
    let width = node.clientWidth, height = node.clientHeight;
    const resize = new ResizeObserver(() => {
      if (width === node.clientWidth && height === node.clientHeight) return;
      width = node.clientWidth;
      height = node.clientHeight;
      clear();
    });
    resize.observe(node);
    reduced.addEventListener("change", clear);
    owner.document.addEventListener("visibilitychange", clear);
    return () => {
      clear();
      resize.disconnect();
      reduced.removeEventListener("change", clear);
      owner.document.removeEventListener("visibilitychange", clear);
    };
  }, []);

  useLayoutEffect(() => {
    const node = layer.current!, root = node.parentElement, owner = node.ownerDocument.defaultView!;
    const previous = prior.current;
    prior.current = motion;
    if (!motionEnabled || !motion || !previous || !root || owner.document.hidden
      || reducedMotionQuery(owner).matches
      || previous.scope !== motion.scope || previous.view !== motion.view && !consecutiveMotion(previous, motion)) {
      active.current.forEach(cancel => cancel());
      return;
    }
    if (previous.view === motion.view || motion.view.receivedAt !== undefined && performance.now() - motion.view.receivedAt > 400) return;
    for (const { seat, delay } of libraryShuffles(previous, motion)) {
      active.current.get(seat)?.();
      const anchor = root.querySelector<HTMLElement>("[data-seat='" + CSS.escape(seat) + "'] [data-zone-well='lib']");
      if (!anchor) continue;
      const remove = riffle(node, anchor, seat, sleeves.get(seat)?.image ?? meridianCardBackImage(), delay);
      if (!remove) continue;
      const finish = () => {
        owner.clearTimeout(timer);
        remove();
        active.current.delete(seat);
      };
      const timer = owner.setTimeout(finish, delay + shuffleDuration + 48);
      active.current.set(seat, finish);
    }
  }, [motion, motionEnabled, sleeves]);

  return <div ref={layer} aria-hidden="true" className={styles.layer} />;
}
