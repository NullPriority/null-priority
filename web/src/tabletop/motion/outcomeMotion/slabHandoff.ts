// The DOM and the scene commit independently. Release the scene mask
// before waiting, but retain the final DOM pose through the actual draw.
type Receipt = { name: string; finish: (painted: boolean) => void };
const waiting = new WeakMap<HTMLCanvasElement, Map<string, Receipt>>();

export function awaitSlab(canvas: HTMLCanvasElement, ref: string, name: string, finish: Receipt["finish"]) {
  const owner = canvas.ownerDocument.defaultView!;
  const pending = waiting.get(canvas) ?? new Map<string, Receipt>();
  waiting.set(canvas, pending);
  const cancel = () => {
    owner.clearTimeout(timeout);
    if (pending.get(ref) === receipt) pending.delete(ref);
    if (!pending.size && waiting.get(canvas) === pending) waiting.delete(canvas);
  };
  const receipt: Receipt = { name, finish(painted) {
    if (pending.get(ref) !== receipt) return;
    cancel();
    finish(painted);
  } };
  pending.set(ref, receipt);
  // Missing artwork or a lost graphics context must not strand an overlay
  // or announce an impact that was never drawn.
  const timeout = owner.setTimeout(() => receipt.finish(false), 1600);
  return cancel;
}

export function slabPainted(canvas: HTMLCanvasElement, ref: string, name: string) {
  const receipt = waiting.get(canvas)?.get(ref);
  if (receipt && receipt.name === name) receipt.finish(true);
}
