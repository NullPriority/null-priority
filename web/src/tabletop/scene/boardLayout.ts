import { choicePage, chooseLane, upperKinds, type ChoiceNavigation } from "./choiceNavigation.ts";
import type { BattlefieldAbilityBadge } from "../../CardConditions";
import { battlefieldFootprint, groupBattlefieldLands, laneLabels, layoutBattlefieldLane, type BattlefieldItem, type BattlefieldLaneKind, type RelatedPosition } from "../battlefieldLayout.ts";

export const pitch = 27 * Math.PI / 180;
export const fieldOfView = 27;
export const slabHeight = 4;
export const faceHeight = slabHeight + 0.2;

export type Point = Readonly<{ x: number; y: number }>;
export type Size = Readonly<{ width: number; height: number }>;
export type Rect = Point & Size;

export type SceneCard = Omit<BattlefieldItem, "related"> & Readonly<{
  name: string;
  art?: string;
  fallbackArt?: string;
  artKey?: string;
  playable?: boolean;
  faceDown?: boolean;
  summoningSick?: boolean;
  attackPreview?: boolean;
  pendingAttack?: Readonly<{
    number: number; target?: string; defender?: string; copyOf?: string; active: boolean; enabled: boolean;
  }>;
  abilities?: readonly BattlefieldAbilityBadge[];
  stats?: string;
  loyalty?: number;
  defense?: number;
  counters?: readonly (readonly [name: string, count: number])[];
  damage?: number;
  stackKey?: string;
  accent?: string;
  related?: readonly Readonly<{ placement: RelatedPosition; card: SceneCard }>[];
}>;

export function sceneArtworkKey(card?: SceneCard) {
  return card && !card.faceDown && card.art ? card.artKey ?? card.art : undefined;
}

export const zones = ["ex", "cmd", "lib", "gy"] as const;
export type Zone = typeof zones[number];
export const zoneNames = { ex: "Exile", cmd: "Command", lib: "Library", gy: "Graveyard" };
export type SceneZone = Readonly<{ count: number; representative?: SceneCard; partner?: SceneCard; taxes?: readonly number[]; playable?: boolean }>;
export type SceneSeat = Readonly<{
  retiring?: boolean;
  id: string;
  name: string;
  life: number;
  hand: number;
  knownHandCount?: number;
  counterSummary?: string;
  playerCounters?: readonly { kind: string; amount: number }[];
  mana?: Readonly<Record<string, number>>;
  manaDetail?: readonly import("../../generated/protocol").PublicManaLot[];
  accent: string;
  active?: boolean;
  priority?: boolean;
  damage?: readonly Readonly<{ ref: string; name: string; seat: string; amount: number }>[];
  zones: Readonly<Record<Zone, SceneZone>>;
  lanes: Readonly<Record<BattlefieldLaneKind, readonly SceneCard[]>>;
}>;

export type CardPlacement = Rect & Readonly<{
  key: string;
  transferLift?: number;
  card?: SceneCard;
  partner?: SceneCard;
  seat: string;
  lane?: BattlefieldLaneKind;
  laneKey?: string;
  zone?: Zone;
  relation?: Readonly<{ placement: RelatedPosition; host: string; hostName: string }>;
  stack?: readonly SceneCard[];
  count?: number;
  playable?: boolean;
  taxes?: readonly number[];
}>;

export type LanePlacement = Rect & Readonly<{
  key: string;
  seat: string;
  label: string;
  current: number;
  pages: number;
  choices?: readonly { eligible: number; selected: number }[];
  landStates?: readonly string[];
  stackedHeader?: boolean;
  picker?: ReturnType<typeof chooseLane>;
}>;

export type OpponentZoneDock = Rect & Readonly<{ compact: readonly CardPlacement[] }>;
export type SeatPlacement = Rect & Readonly<{
  seat: SceneSeat;
  local: boolean;
  avatar: Rect;
  header: Rect;
  zoneDock?: OpponentZoneDock;
}>;
export type BoardGuide = Readonly<{ river?: number; from: Point; to: Point; tone: "brass" | "muted" }>;
export const guideHeight = .02;

