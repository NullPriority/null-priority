import { battlefieldFootprint } from "../battlefieldLayout.ts";
import type { SceneCard } from "./boardLayout.ts";
import type { ChoiceNavigation, upperKinds } from "./choiceNavigation.ts";

type Kind = typeof upperKinds[number];
type Lane = { kind: Kind; groups: SceneCard[][] };

export function groupIdenticalCards(cards: readonly SceneCard[]) {
  const groups: SceneCard[][] = [];
  const byKey = new Map<string, SceneCard[]>();
  for (const card of cards) {
    const existing = card.stackKey && byKey.get(card.stackKey);
    if (existing) existing.push(card);
    else {
      const group = [card];
      if (card.stackKey) byKey.set(card.stackKey, group);
      groups.push(group);
    }
  }
  return groups;
}

// Keep the regular lane proportions whenever possible. Borrow only the
// surplus above each neighbour's printed width and header clearance.
export function spreadTokenLanes(lanes: readonly Lane[], width: number, height: number, own: boolean,
  preferred: number, weights: Record<Kind, number>, choice?: ChoiceNavigation) {
  const canOpen = (group: SceneCard[]) => group.length > 1 && group.every(card =>
    card.token && !card.faceDown && !card.related?.length && !card.pendingAttack && !card.attackPreview &&
    !choice?.selected.has(card.id) && !choice?.eligible.has(card.id) && !choice?.focus?.has(card.id) && choice?.source !== card.id);
  if (!lanes.some(lane => lane.groups.some(canOpen))) return;
  const gap = own ? 6 : 4, inset = own ? 10 : 6;
  const ceiling = Math.floor(Math.min(preferred, height - (own ? 24 : 28)));
  if (ceiling < 40) return;
  // Short desktop windows already constrain the card height. Splitting
  // across idle horizontal space need not shrink those cards any further.
  const minimum = Math.min(ceiling, own ? 76 : 55);
  // A large batch can never fit horizontally. Avoid expanding thousands
  // of identical entries just to try the ordinary paged layout again.
  const capacity = Math.floor(width / Math.floor(minimum * .715));
  if (lanes.some(lane => lane.groups.some(group => group.length > capacity && canOpen(group)))) return;
  const expanded = lanes.map(({kind, groups}) => ({ kind,
    groups: groups.flatMap(group => canOpen(group) ? group.map(card => [card]) : [group]) }));
  const total = expanded.reduce((sum, lane) => sum + weights[lane.kind], 0);
  const ideal = expanded.map(lane => width * weights[lane.kind] / total);
  const required = (size: number) => expanded.map(({groups}) => Math.max(96,
    inset + (groups.length - 1) * gap + groups.reduce((sum, [card]) =>
      sum + battlefieldFootprint(card, size, width).width, 0)));
  const fits = (size: number) => required(size).reduce((sum, w) => sum + w, 0) <= width;
  if (!fits(minimum)) return;
  let low = minimum, high = ceiling;
  while (low < high) {
    const mid = Math.ceil((low + high) / 2);
    if (fits(mid)) low = mid;
    else high = mid - 1;
  }
  const reserved = required(low);
  const extra = reserved.map((w, i) => Math.max(0, ideal[i] - w));
  const available = width - reserved.reduce((sum, w) => sum + w, 0);
  const surplus = extra.reduce((sum, w) => sum + w, 0);
  return expanded.map((lane, i) => ({ ...lane, width: reserved[i] + (surplus ? available * extra[i] / surplus : 0) }));
}
