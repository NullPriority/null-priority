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
  // A group of distinct returned creatures needs the same empty space as
  // a token batch. Keep the stack compact on narrow and crowded boards.
  const canBorrow = own && lanes.length > 1 && lanes.some(lane =>
    lane.kind === "creatures" && lane.groups.length >= 4 && lane.groups.length <= 10 &&
    !lane.groups.some(group => group.some(card => card.pendingAttack || card.attackPreview || card.related?.length)));
  if (!canBorrow && !lanes.some(lane => lane.groups.some(canOpen))) return;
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


// A large return should not leave half the station unused beside one
// support card. Try a row at the available height, then shorter rows,
// before falling back to the usual pager. Measure the rotated footprint
// of tapped creatures as well as the header of each neighbouring lane.
export function fitCreatureLanes(lanes: readonly Lane[], width: number, height: number, preferred: number) {
  const creatures = lanes.find(lane => lane.kind === "creatures");
  if (!creatures || creatures.groups.length < 4 || creatures.groups.length > 10 ||
    lanes.some(lane => lane !== creatures && lane.groups.length !== 1) ||
    lanes.some(lane => lane.groups.some(([card]) => card.related?.length || card.pendingAttack || card.attackPreview))) return;
  const neighbors = lanes.filter(lane => lane !== creatures);
  const reserve = neighbors.map(lane => lane.kind === "support" ? 54 : 68);
  const room = width - reserve.reduce((sum, w) => sum + w, 0);
  if (room < 80) return;
  const cards = creatures.groups.map(group => group[0]);
  const footprint = (size: number) => {
    let rows = 1, line = 0, widest = 0;
    for (const card of cards) {
      const w = battlefieldFootprint(card, size, width).width;
      if (line && line + 6 + w > room - 10) { rows++; line = 0; }
      line += (line ? 6 : 0) + w;
      widest = Math.max(line, widest);
    }
    return { rows, width: widest + 10 };
  };
  let size = Math.floor(Math.min(height, preferred));
  for (; size >= 36; size--) {
    const fit = footprint(size);
    if (fit.rows > 2 || fit.rows * (size + 6) - 6 > height || fit.width > room) continue;
    // Distribute spare space up to a full-size support print. Leave the
    // rest with the creatures so subsequent turns do not force a page.
    const spare = (room - fit.width) / Math.max(1, neighbors.length);
    const widths = neighbors.map(({ groups }, i) => Math.min(reserve[i]+spare,
      Math.max(reserve[i], battlefieldFootprint(groups[0][0], size, width).width + 12)));
    const creatureWidth = width - widths.reduce((sum, w) => sum + w, 0);
    return { size, widths: lanes.map(lane => lane === creatures ? creatureWidth : widths[neighbors.indexOf(lane)]) };
  }
}


export function compactCreatureLine(groups: SceneCard[][], width: number, height: number) {
  if (height < 40 || height >= 2 * 42 + 6 ||
    groups.some(([card]) => card.tapped || card.landscape || card.related?.length || card.pendingAttack || card.attackPreview)) return;
  const columns = Math.floor((width + 6) / 36);
  if (columns < 2 || columns >= groups.length) return;
  const size = Math.floor(Math.min(height, ((width + 6) / columns - 6) / .715));
  // The last page may be short. Keep every original group reachable.
  const order: SceneCard[][] = [];
  for (let end = groups.length; end > 0; end -= columns) {
    order.push(...groups.slice(Math.max(0, end - columns), end));
  }
  return { groups: order, size };
}
