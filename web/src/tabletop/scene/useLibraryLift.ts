import { useLayoutEffect, useRef } from "react";
import { useFrame, useThree } from "@react-three/fiber";
import type { Group } from "three";
import { reducedMotionQuery } from "../../reducedMotion";

type Lift = { seat: string; duration: number; sign: number };
type Active = Lift & { start: number; node: Group };

function lower({ node }: Active) {
  node.position.y = 0;
  node.rotation.z = 0;
}

// The DOM flight slides out from beneath the deck. Raise only the physical
// library and its hit plane, leaving the contact shadow on the table.
export function useLibraryLift(scope?: string) {
  const canvas = useThree(state => state.gl.domElement);
  const invalidate = useThree(state => state.invalidate);
  const decks = useRef(new Map<string, Group>());
  const lifts = useRef(new Map<string, Active>());
  useLayoutEffect(() => {
    const field = canvas.closest("[data-testid=meridian-field]");
    const doc = canvas.ownerDocument;
    const owner = doc.defaultView;
    if (!field || !owner || scope === undefined) return;
    const media = reducedMotionQuery(owner);
    const clear = () => {
      if (!lifts.current.size) return;
      lifts.current.forEach(lower);
      lifts.current.clear();
      invalidate();
    };
    const handle = (event: Event) => {
      const detail = (event as CustomEvent<Lift>).detail;
      if (!detail) return;
      const { seat, duration, sign } = detail;
      const previous = lifts.current.get(seat);
      if (previous) {
        lower(previous);
        lifts.current.delete(seat);
        invalidate();
      }
      const node = decks.current.get(seat);
      if (!node || doc.hidden || media.matches || !(duration > 0 && duration <= 2000) || Math.abs(sign) !== 1) return;
      lifts.current.set(seat, { seat, duration, sign, node, start: owner.performance.now() });
      invalidate();
    };
    field.addEventListener("np-library-lift", handle);
    doc.addEventListener("visibilitychange", clear);
    media.addEventListener("change", clear);
    return () => {
      field.removeEventListener("np-library-lift", handle);
      doc.removeEventListener("visibilitychange", clear);
      media.removeEventListener("change", clear);
      clear();
    };
  }, [canvas, invalidate, scope]);

  useFrame(() => {
    for (const [seat, lift] of lifts.current) {
      const t = (performance.now() - lift.start) / lift.duration;
      if (t >= 1 || decks.current.get(seat) !== lift.node) {
        lower(lift);
        lifts.current.delete(seat);
        continue;
      }
      const f = Math.min(1, t / .25, (1 - t) / .30);
      const amount = f * f * (3 - 2 * f);
      lift.node.position.y = 12 * amount;
      lift.node.rotation.z = lift.sign * amount * 7 * Math.PI / 180;
    }
    if (lifts.current.size) invalidate();
  });
  return decks.current;
}
