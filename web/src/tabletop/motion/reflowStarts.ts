import type { CardPlacement, Rect } from "../scene/boardLayout.ts";
import { equipmentPath, reflowId, snapshot } from "./equipmentPath.ts";
import { tokenContact } from "./planPermanentArrivals.ts";

export const spaceDuration = 335;
export const entryStagger = (index: number) => Math.min(index, 7) * 51;
export const entryDuration = (index: number) => tokenContact + entryStagger(index) + 155;

// Grow within the cleared footprint. Never expand through adjacent cards
// while a crowded row is compressing, and keep the base centre stationary.
export function entryPose(row: Rect, elapsed: number, index: number) {
  const time = elapsed - entryStagger(index);
  const t = Math.min(1, Math.max(0, (time - spaceDuration) / (tokenContact - spaceDuration)));
  const rebound = Math.min(1, Math.max(0, (time - tokenContact) / 155));
  const scale = 1 - (1 - t) ** 3 - Math.sin(Math.PI * rebound) * .045;
  const width = row.width * scale, height = row.height * scale;
  return { scale, landed: time >= tokenContact, rect: { x: row.x + (row.width - width) / 2, y: row.y + (row.height - height) / 2,
    width, height }, lift: row.height * .115 * Math.sin(t * Math.PI) };
}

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
    const same = sources.get(reflowId(row)) ?? row.stack?.map(card => sources.get(reflowId({ ...row, card }))).find(Boolean);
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
