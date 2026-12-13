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
  abilities?: readonly BattlefieldAbilityBadge[];
  stats?: string;
  loyalty?: number;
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
  accent: string;
  active?: boolean;
  priority?: boolean;
  damage?: readonly Readonly<{ ref: string; name: string; seat: string; amount: number }>[];
  zones: Readonly<Record<Zone, SceneZone>>;
  lanes: Readonly<Record<BattlefieldLaneKind, readonly SceneCard[]>>;
}>;

export type CardPlacement = Rect & Readonly<{
  key: string;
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
}>;

export type OpponentZoneDock = Rect & Readonly<{ compact: readonly CardPlacement[] }>;
export type SeatPlacement = Rect & Readonly<{
  seat: SceneSeat;
  local: boolean;
  avatar: Rect;
  header: Rect;
  zoneDock?: OpponentZoneDock;
}>;
export type BoardGuide = Readonly<{ from: Point; to: Point; tone: "brass" | "muted" }>;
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

const upperKinds = ["creatures", "support", "planeswalkers"] as const;
const localWeights = { creatures: 1.18, support: 1.18, planeswalkers: 0.77 };
const opponentWeights = { creatures: 1.22, support: 1.06, planeswalkers: 0.84 };
export const narrowLaneWidth = 108;

export function laneLabelHeight(own: boolean, width: number) {
  return own ? 22 : width < narrowLaneWidth ? 38 : 24;
}
const opponentZones = ["cmd", "ex", "lib", "gy"] as const;

export function layoutBoard(
  size: Size, seats: readonly SceneSeat[], localSeat: string, pages: Readonly<Record<string, number>>, perspective = true, playWidth = size.width, bottomInset = 0, topInset = 0,
): BoardLayout {
  // Pack one logical table at every desktop resolution. Scale placements,
  // guides and hit regions together, before they reach the perspective camera.
  const scale = Math.max(1, Math.min(size.width / 1250, size.height / 832, 3));
  if (scale <= 1) return arrangeBoard(size, seats, localSeat, pages, perspective, playWidth, bottomInset, topInset);
  const logical = { width: size.width / scale, height: size.height / scale };
  const layout = arrangeBoard(logical, seats, localSeat, pages, perspective, playWidth / scale, bottomInset / scale, topInset / scale);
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
    guides: layout.guides.map(row => ({ ...row, from: point(row.from), to: point(row.to) })),
  };
}

