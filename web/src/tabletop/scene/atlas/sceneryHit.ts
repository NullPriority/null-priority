// Use the same footprints for the board's pointer miss and the gesture
// cancellation filter. No extra hit targets or separate scene raycasts.
export function sceneryAt(canvas: HTMLCanvasElement, x: number, y: number) {
  const { residentBox, stagBox, relicBox } = canvas.dataset;
  function contains(value?: string) {
    if (!value) return false;
    const [cx, cy, radius] = JSON.parse(value) as number[];
    return Math.hypot(x - cx, y - cy) < radius;
  }
  if (contains(residentBox)) return "resident";
  if (contains(stagBox)) return "stag";
  if (contains(relicBox)) return "relic";
  for(const bank of [canvas.dataset.livingBox,canvas.dataset.westBank]) {
    if(!bank)continue;
    const [cx,cy,r,extent] = JSON.parse(bank) as number[];
    if (Math.abs(x-cx)<r && Math.abs(y-cy)<extent) return "relic";
  }
}

export function sceneryGesture(event: Event) {
  const target = event.target;
  if (!(target instanceof Element)) return false;
  if (event instanceof KeyboardEvent && (event.key === "Enter" || event.key === " ")) {
    return target.hasAttribute("data-explore-scenery");
  }
  if (!(event instanceof PointerEvent) || event.button !== 0 || !(target instanceof HTMLCanvasElement)) return false;
  const box = target.getBoundingClientRect();
  return Boolean(sceneryAt(target, event.clientX - box.left, event.clientY - box.top));
}
