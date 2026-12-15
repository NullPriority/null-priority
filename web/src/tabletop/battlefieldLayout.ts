export type BattlefieldLaneKind = "creatures" | "support" | "planeswalkers" | "lands";

export const laneLabels: Record<BattlefieldLaneKind, string> = {
  creatures: "Creatures",
  support: "Other permanents",
  planeswalkers: "Planeswalkers",
  lands: "Lands",
};

export type RelatedPosition = "side" | "under";

export type BattlefieldItem = Readonly<{
  id: string;
  tapped?: boolean;
  landscape?: boolean;
  related?: readonly Readonly<{ placement: RelatedPosition }>[];
  landProfile?: Readonly<{ mana: readonly string[]; equivalence: string }>;
}>;

export function battlefieldLandGroupKey(item: BattlefieldItem): string | undefined {
  const profile = item.landProfile;
  return profile?.equivalence && profile.mana.length
    ? JSON.stringify([[...new Set(profile.mana)].sort(), profile.equivalence, Boolean(item.tapped)])
    : undefined;
}

export function groupBattlefieldLands<Entry extends BattlefieldItem>(items: readonly Entry[], availableWidth?: number): Entry[][] {
  // Preserve the identity of every visible copy across taps. Count room
  // using the same budget whether a copy is tapped or untapped, so tapping
  // one does not turn the rest of the row into a pile mid-animation.
  if (availableWidth !== undefined && items.length <= Math.max(2, Math.floor(availableWidth / 52))) {
    return items.map(card => [card]);
  }
  const groups: Entry[][] = [];
  const byProfile = new Map<string, Entry[]>();
  for (const item of items) {
    const key = battlefieldLandGroupKey(item);
    const group = key == null ? undefined : byProfile.get(key);
    if (group) {
      group.push(item);
    } else {
      const next = [item];
      groups.push(next);
      if (key != null) byProfile.set(key, next);
    }
  }
  return groups;
}
type Placement = Readonly<{ index: number; x: number; y: number; width: number; height: number }>;

export function battlefieldFootprint(item: BattlefieldItem, height: number, laneWidth: number) {
  const hostWidth = item.tapped || item.landscape ? height : Math.floor(height * .715);
  const side = item.related?.some(entry => entry.placement === "side");
  const under = item.related?.some(entry => entry.placement === "under");
  const childHeight = Math.max(32, Math.round(height * .72));
  const childWidth = Math.min(laneWidth, Math.floor(childHeight * .715));
  const sideReveal = side ? Math.min(childWidth, Math.max(14, Math.ceil(childWidth * .65))) : 0;
  const underReveal = under ? Math.round(childWidth * .42) : 0;
  const reserve = Math.min(Math.max(0, laneWidth - Math.min(hostWidth, Math.max(22, Math.floor(laneWidth * .55)))),
    Math.max(sideReveal, underReveal));
  const host = Math.min(hostWidth, laneWidth - reserve);
  const underDrop = under ? Math.max(11, Math.ceil(height * .18)) : 0;
  return {
    host, width: host + reserve, height: height + underDrop,
    childHeight, childWidth, sideX: Math.max(0, host + reserve - childWidth),
    underX: Math.max(0, host + underReveal - childWidth), underDrop,
  };
}

function pack(items: readonly BattlefieldItem[], width: number, height: number, cardHeight: number, rows: number, overlap: boolean, gap: number) {
  const portrait = Math.floor(cardHeight * 0.715);
  const footprints = items.map(item => battlefieldFootprint(item, cardHeight, width));
  const rowHeight = Math.max(cardHeight, ...footprints.map(item => item.height));
  const pages: Placement[][] = [[]];
  let x = 0;
  let row = 0;
  for (const [index, item] of items.entries()) {
    const footprint = footprints[index];
    if (x > 0 && x + footprint.width > width) {
      x = 0;
      row += 1;
    }
    if (row >= rows || (row > 0 && row * (rowHeight + gap) + footprint.height > height)) {
      row = 0;
      pages.push([]);
    }
    const current = pages[pages.length - 1];
    current.push({
      index,
      x,
      y: row * (rowHeight + gap),
      width: footprint.host,
      height: cardHeight,
    });
    x += overlap && !item.tapped && !item.landscape && !item.related?.length ? Math.max(18, Math.ceil(portrait * 0.6)) : footprint.width + gap;
  }
  if(overlap)for(const page of pages){
    if(page.length<2)continue;
    const last=page[page.length-1];
    const spare=width-last.x-footprints[last.index].width;
    if(spare<=0)continue;
    // Only borrow space when a land really covers another. Preserve the
    // number of cards already packed per page. Small sets separate fully.
    const extra=page.slice(0,-1).map((card,i)=>{
      const pitch=page[i+1].x-card.x;
      if(pitch>=card.width||items[card.index].tapped||items[card.index].landscape||items[card.index].related?.length)return 0;
      const preferred=page.length<=4?card.width+gap:card.width*.88;
      return Math.max(0,preferred-pitch);
    });
    const gain=Math.min(1,spare/Math.max(1,extra.reduce((sum,value)=>sum+value,0)));
    let shift=0;
    for(let i=1;i<page.length;i++){
      shift+=extra[i-1]*gain;
      page[i]={...page[i],x:page[i].x+Math.floor(shift)};
    }
  }
  return pages;
}

export function layoutBattlefieldLane(
  items: readonly BattlefieldItem[],
  kind: BattlefieldLaneKind,
  width: number,
  height: number,
  local: boolean,
  preferredHeight?: number,
) {
  if (!items.length || width < 8 || height < 8) return [[]];
  const lands = kind === "lands";
  const maxRows = lands ? 1 : local && kind === "planeswalkers" ? 2 : 3;
  const widthLimit = width / (items.some(item => item.tapped || item.landscape) ? 1 : 0.715);
  const heightLimit = items.some(item => item.related?.some(entry => entry.placement === "under"))
    ? Math.max(1, Math.min(height - 11, Math.floor(height / 1.18))) : height;
  const maximum = Math.max(1, Math.floor(Math.min(
    heightLimit, widthLimit,
    lands ? (local ? 78 : 54) : (preferredHeight ?? (local ? 130 : 92)),
  )));
  const minimum = Math.min(maximum, lands || kind === "support" || !local ? 42 : 66);
  const gap = local || lands ? 6 : 4;
  let best = pack(items, width, height, maximum, maxRows, lands, gap);
  for (let size = maximum - 1; size >= minimum && best.length > 1; size--) {
    const pages = pack(items, width, height, size, maxRows, lands, gap);
    const fillsSecondRow = local && !lands && !best[0].some(slot => slot.y > 0)
      && pages[0].some(slot => slot.y > 0);
    const fillsThirdRow = local && !lands && new Set(pages[0].map(slot => slot.y)).size === 3
      && new Set(best[0].map(slot => slot.y)).size < 3;
    const showsMore = !lands && (!local || fillsSecondRow || fillsThirdRow) && pages.length === best.length && pages[0].length > best[0].length;
    if (pages.length < best.length || showsMore) best = pages;
  }
  return best;
}
