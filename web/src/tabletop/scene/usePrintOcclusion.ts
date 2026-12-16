import { useFrame, useThree } from "@react-three/fiber";
import { useLayoutEffect, useRef, type RefObject } from "react";
import { Vector3, type Group } from "three";

const ns = "http://www.w3.org/2000/svg";
let nextId = 0;
type Overlay = HTMLElement | SVGSVGElement;
const masks = new WeakMap<Overlay, { svg: SVGSVGElement; mask: SVGMaskElement; original: string }>();

// Each suspended card punches its own hole. Sharing one luminance mask per
// overlay keeps overlapping cards opaque and lets either finish first.
function attach(node: Overlay) {
  const doc = node.ownerDocument;
  let layer = masks.get(node);
  if (!layer) {
    const svg = doc.createElementNS(ns, "svg");
    svg.style.cssText = "position:absolute;width:0;height:0;pointer-events:none";
    svg.setAttribute("aria-hidden", "true");
    const mask = doc.createElementNS(ns, "mask");
    mask.id = "np-print-mask-" + ++nextId;
    mask.setAttribute("maskUnits", "userSpaceOnUse");
    const white = doc.createElementNS(ns, "rect");
    white.setAttribute("fill", "white");
    for (const shape of [mask, white]) {
      shape.setAttribute("x", "-128");
      shape.setAttribute("y", "-128");
      shape.setAttribute("width", String(node.getBoundingClientRect().width + 256));
      shape.setAttribute("height", String(node.getBoundingClientRect().height + 256));
    }
    mask.append(white);
    svg.append(mask);
    doc.body.append(svg);
    layer = { svg, mask, original: node.style.maskImage };
    masks.set(node, layer);
    node.style.maskImage = "url(#" + mask.id + ")";
  }
  const cut = doc.createElementNS(ns, "polygon");
  cut.setAttribute("fill", "black");
  layer.mask.append(cut);
  return { cut, release() {
    cut.remove();
    if (layer.mask.childElementCount === 1) {
      node.style.maskImage = layer.original;
      layer.svg.remove();
      masks.delete(node);
    }
  }};
}

const overlays = "section[data-seat], [data-zone-glass], [data-zone-motion], [data-battlefield-lanes]";
export function usePrintOcclusion(group: RefObject<Group | null>, enabled: boolean) {
  const canvas = useThree(state => state.gl.domElement);
  const camera = useThree(state => state.camera);
  const draw = useRef<(() => void) | null>(null);
  useLayoutEffect(() => {
    const field = canvas.closest("[data-testid=meridian-field]");
    if (!enabled || !field) return;
    const scope = field.closest("[data-meridian-frame]") ?? field;
    const point = new Vector3();
    const rows = new Map<Overlay, ReturnType<typeof attach>>();
    draw.current = () => {
      const card = group.current;
      if (!card?.visible) {
        for (const row of rows.values()) row.cut.removeAttribute("points");
        return;
      }
      const rect = canvas.getBoundingClientRect();
      card.updateWorldMatrix(true, false);
      const corners = [[-.49,-.49],[-.49,.49],[.49,.49],[.49,-.49]].map(([x,y]) => {
        const v = point.set(x,y,0).applyMatrix4(card.matrixWorld).project(camera);
        return [rect.left + (v.x + 1) * rect.width / 2, rect.top + (1 - v.y) * rect.height / 2];
      });
      // Target arrows may portal to the document body instead of the field.
      const nodes = [...scope.querySelectorAll<Overlay>(overlays),
        ...canvas.ownerDocument.querySelectorAll<HTMLCanvasElement>("[data-testid=target-arrow-layer]")];
      const boxes = nodes.map(node => ({ node, box: node.getBoundingClientRect() }));
      for (const {node, box} of boxes) {
        if (!box.width || !box.height) continue;
        if (corners.every(([x]) => x < box.left) || corners.every(([x]) => x > box.right)
            || corners.every(([,y]) => y < box.top) || corners.every(([,y]) => y > box.bottom)) {
          rows.get(node)?.cut.removeAttribute("points");
          continue;
        }
        const row = rows.get(node) ?? attach(node);
        rows.set(node, row);
        row.cut.setAttribute("points", corners.map(([x,y]) =>
          (x - box.left).toFixed(1) + "," + (y - box.top).toFixed(1)).join(" "));
      }
    };
    return () => {
      draw.current = null;
      for (const row of rows.values()) row.release();
    };
  }, [enabled, canvas, camera, group]);
  useFrame(() => draw.current?.());
}
