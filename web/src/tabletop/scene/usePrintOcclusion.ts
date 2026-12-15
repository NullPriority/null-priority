import { useFrame, useThree } from "@react-three/fiber";
import { useLayoutEffect, useMemo, type RefObject } from "react";
import { Vector3, type Group } from "three";

// Zone labels and counters live in the accessibility layer over the canvas.
// Clip only the portion behind the flying print. Keep the live hit area,
// the action dock and the rest of the table untouched.
export function usePrintOcclusion(group: RefObject<Group | null>, enabled: boolean) {
  const canvas = useThree((state) => state.gl.domElement);
  const camera = useThree((state) => state.camera);
  const state = useMemo(
    () => ({
      point: new Vector3(),
      top: 0,
      left: 0,
      width: 0,
      height: 0,
      items: [] as { node: HTMLElement; box: DOMRect; value: string; clipped: boolean }[],
    }),
    [],
  );
  useLayoutEffect(() => {
    const field = canvas.closest("[data-testid=meridian-field]");
    if (!enabled || !field) return;
    const rect = canvas.getBoundingClientRect();
    state.top = rect.top;
    state.left = rect.left;
    state.width = rect.width;
    state.height = rect.height;
    state.items = [
      ...field.querySelectorAll<HTMLElement>(
        "[data-zone-well] > span[data-short], [data-zone-well] > b, [data-testid^=battlefield-] header > span",
      ),
    ].map((node) => ({
      node,
      box: node.getBoundingClientRect(),
      value: node.style.clipPath,
      clipped: false,
    }));
    return () => {
      for (const row of state.items) if (row.clipped) row.node.style.clipPath = row.value;
      state.items = [];
    };
  }, [enabled, canvas, state]);
  useFrame(() => {
    if (!state.items.length) return;
    const card = group.current;
    const points: { x: number; y: number }[] = [];
    let left = Infinity,
      top = Infinity,
      right = -Infinity,
      bottom = -Infinity;
    if (card?.visible) {
      card.updateWorldMatrix(true, false);
      for (const [x, y] of [
        [-0.49, -0.49],
        [-0.49, 0.49],
        [0.49, 0.49],
        [0.49, -0.49],
      ]) {
        const v = state.point.set(x, y, 0).applyMatrix4(card.matrixWorld).project(camera);
        const px = state.left + ((v.x + 1) * state.width) / 2,
          py = state.top + ((1 - v.y) * state.height) / 2;
        left = Math.min(left, px);
        right = Math.max(right, px);
        top = Math.min(top, py);
        bottom = Math.max(bottom, py);
        points.push({ x: px, y: py });
      }
    }
    for (const item of state.items) {
      const r = item.box;
      if (r.left >= right || r.right <= left || r.bottom <= top || r.top >= bottom) {
        if (item.clipped) {
          item.node.style.clipPath = item.value;
          item.clipped = false;
        }
        continue;
      }
      const cut = points.map((p) => (p.x - r.x).toFixed(1) + "px " + (p.y - r.y).toFixed(1) + "px");
      item.node.style.clipPath =
        "polygon(evenodd,-6px -6px,calc(100% + 6px) -6px,calc(100% + 6px) calc(100% + 6px),-6px calc(100% + 6px),-6px -6px," +
        cut.join(",") +
        "," +
        cut[0] +
        ")";
      item.clipped = true;
    }
  });
}
