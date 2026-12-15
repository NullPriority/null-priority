import type { CardPlacement, Rect } from "../scene/boardLayout.ts";
import { equipmentPath, reflowId, snapshot } from "./equipmentPath.ts";

export function reflowStarts(before: readonly CardPlacement[], after: readonly CardPlacement[],
  departed: ReadonlySet<unknown>, taps: ReadonlyMap<string, boolean>,
  active?: { starts: Map<string, Rect>; progress: number }) {
  const sources = new Map<string, CardPlacement>();
  const turning = new Set<string>();
  for (const row of before) {
    if (!row.card || row.zone || row.card.faceDown) continue;
    for (const member of row.stack ?? [row.card]) {
      if (taps.has(member.id)) turning.add(row.seat);
      if (!member.faceDown && !departed.has(member.id))
        sources.set(reflowId({ ...row, card: member }), row);
    }
  }
  const starts = new Map<string, Rect>();
  for (const row of after) {
    if (!row.card || row.zone || row.card.faceDown || turning.has(row.seat)) continue;
    const same = sources.get(reflowId(row));
    if (!same || row.seat !== same.seat) continue;
    // A second change can arrive halfway across the lane.
    const prior = active?.starts.get(same.key);
    const from = prior && active
      ? snapshot({ ...same, ...equipmentPath(prior, same, active.progress) })
      : snapshot(same);
    if (from.x !== row.x || from.y !== row.y || from.width !== row.width || from.height !== row.height)
      starts.set(row.key, from);
  }
  return starts;
}
