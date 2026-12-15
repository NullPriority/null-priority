import { Vector3, type Camera, type Group } from "three";

// The canvas sits below the HTML controls. Cut only the part of each
// caption covered by an airborne face, leaving scenery behind the text
// and leaving the actual buttons, focus rings and hit areas alone.
const active = new WeakMap<HTMLElement, Map<object, string>>();
const selector = "[data-lane-caption], [data-seat-target] > :is(strong,small,span:not([data-meridian-avatar]))";

export function captionMask(canvas: HTMLCanvasElement) {
  const field = canvas.closest("#meridian-battlefield");
  const labels = Array.from(field?.querySelectorAll<HTMLElement>(selector) ?? [], element => ({
    element, rect: element.getBoundingClientRect(), covered: false,
  })).filter(({rect}) => rect.width && rect.height);
  const points = [new Vector3(), new Vector3(), new Vector3(), new Vector3()];
  const key = {};
  function update(label: typeof labels[number], hole?: string) {
    if (!hole && !label.covered) return;
    const { element } = label;
    const masks = active.get(element) ?? new Map<object, string>();
    if (hole) masks.set(key, hole);
    else masks.delete(key);
    label.covered = Boolean(hole);
    if (masks.size) {
      active.set(element, masks);
      // Repeated vertices join the outer rectangle to the projected holes.
      element.style.clipPath = "polygon(evenodd, -6px -6px, calc(100% + 6px) -6px, calc(100% + 6px) calc(100% + 6px), -6px calc(100% + 6px), -6px -6px, "
        + Array.from(masks.values()).join(", ") + ")";
    } else {
      element.style.removeProperty("clip-path");
      active.delete(element);
    }
  }
  return {
    project(node: Group, camera: Camera, box: DOMRect, w: number, depth: number, height: number) {
      node.updateWorldMatrix(true, false);
      let left = Infinity, top = Infinity, right = -Infinity, bottom = -Infinity;
      for (let i = 0; i < 4; i++) {
        const p = points[i].set(i===0 || i===3 ? -w/2 : w/2, height, i<2 ? -depth/2 : depth/2)
          .applyMatrix4(node.matrixWorld).project(camera);
        p.x = box.left + (p.x+1)*box.width/2;
        p.y = box.top + (1-p.y)*box.height/2;
        left = Math.min(left,p.x); top = Math.min(top,p.y);
        right = Math.max(right,p.x); bottom = Math.max(bottom,p.y);
      }
      for (const label of labels) {
        const r = label.rect;
        if (r.right+4 < left || r.left-4 > right || r.bottom+4 < top || r.top-4 > bottom) {
          update(label);
          continue;
        }
        const corners = points.map(p => (p.x-r.left).toFixed(1)+"px "+(p.y-r.top).toFixed(1)+"px");
        update(label, corners.join(", ")+", "+corners[0]+", -6px -6px");
      }
    },
    clear() { for (const label of labels) update(label); },
  };
}