export function placementThickness(row: CardPlacement) {
  return row.relation?.placement === "under" ? 1.45 : row.relation ? 1.85 : slabHeight;
}

export function placementLayers(row: CardPlacement) {
  return Math.max(1, Math.min(3, row.stack?.length ?? row.count ?? 1));
}

export function placementHasAction(row: CardPlacement) {
  return row.playable || row.card?.playable || row.partner?.playable || row.stack?.some(card => card.playable);
}

export function placementFace(row: CardPlacement) {
  return placementThickness(row) + .2 + placementLayers(row) - 1;
}

export type BoardLayout = Readonly<{
  guides: BoardGuide[];
  seats: SeatPlacement[];
  cards: CardPlacement[];
  lanes: LanePlacement[];
}>;

type Vector = [number, number, number];

export function screenToWorld(point: Point, size: Size, y: number): Vector {
  return [point.x - size.width / 2, y, (point.y - size.height / 2 + y * Math.sin(pitch)) / Math.cos(pitch)];
}

export function worldToScreen([x, y, z]: Vector, size: Size): Point {
  return {
    x: x + size.width / 2,
    y: size.height / 2 + z * Math.cos(pitch) - y * Math.sin(pitch),
  };
}

export function rectCenter(rect: Rect): Point {
  return { x: rect.x + rect.width / 2, y: rect.y + rect.height / 2 };
}

function bandBounds(size: Size, top: number, bottom: number, perspective: boolean, playWidth: number): Rect {
  const width = Math.min(size.width, playWidth);
  const edge = (size.width - width) / 2 + Math.min(14, Math.max(7, width * .007));
  const farEdge = { x: edge, y: top };
  const nearEdge = { x: edge, y: bottom };
  const far = perspective ? unprojectPoint(farEdge, size, faceHeight + 2) : farEdge;
  const near = perspective ? unprojectPoint(nearEdge, size, faceHeight + 2) : nearEdge;
  return { x: near.x, y: far.y, width: size.width - 2 * near.x, height: near.y - far.y };
}

export function tableSurface(size: Size, perspective = true): Rect {
  const outer = { x: -12, y: -12, width: size.width + 24, height: size.height + 24 };
  if (!perspective) return outer;
  // The far side needs more world-space width to cover the same screen pixels.
  const far = unprojectPoint(outer, size, 0);
  const near = unprojectPoint({ x: outer.x, y: outer.y + outer.height }, size, 0);
  return { x: far.x, y: far.y, width: size.width - 2 * far.x, height: near.y - far.y };
}

const localWeights = { creatures: 1.18, support: 1.18, planeswalkers: 0.77 };
const opponentWeights = { creatures: 1.22, support: 1.06, planeswalkers: 0.84 };
export const narrowLaneWidth = 108;

export function laneLabelHeight(own: boolean, width: number) {
  return width < narrowLaneWidth ? 47 : own ? 22 : 24;
}
const opponentZones = ["cmd", "ex", "lib", "gy"] as const;

/** Leave the two raised banks outside the playable rectangle at every zoom. */
export function mapPlayWidth(size:Size, ultrawide:boolean, landscaped:boolean) {
  const width=landscaped && size.width>=700 ? size.width*.85 : size.width;
  return ultrawide ? Math.min(2100,width) : width;
}

