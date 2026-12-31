import type { Rect, Size } from "./boardLayout";

// Prefer one row to the right. Two balanced rows preserve the art and
// type size on a laptop. Use the left edge or the space above a close
// lane when a spread would run into the rail.
export function attachmentFan(size: Size, host: Rect, pile: Rect, count: number) {
  const edge = 9;
  const start = Math.max(pile.x + pile.width, host.x + host.width) + edge;
  const end = Math.min(host.x, pile.x) - edge;
  const right = size.width - start - edge;
  const left = end - edge;
  const minimum = Math.min(count, Math.ceil(count / 2), 5) * 88 + 18;
  const beside = Math.max(right, left) >= minimum;
  const toRight = right >= minimum || right >= left;
  const available = beside ? (toRight ? right : left) : size.width - 2 * edge;
  const desired = Math.max(102, Math.min(148, size.width * .096));
  const perRow = Math.max(1, Math.floor((available - 18) / 88));
  const columns = Math.min(perRow, count <= 5 || count * desired <= available - 18
    ? count : Math.min(5, Math.ceil(count / 2)));
  const step = Math.min(desired, Math.floor((available - 18) / columns));
  const width = step * columns + 18;
  const h = Math.ceil(count / columns) * (step * 1.4 + 40) + 55;
  const x = beside ? (toRight ? start : end - width) : pile.x + pile.width / 2 - width / 2;
  const above = Math.min(host.y, pile.y) - 2 * edge;
  const below = size.height - Math.max(host.y + host.height, pile.y + pile.height) - 2 * edge;
  const height = Math.min(h, beside ? size.height - 2 * edge : Math.max(above, below));
  const y = beside ? pile.y + (pile.height - height) / 2
    : above >= below ? above - height + edge : size.height - below - edge;
  return { columns, width, maxHeight: Math.max(0, height), fromRight: beside && !toRight,
    left: Math.max(edge, Math.min(size.width - width - edge, x)),
    top: Math.max(edge, Math.min(size.height - height - edge, y)) };
}
