import { battlefieldLandGroupKey, type BattlefieldLaneKind } from "./battlefieldLayout.ts";
import type { CardPlacement, SceneCard, SceneSeat } from "./scene/boardLayout.ts";

export type BattlefieldGroupSelection = Readonly<{
  seat: string;
  lane: BattlefieldLaneKind;
  key: string;
  memberRefs: ReadonlySet<string>;
}>;

function groupKey(lane: BattlefieldLaneKind, item: SceneCard) {
  return lane === "lands" ? battlefieldLandGroupKey(item) : item.stackKey;
}

export function selectBattlefieldGroup(row: CardPlacement): BattlefieldGroupSelection | undefined {
  if (!row.lane || row.zone || row.relation || !row.card || !row.stack || row.stack.length < 2) return;
  const key = groupKey(row.lane, row.card);
  if (key === undefined) return;
  return { seat: row.seat, lane: row.lane, key, memberRefs: new Set(row.stack.map(card => card.id)) };
}

export function liveBattlefieldGroup(seats: readonly SceneSeat[], selection: BattlefieldGroupSelection): readonly SceneCard[] {
  const lane = seats.find(seat => seat.id === selection.seat)?.lanes[selection.lane] ?? [];
  const originalMembers = lane.filter(card => !card.faceDown && selection.memberRefs.has(card.id));
  if (!originalMembers.length) return [];

  // Keep the unchanged group when it splits. Follow a changed group only when
  // every surviving copy still has the same current presentation.
  const survivorKeys = originalMembers.map(card => groupKey(selection.lane, card));
  const currentKey = survivorKeys.includes(selection.key) ? selection.key : survivorKeys[0];
  if (currentKey === undefined) return originalMembers.length === 1 ? originalMembers : [];
  if (currentKey !== selection.key && !survivorKeys.every(key => key === currentKey)) return [];
  return lane.filter(card => !card.faceDown && groupKey(selection.lane, card) === currentKey);
}