export function layoutBoard(
  size: Size, seats: readonly SceneSeat[], localSeat: string, pages: Readonly<Record<string, number>>, perspective = true, playWidth = size.width, bottomInset = 0, topInset = 0,
  choice?: ChoiceNavigation, river = false,
): BoardLayout {
  // Pack one logical table at every desktop resolution. Scale placements,
  // guides and hit regions together, before they reach the perspective camera.
  const scale = Math.max(1, Math.min(size.width / 1250, size.height / 832, 3));
  if (scale <= 1) return arrangeBoard(size, seats, localSeat, pages, perspective, playWidth, bottomInset, topInset, "normal", choice, river);
  const logical = { width: size.width / scale, height: size.height / scale };
  const layout = arrangeBoard(logical, seats, localSeat, pages, perspective, playWidth / scale, bottomInset / scale, topInset / scale, "normal", choice, river);
  // Card thickness and the outer nine-pixel inset stay in screen units.
  const baseline = (box: Size, inset: number) => {
    const bottom = { x: 0, y: box.height - inset - 9 };
    return perspective ? unprojectPoint(bottom, box, faceHeight + 2).y : bottom.y;
  };
  const adjustment = baseline(size, bottomInset) - scale * baseline(logical, bottomInset / scale);
  const lower = layout.seats.find(seat => seat.local)?.y ?? logical.height;
  const point = (p: Point) => ({ x: p.x * scale, y: p.y * scale + (p.y >= lower ? adjustment : 0) });
  const rect = <T extends Rect>(r: T): T => ({ ...r, ...point(r), width: r.width * scale, height: r.height * scale });
  return {
    seats: layout.seats.map(row => ({ ...rect(row), avatar: rect(row.avatar), header: rect(row.header),
      zoneDock: row.zoneDock && { ...rect(row.zoneDock), compact: row.zoneDock.compact.map(rect) } })),
    lanes: layout.lanes.map(rect),
    cards: layout.cards.map(rect),
    guides: layout.guides.map(row => ({ ...row, ...(row.river ? {river:row.river*scale} : {}), from: point(row.from), to: point(row.to) })),
  };
}

// No seat owns the near edge when watching a whole table on a phone.
// Give all seats equal space in rows projected onto one continuous table.
function stationCells(size: Size, count: number, perspective: boolean, bottom: number, guides: BoardGuide[], pair: boolean) {
  const needsRows = size.width < count * 142;
  const rows = !pair && count > 1 && (needsRows || bottom >= 438 && (size.width < 540 || count >= 3)) ? 2 : 1;
  const columns = Math.ceil(count / rows);
  const cells: Rect[] = [];
  for (let row = 0; row < rows; row++) {
    const top = bottom * row / rows;
    const band = bandBounds(size, top + 6, bottom * (row + 1) / rows - 6, perspective, size.width);
    if (row) {
      const divider = bandBounds(size, top, top, perspective, size.width);
      guides.push({ from: divider, to: { x: divider.x + divider.width, y: divider.y }, tone: "brass" });
    }
    const across = Math.min(columns, count - cells.length);
    const width = band.width / across;
    for (let col = 0; col < across; col++) {
      const x = band.x + col * width;
      cells.push({ ...band, x, width });
      if (col) guides.push({ from: { x, y: band.y }, to: { x, y: band.y + band.height }, tone: "muted" });
    }
  }
  return cells;
}

export function layoutWatchBoard(
  size: Size, seats: readonly SceneSeat[], pages: Readonly<Record<string, number>>, perspective: boolean, bottomInset: number,
) {
  return arrangeBoard(size, seats, "", pages, perspective, size.width, bottomInset, 0, "watch");
}

// A player always owns one station, even when both seats share the same
// horizon. Keep that identity for combat, focus, and hand drop geometry.
export function layoutPlayerBoard(
  size: Size, seats: readonly SceneSeat[], local: string, pages: Readonly<Record<string, number>>,
  perspective: boolean, handClearance: number, landscape: boolean, choice?: ChoiceNavigation,
) {
  return arrangeBoard(size, seats, local, pages, perspective, size.width, handClearance, 0,
    landscape ? "pair" : "portrait", choice);
}