function arrangeBoard(
  size: Size, seats: readonly SceneSeat[], localSeat: string, pages: Readonly<Record<string, number>>,
  perspective: boolean, playWidth: number, bottomInset: number, topInset: number,
): BoardLayout {
  const result: BoardLayout = { seats: [], cards: [], lanes: [], guides: [] };
  if (size.width < 20 || size.height < 20 || !seats.length) return result;
  const local = seats.find(seat => seat.id === localSeat) ?? seats[0];
  const opponents = seats.filter(seat => seat !== local);
  const bottom = Math.max(20, size.height - bottomInset);
  const split = Math.ceil((topInset + bottom) * .50);
  const far = bandBounds(size, topInset + 9, split - 4, perspective, playWidth);
  const near = bandBounds(size, opponents.length ? split + 5 : topInset + 9, bottom - 9, perspective, playWidth);
  const pad = Math.min(9, Math.max(4, size.width * .006));
  const opponentWidth = far.width / Math.max(opponents.length, 1);
  if (opponents.length) {
    const divider = bandBounds(size, split, split, perspective, playWidth);
    result.guides.push({
      from: divider, to: { x: divider.x + divider.width, y: divider.y }, tone: "brass",
    });
  }

  for (const [ordinal, seat] of [...opponents, local].entries()) {
    const own = seat === local;
    const band = own ? near : far;
    const x = band.x + (own ? pad : ordinal * opponentWidth + pad);
    const y = band.y;
    const width = (own ? band.width : opponentWidth) - 2 * pad;
    const height = band.height;
    const avatarSize = Math.min(own ? 87 : 74, Math.max(28, height * (own ? 0.26 : 0.22)), width * 0.22);
    const space = Math.max(6, Math.min(12, size.width * 0.007));
    const rows = own ? 2 : 3;
    // Allow the life plinth and anonymous hand to clear even the first
    // opponent's projected command zone on a compact phone.
    const wellLimit = (height - avatarSize - (own ? 55 : 66) - (rows - 1) * space) / (1.38 * rows);
    const well = Math.floor(Math.max(20, Math.min(width * (own ? 0.075 : 0.155), wellLimit, own ? 102 : 79)));
    const wellHeight = Math.floor(well * 1.38);
    const headerHeight = Math.min(own ? 37 : 48, Math.max(28, height * 0.12));
    const graveStep = well + space + (own ? 0 : Math.ceil(well * .16));
    const landStart = x + graveStep + well + space;
    const right = own ? landStart : x + Math.max(avatarSize, well) + space;
    const seatRect = { x, y, width, height };
    const avatar = { x, y: y + 2, width: avatarSize, height: avatarSize };
    const headerX = x + avatarSize + space;
    const header = { x: headerX, y, width: Math.max(0, x + width - headerX), height: headerHeight };
    if (seat.retiring) {
      result.seats.push({ ...seatRect, avatar, header, seat, local: own });
      continue;
    }
    const zoneTop = y + height - 2 * wellHeight - space;
    const ownWells = zones.map((zone, index) => placeZone(seat, zone,
      x + (index % 2) * (well + space), zoneTop + Math.floor(index / 2) * (wellHeight + space), well, wellHeight));
    const opponentTop = zoneTop - wellHeight - space;
    const compact = opponentZones.map((zone, index) => placeZone(seat, zone,
      index === 3 ? x + graveStep : x, opponentTop + Math.min(2, index) * (wellHeight + space), well, wellHeight));
    const zoneDock = own ? undefined : { x, y: opponentTop, width: well, height: 3 * wellHeight + 2 * space, compact };
    result.seats.push({ ...seatRect, avatar, header, seat, local: own, zoneDock });
    result.cards.push(...(own ? ownWells : compact));
    result.guides.push({
      from: { x: header.x, y: header.y + header.height }, to: { x: x + width, y: header.y + header.height }, tone: "muted",
    });
    if (!own && ordinal + 1 < opponents.length) {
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
    const start = y + headerHeight;
    const contentHeight = height - headerHeight;
    const landHeight = Math.min(contentHeight, own
      ? Math.min(100, Math.max(40, size.height * .104))
      : Math.max(wellHeight, Math.min(74, contentHeight * .25)));
    const clearance = own ? Math.min(82, size.height * .088, contentHeight * .25) : 0;
    const laneHeight = contentHeight - landHeight - clearance;
    let cursor = right;
    const weights = own ? localWeights : opponentWeights;
    const totalWeight = lanes.reduce((sum, { kind }) => sum + weights[kind], 0);

    for (const { kind, groups } of lanes) {
      const laneWidth = available * weights[kind] / totalWeight;
      addLane(seat, kind, { x: cursor, y: start, width: laneWidth, height: laneHeight }, own, permanentHeight, groups);
      cursor += laneWidth;
    }
    const landBounds = { x: landStart, y: start + laneHeight, width: Math.max(0, x + width - landStart), height: landHeight };
    const landGroups = groupBattlefieldLands(seat.lanes.lands);
    const tapped = landGroups.filter(([card]) => card.tapped);
    const untapped = landGroups.filter(([card]) => !card.tapped);
    if (!tapped.length) {
      addLane(seat, "lands", landBounds, own, wellHeight, landGroups);
    } else if (!untapped.length) {
      const offset = Math.max(0, Math.min(landBounds.width * .36, landBounds.width - tapped.length * 54));
      addLane(seat, "lands", { ...landBounds, x: landStart + offset, width: landBounds.width - offset },
        own, wellHeight, tapped, "tapped");
    } else {
      const gap = Math.min(space * 1.5, landBounds.width * .1);
      const trackWidth = landBounds.width - gap;
      const share = Math.min(.72, Math.max(.36, untapped.length / (untapped.length + tapped.length * 1.25)));
      const untappedWidth = trackWidth * share;
      addLane(seat, "lands", { ...landBounds, width: untappedWidth }, own, wellHeight, untapped, "untapped");
      addLane(seat, "lands", { ...landBounds, x: landStart + untappedWidth + gap, width: trackWidth - untappedWidth },
        own, wellHeight, tapped, "tapped");
    }
  }
  return result;

  function addLane(seat: SceneSeat, kind: BattlefieldLaneKind, bounds: Rect, own: boolean, preferred: number,
    groups = groupIdenticalCards(seat.lanes[kind]), side?: "untapped" | "tapped") {
    const key = seat.id + ":" + kind + (side ? ":" + side : "");
    const label = side === "tapped" ? "Tapped lands" : side === "untapped" ? "Untapped lands" : laneLabels[kind];
    const representatives = groups.map(group => group[0]);
    const labelSpace = laneLabelHeight(own, bounds.width);
    const sideInset = own ? 5 : 3;
    const laneWidth = bounds.width - 2 * sideInset;
    const fits = layoutBattlefieldLane(representatives, kind, laneWidth, bounds.height - labelSpace - 2, own, preferred);
    const current = Math.max(0, Math.min(pages[key] ?? 0, fits.length - 1));
    result.lanes.push({ ...bounds, key, seat: seat.id, label, current, pages: fits.length });
    const boundary = bounds.x + bounds.width;
    result.guides.push(kind === "lands"
      ? { from: bounds, to: { x: boundary, y: bounds.y }, tone: "muted" }
      : { from: { x: boundary, y: bounds.y }, to: { x: boundary, y: bounds.y + bounds.height - 4 }, tone: "muted" });
    for (const slot of fits[current]) {
      const card = representatives[slot.index];
      const visibleHeight = card.tapped ? Math.round(slot.height * 0.715) : slot.height;
      const footprint = battlefieldFootprint(card, slot.height, laneWidth);
      const top = kind === "lands" ? bounds.height - visibleHeight - footprint.underDrop
        : labelSpace + slot.y + (slot.height - visibleHeight) / 2;
      const parent: CardPlacement = {
        key: card.id, card, seat: seat.id, lane: kind, laneKey: key, stack: groups[slot.index],
        x: bounds.x + slot.x + sideInset, y: bounds.y + top,
        width: slot.width, height: visibleHeight,
      };
      const linked = placeRelated(parent, card, "under", footprint);
      const attached = placeRelated(parent, card, "side", footprint);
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
  footprint: ReturnType<typeof battlefieldFootprint>): CardPlacement | undefined {
  const stack = host.related?.filter(entry => entry.placement === placement).map(entry => entry.card);
  const card = stack?.[0];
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
