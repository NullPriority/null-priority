import type { CardPlacement, Rect } from "../scene/boardLayout";

// Relation keys encode the host for picking. Track a moving permanent across
// those key changes without confusing it with a zone preview or tucked card.
export function reflowId(row: CardPlacement): string {
  return row.card && !row.zone && row.relation?.placement !== "under"
    ? "permanent:" + row.card.id
    : "slot:" + row.key;
}

export type Origin = Rect & { sideHost?: string };

function sideHost(row: CardPlacement) {
  return row.relation?.placement === "side" ? row.relation.host : undefined;
}

export function snapshot(row: CardPlacement): Origin {
  const { x, y, width, height } = row;
  return { x, y, width, height, sideHost: sideHost(row) };
}

// The caller supplies eased progress. Lift the center slightly on transfers,
// including detachment, while ordinary lane reflow stays on a straight line.
export function equipmentPath(from: Origin, to: CardPlacement, t: number): Rect {
  if (t <= 0 || t >= 1) {
    const { x, y, width, height } = t <= 0 ? from : to;
    return { x, y, width, height };
  }
  const mix = (a: number, b: number) => a + (b - a) * t;
  const width = mix(from.width, to.width);
  const height = mix(from.height, to.height);
  const x = mix(from.x, to.x);
  const y = mix(from.y, to.y);
  if (from.sideHost === sideHost(to)) return { x, y, width, height };
  const distance = Math.hypot(to.x - from.x + (to.width - from.width) / 2,
    to.y - from.y + (to.height - from.height) / 2);
  const arc = Math.min(32, Math.min(from.height, to.height) * .32, distance * .16);
  return { x, y: y - arc * 4 * t * (1 - t), width, height };
}

function ramp(t: number, start: number, end: number) {
  const v = Math.min(1, Math.max(0, (t - start) / (end - start)));
  return v * v * (3 - 2 * v);
}

// Clear neighbouring slabs before travelling. The receiving card lifts
// higher than the equipment before their edges meet and settles last.
export function attachmentLifts(rows: readonly CardPlacement[], starts: ReadonlyMap<string, Origin>, t: number) {
  const heights = new Map<string, number>();
  function lift(id: string, amount: number) {
    heights.set(id, Math.max(heights.get(id) ?? 0, amount));
  }
  for (const row of rows) {
    const origin = starts.get(row.key);
    const host = sideHost(row);
    if (!origin || !row.card || origin.sideHost === host) continue;
    const height = Math.max(26, Math.min(62, Math.max(origin.width, row.width) * .44));
    const takeoff = ramp(t, 0, .085);
    const landing = ramp(t, .84, .978);
    lift(row.card.id, height * takeoff * (1 - landing));
    if (origin.sideHost) lift(origin.sideHost, height * 1.48 * ramp(t, 0, .04) * (1 - ramp(t, .16, .42)));
    if (host) lift(host, height * 1.48 * ramp(t, .42, .74) * (1 - ramp(t, .9, 1)));
  }
  return heights;
}