function arrangeBoard(
  size: Size, seats: readonly SceneSeat[], localSeat: string, pages: Readonly<Record<string, number>>,
  perspective: boolean, playWidth: number, bottomInset: number, topInset: number, mode: "watch" | "pair" | "portrait" | "normal" = "normal", choice?: ChoiceNavigation, river=false,
): BoardLayout {
  const result: BoardLayout = { seats: [], cards: [], lanes: [], guides: [] };
  if (size.width < 20 || size.height < 20 || !seats.length) return result;
  const local = seats.find(seat => seat.id === localSeat) ?? seats[0];
  const opponents = seats.filter(seat => seat !== local);
  const bottom = Math.max(20, size.height - bottomInset);
  const split = Math.ceil((topInset + bottom) * .50);
  // Reserve the current before placing cards. Mouse hit boxes and combat
  // endpoints use the same positions as the meshes.
  const water = river && opponents.length && mode==="normal" && size.width>=700 && bottom-topInset>=500
    ? Math.min(48,(bottom-topInset)*.057) : 0;
  const far = bandBounds(size, topInset + 9, split - 4 - water/2, perspective, playWidth);
  // A surviving pilot stays in the near half through the victory transition.
  // A single-seat spectator focus can still fill the entire view.
  const near = bandBounds(size, opponents.length || (mode === "normal" && localSeat) ? split + 5 + water/2 : topInset + 9, bottom - 9, perspective, playWidth);
  const pad = Math.min(9, Math.max(4, size.width * .006));
  const opponentWidth = far.width / Math.max(opponents.length, 1);
  const grid = mode === "pair" || mode === "watch";
  const player = mode === "pair" || mode === "portrait";
  const cells = grid ? stationCells(size, seats.length, perspective, bottom, result.guides, mode === "pair") : undefined;
  if (!grid && opponents.length) {
    const divider = bandBounds(size, split, split, perspective, playWidth);
    result.guides.push({
      from: divider, to: { x: divider.x + divider.width, y: divider.y }, tone: "brass",
      ...(water ? {river:water} : {}),
    });
  }

  const ordered = mode === "pair" ? [local, ...opponents] : grid ? seats : [...opponents, local];
  for (const [ordinal, seat] of ordered.entries()) {
    const own = mode !== "watch" && seat === local;
    const band = cells?.[ordinal] ?? (own ? near : far);
    const x = band.x + (own || grid ? pad : ordinal * opponentWidth + pad);
    const y = band.y;
    const width = (own || grid ? band.width : opponentWidth) - 2 * pad;
    const height = band.height;
    const avatarSize = Math.min(own ? 87 : 74, Math.max(28, height * (own ? 0.26 : 0.22)), width * 0.22);
    const space = Math.max(6, Math.min(12, size.width * 0.007));
    const square = own || grid || (player && height < 235);
    const rows = square ? 2 : 3;
    // Allow the life plinth and anonymous hand to clear even the first
    // opponent's projected command zone on a compact phone.
    const wellLimit = (height - avatarSize - (own ? 55 : 66) - (rows - 1) * space) / (1.38 * rows);
    const well = Math.floor(Math.max(20, Math.min(width * (own && !grid ? 0.075 : 0.155), wellLimit, own ? 102 : 79)));
    const wellHeight = Math.floor(well * 1.38);
    // Keep the near divider and zone wells fixed. Only tighten the
    // desktop pilot's title and lane captions, leaving the portrait alone.
    const desktopPilot = own && mode === "normal" && Boolean(localSeat) && width >= 800;
    const headerHeight = desktopPilot ? 27 : Math.min(own ? 37 : 48, Math.max(28, height * 0.12));
    const graveStep = well + space + (own ? 0 : Math.ceil(well * .16));
    // Beside the plinth on shallow seats, below it when there is headroom.
    const beside = player && square && height < avatarSize + 2 * wellHeight + space + 59;
    const wellStart = beside ? x + Math.max(avatarSize, own ? 52 : 38) + space : x;
    const landStart = wellStart + graveStep + well + space;
    const right = square ? landStart : x + Math.max(avatarSize, well) + space;
    const seatRect = { x, y, width, height };
    const avatar = { x, y: y + 2, width: avatarSize, height: avatarSize };
    const headerX = x + avatarSize + space;
    const header = { x: headerX, y: desktopPilot ? y - 3 : y, width: Math.max(0, x + width - headerX), height: headerHeight };
    if (seat.retiring) {
      result.seats.push({ ...seatRect, avatar, header, seat, local: own });
      continue;
    }
    const zoneTop = y + height - 2 * wellHeight - space;
    const ownWells = zones.map((zone, index) => placeZone(seat, zone,
      wellStart + (index % 2) * (well + space), zoneTop + Math.floor(index / 2) * (wellHeight + space), well, wellHeight));
    const opponentTop = zoneTop - wellHeight - space;
    const compact = opponentZones.map((zone, index) => placeZone(seat, zone,
      index === 3 ? x + graveStep : x, opponentTop + Math.min(2, index) * (wellHeight + space), well, wellHeight));
    const zoneDock = square ? undefined : { x, y: opponentTop, width: well, height: 3 * wellHeight + 2 * space, compact };
    result.seats.push({ ...seatRect, avatar, header, seat, local: own, zoneDock });
    result.cards.push(...(square ? ownWells : compact));
    result.guides.push({
      from: { x: header.x, y: header.y + header.height }, to: { x: x + width, y: header.y + header.height }, tone: "muted",
    });
    if (!grid && !own && ordinal + 1 < opponents.length) {
      const boundary = x + width + pad;
      result.guides.push({ from: { x: boundary, y }, to: { x: boundary, y: y + height }, tone: "muted" });
    }

    const lanes = upperKinds.filter(kind => seat.lanes[kind].length)
      .map(kind => ({ kind, groups: groupIdenticalCards(seat.lanes[kind]) }));
    const permanentCount = lanes.reduce((total, lane) => total + lane.groups.length, 0);
    const spareRoom = Math.min(1, Math.max(0, (8 - permanentCount) / 5));
    const spaciousHeight = own ? Math.min(184, Math.max(154, size.height * .177))
      : Math.min(158, Math.max(110, size.height * .154));
    const permanentHeight = wellHeight + Math.max(0, spaciousHeight - wellHeight) * spareRoom;
    const available = Math.max(0, x + width - right);
    const start = header.y + headerHeight;
    const contentHeight = y + height - start;
    // A short, single-seat spectator view has no hand to clear. Use that
    // space for the land itself so its counter stays smaller than the card.
    const focused = own && !localSeat && seats.length === 1;
    const landHeight = Math.min(contentHeight, player ? Math.min(84, Math.max(61, contentHeight * .34))
      : grid ? Math.max(72, Math.min(96, contentHeight * .3)) : own
      ? Math.min(100, Math.max(focused ? 68 : 40, size.height * .104))
      : Math.max(wellHeight, Math.min(74, contentHeight * .25)));
    const clearance = own && !focused && !player ? Math.min(82, size.height * .088, contentHeight * .25) : 0;
    // Two minimum-size permanents, a six-pixel gap and a caption. A short
    // table can borrow a little room without dropping lands under the fan.
    const shortfall = desktopPilot ? Math.max(0, 152 + clearance + landHeight - contentHeight) : 0;
    let landTrim = Math.min(shortfall, Math.max(0, landHeight - 64));
    const shallow = player && height < 170 && available > 100;
    const sideBySide = lanes.length > 0 && (focused && height < 300 && available >= 300 || shallow);
    const noLandRow = sideBySide && shallow && !seat.lanes.lands.length;
    const sideWidth = sideBySide && !noLandRow ? Math.round(available * (lanes.length > 1 ? .34 : .42)) : 0;
    let laneHeight = sideBySide ? contentHeight : contentHeight - landHeight - clearance + landTrim;
    let cursor = right;
    const weights = own ? localWeights : opponentWeights;
    const picker = player && lanes.length > 1 && (available-sideWidth) < 77 * lanes.length
      ? chooseLane(seat, pages, choice) : undefined;
    const visible = picker ? lanes.filter(lane => lane.kind === picker.current.kind) : lanes;
    const totalWeight = visible.reduce((sum, { kind }) => sum + weights[kind], 0);
    // Leave the fan clearance intact. Borrow only land height that buys
    // a third row of full-size targets, and only on a crowded near board.
    const thirdRowHeight = 24 + 3 * 66 + 2 * 6;
    const extra = thirdRowHeight - laneHeight;
    if (desktopPilot && !sideBySide && extra > 0 && landHeight - landTrim - extra >= 64 &&
        visible.some(({kind, groups}) => {
          if (kind === "planeswalkers" || groups.length < 3) return false;
          const width = available * weights[kind] / totalWeight - 10;
          const cards = groups.map(group => group[0]);
          const current = layoutBattlefieldLane(cards, kind, width, laneHeight - 24, true, permanentHeight);
          if (current.length < 2) return false;
          const expanded = layoutBattlefieldLane(cards, kind, width, thirdRowHeight - 24, true, permanentHeight);
          return expanded[0].length > current[0].length;
        })) {
      laneHeight += extra;
      landTrim += extra;
    }

    for (const { kind, groups } of visible) {
      const laneWidth = (available - sideWidth) * weights[kind] / totalWeight;
      addLane(seat, kind, { x: cursor, y: start, width: laneWidth, height: laneHeight }, own, permanentHeight, groups, undefined, picker);
      cursor += laneWidth;
    }
    if (noLandRow) continue;
    const landBounds = sideBySide
      ? { x: cursor, y: start, width: sideWidth, height: contentHeight }
      : { x: landStart, y: start + laneHeight, width: Math.max(0, x + width - landStart), height: landHeight - landTrim };
    const landGroups = groupBattlefieldLands(seat.lanes.lands, landBounds.width);
    const tapped = landGroups.filter(([card]) => card.tapped);
    const untapped = landGroups.filter(([card]) => !card.tapped);
    if (player && landBounds.width < 148 && tapped.length) {
      // A slim phone column can't hold two labels and two pagers. Keep
      // untapped lands first, then rotate the tapped ones as usual.
      addLane(seat, "lands", landBounds, own, wellHeight, [...untapped, ...tapped]);
    } else if (!tapped.length) {
      addLane(seat, "lands", landBounds, own, wellHeight, landGroups);
    } else if (!untapped.length) {
      const offset = sideBySide ? 0 : Math.max(0, Math.min(landBounds.width * .36, landBounds.width - tapped.length * 54));
      addLane(seat, "lands", { ...landBounds, x: landBounds.x + offset, width: landBounds.width - offset },
        own, wellHeight, tapped, "tapped");
    } else {
      const gap = Math.min(space * 1.5, landBounds.width * .1);
      const trackWidth = landBounds.width - gap;
      const share = Math.min(.72, Math.max(.36, untapped.length / (untapped.length + tapped.length * 1.25)));
      const untappedWidth = trackWidth * share;
      addLane(seat, "lands", { ...landBounds, width: untappedWidth }, own, wellHeight, untapped, "untapped");
      addLane(seat, "lands", { ...landBounds, x: landBounds.x + untappedWidth + gap, width: trackWidth - untappedWidth },
        own, wellHeight, tapped, "tapped");
    }
  }
  return result;

  function addLane(seat: SceneSeat, kind: BattlefieldLaneKind, bounds: Rect, own: boolean, preferred: number,
    groups = groupIdenticalCards(seat.lanes[kind]), side?: "untapped" | "tapped", picker?: LanePlacement["picker"]) {
    const key = seat.id + ":" + kind + (side ? ":" + side : "");
    const label = side === "tapped" ? "Tapped lands" : side === "untapped" ? "Untapped lands" : laneLabels[kind];
    const representatives = groups.map(group => group[0]);
    // Reserve a second line only for a narrow lane that actually pages.
    // The local lane needs the same clearance as an opponent's lane.
    let labelSpace = (grid || player) && groups.length === 1 && !picker ? 19 : player ? 29 : 26;
    const sideInset = own ? 5 : 3;
    const laneWidth = bounds.width - 2 * sideInset;
    const nearDesktop = own && mode === "normal" && localSeat && size.width >= 800;
    if (nearDesktop && bounds.width >= narrowLaneWidth) labelSpace = kind === "lands" ? 21 : 22;
    const usableHeight = bounds.height - labelSpace - 2;
    // A small screen can make zone wells narrower than the stat line on
    // a creature. Keep two rows possible and avoid moving the cards when
    // their power changes. Land and support capacity are independent.
    const compactHeight = Math.min(52, Math.floor((usableHeight - 6) / 2));
    const preferredHeight = player && kind !== "lands" ? Math.max(preferred, 42, compactHeight)
      : own && kind === "creatures" && size.width < 650 ? Math.max(preferred, compactHeight) : preferred;
    let fits = layoutBattlefieldLane(representatives, kind, laneWidth, usableHeight, own, preferredHeight);
    // A few pixels of browser chrome can leave the lane just shy of two
    // 66px cards. Fit the second row only if it replaces a page, keeping
    // full-size cards for sparse boards and preserving attachment clearance.
    if (nearDesktop && kind === "creatures" && fits.length > 1 && !representatives.some(card => card.related?.length)) {
      const fitHeight = Math.floor((usableHeight - 6) / 2);
      if (fitHeight >= 59 && fitHeight < 66) {
        const twoRows = layoutBattlefieldLane(representatives, kind, laneWidth, usableHeight, own, fitHeight);
        if (twoRows[0].length > fits[0].length) fits = twoRows;
      }
    }
    const stackedHeader = fits.length > 1 && bounds.width < (picker ? 103 : narrowLaneWidth)
      && bounds.height >= (picker ? 100 : kind === "lands" ? 71 : 81);
    // A CSS picker retains its height as the far edge recedes. Leave
    // a little more clearance on that side only when a pager is present.
    const distantPager = !player && !grid && !own && perspective && fits.length > 1;
    if (stackedHeader || distantPager) {
      labelSpace = stackedHeader ? (player ? picker ? 53 : 48 : laneLabelHeight(own, bounds.width)) : 31;
      fits = layoutBattlefieldLane(representatives, kind, laneWidth, bounds.height - labelSpace - 2, own, preferredHeight);
    }
    // If the source would leave view during target or cost selection,
    // give it one fixed column. Pack all other groups in the remaining
    // width, retaining their original order and complete attachment bounds.
    if (choice?.source && fits.length > 1 && kind !== "lands" &&
        !choice.eligible.has(choice.source) && !choice.selected.has(choice.source)) {
      const origin = representatives.findIndex(card => card.id === choice.source);
      if (origin >= 0 && fits.some(page => !page.some(slot => slot.index === origin)
        && page.some(slot => groups[slot.index].some(card => choice.eligible.has(card.id))))) {
        const height = fits[0][0].height;
        const footprint = battlefieldFootprint(representatives[origin], height, laneWidth);
        const reserved = footprint.width + (own ? 6 : 4);
        const rest = representatives.filter((_, i) => i !== origin);
        const minWidth = Math.max(...rest.map(card => battlefieldFootprint(card, Math.min(height, 36), laneWidth).width));
        if (laneWidth - reserved >= minWidth) {
          const originSlot = {x:0, y:0, width:footprint.host, height, index:origin};
          const packed = layoutBattlefieldLane(rest, kind, laneWidth - reserved, bounds.height-labelSpace-2, own, height);
          fits = packed.map(page => [originSlot, ...page.map(slot => ({
            ...slot, x:slot.x + reserved, index:slot.index < origin ? slot.index : slot.index+1,
          }))]);
        }
      }
    }
    const preferredPage = Math.max(0, Math.min(pages[key] ?? 0, fits.length - 1));
    const {current, choices} = choicePage(key, preferredPage, fits, groups, choice);
    const landStates = player && kind === "lands" && !side && fits.length > 1 && representatives.some(c=>c.tapped)
      ? fits.map(page => {
          const tapped = page.filter(slot => representatives[slot.index].tapped).length;
          return tapped === page.length ? "Tapped" : tapped ? "Untapped and tapped" : "Untapped";
        }) : undefined;
    result.lanes.push({ ...bounds, key, seat: seat.id, label, current, pages: fits.length,
      stackedHeader, choices, picker, landStates });
    const boundary = bounds.x + bounds.width;
    result.guides.push(kind === "lands"
      ? { from: bounds, to: { x: boundary, y: bounds.y }, tone: "muted" }
      : { from: { x: boundary, y: bounds.y }, to: { x: boundary, y: bounds.y + bounds.height - 4 }, tone: "muted" });
    for (const slot of fits[current]) {
      const card = representatives[slot.index];
      const visibleHeight = card.tapped || card.landscape ? Math.round(slot.height * 0.715) : slot.height;
      const footprint = battlefieldFootprint(card, slot.height, laneWidth);
      const top = kind === "lands" ? bounds.height - visibleHeight - footprint.underDrop
        : labelSpace + slot.y + (slot.height - visibleHeight) / 2;
      const parent: CardPlacement = {
        key: card.id, card, seat: seat.id, lane: kind, laneKey: key, stack: groups[slot.index],
        x: bounds.x + slot.x + sideInset, y: bounds.y + top,
        width: slot.width, height: visibleHeight,
      };
      const linked = placeRelated(parent, card, "under", footprint, choice);
      const attached = placeRelated(parent, card, "side", footprint, choice);
      if (linked) result.cards.push(linked);
      result.cards.push(parent);
      if (attached) result.cards.push(attached);
    }
  }
}

