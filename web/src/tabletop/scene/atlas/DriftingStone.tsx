import { useLayoutEffect, useMemo, useRef } from "react";
import { useFrame, useThree } from "@react-three/fiber";
import type { World } from "../worlds";
import type { BoardLayout, Rect, Size } from "../boardLayout";
import { useReducedMotionQuery } from "../../../reducedMotion";
import { clamp, ease as smooth } from "./motionMath";
import { bankSpace, carveMoonBank, settleBank } from "./driftingStone/moonBank.ts";

export { bankSpace, carveMoonBank, settleBank };

type Props = { world: World; size: Size; layout: BoardLayout; perspective: boolean; enabled: boolean; reserved: readonly Rect[] };
type Advance = { start: number; next: number; duration: number; distance: number };

function Shelves({ size, layout, perspective, enabled, reserved }: Props) {
  const bank = useMemo(carveMoonBank, []);
  const space = useMemo(() => bankSpace(size, layout, perspective, reserved), [size, layout, perspective, reserved]);
  const gl = useThree((state) => state.gl);
  const invalidate = useThree((state) => state.invalidate);
  const time = useRef(0),
    advance = useRef<Advance | null>(null);
  const canvas = gl.domElement,
    owner = canvas.ownerDocument.defaultView!;
  const reduced = useReducedMotionQuery(owner);

  useLayoutEffect(() => () => bank.dispose(), [bank]);
  useLayoutEffect(() => {
    settleBank(bank, space, time.current);
    invalidate();
  }, [bank, space, invalidate]);

  useLayoutEffect(() => {
    if (!enabled) return;
    const field = canvas.closest("#meridian-battlefield");
    let lastVisit = -Infinity;
    const pause = () => {
      advance.current = null;
      delete canvas.dataset.stoneDrift;
    };
    // The same public actions and exploration pulses that stir the water
    // move the bank. No permanent timer, no shader clock and no idle RAF.
    const roll = (pass: boolean) => {
      if (owner.document.hidden || reduced.matches) return;
      const now = owner.performance.now();
      const old = advance.current;
      if (old && now - old.start < old.duration * 0.84) return;
      if (pass && now - lastVisit < 7200) return;
      lastVisit = now;
      const duration = pass ? 2730 : 4470;
      advance.current = { start: now, next: time.current, duration, distance: duration / 1000 };
      canvas.dataset.stoneDrift = pass ? "wake" : "current";
      invalidate();
    };
    const current = () => roll(false);
    const passing = (event: PointerEvent) => {
      if (event.target !== canvas || event.buttons || advance.current) return;
      if (event.offsetX > canvas.clientWidth * 0.887 || event.offsetX < canvas.clientWidth * 0.102) roll(true);
    };
    field?.addEventListener("meridian-rim", current);
    canvas.addEventListener("pointermove", passing, { passive: true });
    owner.document.addEventListener("visibilitychange", pause);
    reduced.addEventListener("change", pause);
    return () => {
      pause();
      field?.removeEventListener("meridian-rim", current);
      canvas.removeEventListener("pointermove", passing);
      owner.document.removeEventListener("visibilitychange", pause);
      reduced.removeEventListener("change", pause);
    };
  }, [enabled, canvas, owner, reduced, invalidate]);
  useFrame(() => {
    const cue = advance.current;
    if (!cue || !enabled || reduced.matches || owner.document.hidden) return;
    const u = clamp((owner.performance.now() - cue.start) / cue.duration);
    time.current = cue.next + cue.distance * smooth(u);
    settleBank(bank, space, time.current);
    if (u < 1) invalidate();
    else {
      advance.current = null;
      delete canvas.dataset.stoneDrift;
    }
  });
  return <primitive object={bank.root} />;
}

export function DriftingStone(props: Props) {
  if (props.world !== "tide" || props.size.width < 680 || props.size.height < 430) return null;
  return <Shelves {...props} />;
}
