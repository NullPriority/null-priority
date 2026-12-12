type Bounds = { min: number; max?: number; step: number };
type Direction = 1 | -1;

export function quantityValue(raw: string): number | undefined {
  if (!/^-?\d+$/.test(raw)) return undefined;
  const value = Number(raw);
  return Number.isSafeInteger(value) ? value : undefined;
}

export function steppedQuantity(raw: string, { min, max = Number.MAX_SAFE_INTEGER, step }: Bounds, direction: Direction) {
  if (!Number.isSafeInteger(min) || !Number.isSafeInteger(max) || !Number.isSafeInteger(step) || step < 1) return undefined;
  const upper = min + Math.floor((max - min) / step) * step;
  if (upper < min) return undefined;
  const value = quantityValue(raw);
  if (value === undefined) return direction === 1 ? min : undefined;
  if (direction === 1 ? value >= upper : value <= min) return undefined;
  const position = (value - min) / step;
  const index = direction === 1 ? Math.floor(position) + 1 : Math.ceil(position) - 1;
  return Math.min(upper, Math.max(min, min + index * step));
}

type WheelProgress = { direction: Direction; amount: number; at: number };
type WheelDelta = Readonly<{ deltaX: number; deltaY: number; deltaMode: number; timeStamp: number }>;
const detentPixels = 100;
const idleMs = 200;

export function quantityWheel(previous: WheelProgress | undefined, event: WheelDelta) {
  if (!Number.isFinite(event.deltaY) || !event.deltaY || Math.abs(event.deltaX) > Math.abs(event.deltaY)) return undefined;
  const direction: Direction = event.deltaY < 0 ? 1 : -1;
  const pixels = Math.abs(event.deltaY) * (event.deltaMode === 1 ? detentPixels / 3 : event.deltaMode === 2 ? detentPixels : 1);
  const carried = previous?.direction === direction && event.timeStamp - previous.at < idleMs ? previous.amount : 0;
  // A full wheel event is one step. Smaller trackpad events share a single detent.
  const amount = pixels >= detentPixels ? detentPixels : carried + pixels;
  const complete = amount >= detentPixels;
  return { direction, complete, progress: { direction, amount: amount % detentPixels, at: event.timeStamp } };
}