function groupIdenticalCards(cards: readonly SceneCard[]) {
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

function placeRelated(parent: CardPlacement, host: SceneCard, placement: RelatedPosition,
  footprint: ReturnType<typeof battlefieldFootprint>, choice?: ChoiceNavigation): CardPlacement | undefined {
  const stack = host.related?.filter(entry => entry.placement === placement).map(entry => entry.card);
  const card = stack?.find(item => choice?.eligible.has(item.id)) ?? stack?.find(item => choice?.selected.has(item.id)) ?? stack?.[0];
  if (!card) return;
  const under = placement === "under";
  const height = footprint.childHeight;
  return {
    key: "related:" + placement + ":" + host.id + ":" + card.id,
    seat: parent.seat, lane: parent.lane, laneKey: parent.laneKey, card, stack, relation: { placement, host: host.id, hostName: host.name },
    x: parent.x + (under ? Math.min(footprint.underX, footprint.sideX) : footprint.sideX),
    y: parent.y + (under ? parent.height - height + footprint.underDrop : Math.max(0, (parent.height - height) / 2)),
    width: footprint.childWidth, height,
  };
}

function placeZone(seat: SceneSeat, zone: Zone, x: number, y: number, width: number, height: number): CardPlacement {
  const row = seat.zones[zone];
  return {
    key: seat.id + ":" + zone, seat: seat.id, zone, x, y, width, height, count: row.count,
    card: row.representative, partner: row.partner, taxes: row.taxes, playable: row.playable,
  };
}

export function perspectiveDistance(height: number) {
  return height / (2 * Math.tan(fieldOfView * Math.PI / 360));
}

export function perspectivePoint(point: Point, size: Size, height: number): Point {
  const distance = perspectiveDistance(size.height);
  const [, y, z] = screenToWorld(point, size, height);
  const scale = distance / (distance - y * Math.cos(pitch) - z * Math.sin(pitch));
  return {
    x: size.width / 2 + (point.x - size.width / 2) * scale,
    y: size.height / 2 + (point.y - size.height / 2) * scale,
  };
}

export function unprojectPoint(point: Point, size: Size, height: number): Point {
  const distance = perspectiveDistance(size.height);
  const dy = point.y - size.height / 2;
  const depth = dy * (distance - height / Math.cos(pitch)) / (distance + dy * Math.tan(pitch));
  const scale = 1 + dy * Math.tan(pitch) / distance;
  return {
    x: size.width / 2 + (point.x - size.width / 2) * (distance - height / Math.cos(pitch)) / (distance * scale),
    y: size.height / 2 + depth,
  };
}

export function perspectiveBounds(rect: Rect, size: Size, height: number): Rect {
  const project = (point: Point) => perspectivePoint(point, size, height);
  const points = [
    project(rect),
    project({ x: rect.x + rect.width, y: rect.y }),
    project({ x: rect.x, y: rect.y + rect.height }),
    project({ x: rect.x + rect.width, y: rect.y + rect.height }),
  ];
  const x = Math.min(...points.map(point => point.x));
  const y = Math.min(...points.map(point => point.y));
  return { x, y, width: Math.max(...points.map(point => point.x)) - x, height: Math.max(...points.map(point => point.y)) - y };
}
