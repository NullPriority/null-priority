import type { SceneCard, SceneSeat } from "./boardLayout.ts";
import { laneLabels } from "../battlefieldLayout.ts";

export const upperKinds = ["creatures", "support", "planeswalkers"] as const;

export type LaneBrowse = Readonly<Record<string, number>>;

export type ChoiceNavigation = Readonly<{
  eligible: ReadonlySet<string>;
  selected: ReadonlySet<string>;
  pages?: LaneBrowse;
  payment: boolean;
  source?: string;
  combat?: "attack" | "block";
  focus?: ReadonlySet<string>;
}>;

// Exile relationships and attached cards travel with their host. Only the
// viewer's already-projected references participate in locating a choice.
function contains(card: SceneCard, refs: ReadonlySet<string>) {
  return refs.has(card.id) || card.related?.some(({card}) => refs.has(card.id));
}

export function seatHasChoice(seat: SceneSeat, refs: ReadonlySet<string>) {
  return !seat.retiring && (refs.has(seat.id) ||
    Object.values(seat.lanes).some(items => items.some(card => contains(card, refs))));
}

// Prefer the player already in view. When a target is followed by a cost
// on our battlefield, keep the chosen opponent visible through the review.
export function choiceOpponent(opponents: readonly SceneSeat[], preferred: SceneSeat | undefined,
  navigation?: ChoiceNavigation, manual?: string) {
  if (!navigation) return preferred;
  const pinned = manual && opponents.find(seat => seat.id === manual);
  if (pinned) return pinned;
  for (const refs of [navigation.focus, navigation.eligible, navigation.selected]) {
    if (!refs?.size) continue;
    if (preferred && seatHasChoice(preferred, refs)) return preferred;
    const seat = opponents.find(candidate => seatHasChoice(candidate, refs));
    if (seat) return seat;
  }
  return preferred;
}

// Work on the actual packed slots, after land splitting and attachment
// sizing. A page number cannot be inferred from the card's raw array index.
export function choicePage(
  key: string, current: number, pages: readonly (readonly { index: number }[])[],
  groups: readonly (readonly SceneCard[])[], choice?: ChoiceNavigation,
) {
  if (!choice || pages.length < 2) return { current };
  const manual = choice.pages?.[key];
  const focused = new Set<number>();
  const counts = pages.map((page, i) => {
    let eligible = 0, selected = 0;
    const count = (ref: string) => {
      if (choice.eligible.has(ref)) eligible++;
      if (choice.selected.has(ref)) selected++;
      if (choice.focus?.has(ref)) focused.add(i);
    };
    for (const {index} of page) for (const card of groups[index]) {
      count(card.id);
      card.related?.forEach(entry => count(entry.card.id));
    }
    return { eligible, selected };
  });
  let next = current;
  if (manual !== undefined && pages[manual]) next = manual;
  else if (focused.size) next = focused.has(current) ? current : Math.min(...focused);
  else for (const kind of ["eligible","selected"] as const) {
    if (counts[current][kind]) break;
    const index = counts.findIndex(count => count[kind] > 0);
    if (index >= 0) { next = index; break; }
  }
  return { current: next, choices: counts };
}

// When space cannot fit a legible column per type, keep the lands visible
// and offer a direct picker for the nonland lanes with legal choices marked.
export function chooseLane(seat: SceneSeat, pages: LaneBrowse, choice?: ChoiceNavigation) {
  const key = seat.id + ":types";
  const options = upperKinds.flatMap((kind, index) => {
    const cards = seat.lanes[kind];
    if (!cards.length) return [];
    return [{
      kind, index, count: cards.length, label: laneLabels[kind],
      eligible: choice && cards.some(c => contains(c, choice.eligible)),
      selected: choice && cards.some(c => contains(c, choice.selected)),
      focused: choice?.focus && cards.some(c => contains(c, choice.focus!)),
      source: choice?.source && cards.some(c => c.id === choice.source),
    }];
  });
  const preferred = options.find(o => o.index === pages[key]) ?? options[0];
  const current = options.find(o => o.index === choice?.pages?.[key])
    ?? (preferred?.focused ? preferred : options.find(o => o.focused))
    ?? (preferred?.eligible ? preferred : options.find(o => o.eligible))
    ?? options.find(o => o.selected) ?? options.find(o => o.source) ?? preferred;
  return { key, options, current };
}
