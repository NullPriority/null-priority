import { list, record } from "../../choices.ts";
import { consecutiveMotion, recentPublicEvents, type BoardMotion } from "./planCues.ts";
import { planStackCues } from "./planStackMotion.ts";
import type { CardPlacement, Point, Rect } from "../scene/boardLayout.ts";
import { equipmentPath, reflowId, snapshot } from "./equipmentPath.ts";
import { tokenContact } from "./planPermanentArrivals.ts";

export type EntryPlacement = CardPlacement & { entryFan?: number };

export const spaceDuration = 335;
export const entryStagger = (index: number) => Math.min(index, 7) * 51;
export const entryDuration = (index: number) => tokenContact + entryStagger(index) + 155;

// Entry receipts describe the entire update. Only the public creation
// activity, paired with its observed resolving stack item, identifies a
// source. Multiple possible creators on one seat stay unassociated.
export function tokenOrigins(previous: BoardMotion, current: BoardMotion, before: readonly CardPlacement[],
  after: readonly CardPlacement[], slots: ReadonlySet<string>, spellCenter: (ref: string) => Point | undefined) {
  const origins = new Map<string, Point>();
  if (!slots.size || !consecutiveMotion(previous, current)) return origins;
  const events = recentPublicEvents(previous, current);
  const creations = events.filter(event => event.c === "token.create");
  if (!creations.length) return origins;
  const resolved = planStackCues(previous, current).filter(cue => cue.kind === "resolve");
  for (const creation of creations) {
    const seat = creation.a, source = record(creation.source);
    if (typeof seat !== "string" || creations.filter(c => c.a === seat).length !== 1 ||
      source.v !== 1 || typeof source.label !== "string" || !source.label || source.label === "?") continue;
    const resolution = events.find(e => e.c === "stack.resolve" && Number(e.id) > Number(creation.id));
    const ref = record(resolution?.motion).ref;
    if (!resolved.some(c => c.ref === ref)) continue;
    const stack = list(previous.view.state.stack).map(record).find(row => row.id === ref);
    if (!stack || typeof ref !== "string" || stack.phased_out) continue;
    const traced = record(record(stack.trace).source).ref;
    let center: Point | undefined;
    if (source.kind === "ability" && (stack.kind === "activated_ability" || stack.kind === "triggered_ability")) {
      const creator = before.find(row => !row.zone && row.card && !row.card.faceDown &&
        (row.stack ?? [row.card]).some(card => card.id === traced && !card.faceDown &&
          (card.name === source.label || stack.n === source.label)));
      if (creator) center = { x: creator.x + creator.width / 2, y: creator.y + creator.height / 2 };
    } else if (stack.n === source.label && ((source.kind === "spell" && stack.kind === "spell") ||
      (source.kind === "copy" && stack.kind === "spell_copy"))) center = spellCenter(ref);
    if (!center) continue;
    const tokens = new Set(list(record(record(current.view.state.players)[seat]).bf).map(record)
      .filter(card => card.tok && !card.fd && !card.phased_out).map(card => card.id));
    for (const row of after) if (slots.has(row.key) && row.seat === seat && row.card && tokens.has(row.card.id)) {
      origins.set(row.key, center);
    }
  }
  return origins;
}

// Grow within the cleared footprint. Never expand through adjacent cards
// while a crowded row is compressing, and keep the base centre stationary.
export function entryPose(row: Rect, elapsed: number, index: number, origin?: Point):
  { scale: number; landed: boolean; lift: number; rect: Rect; fan?: number } {
  const time = elapsed - entryStagger(index);
  const t = Math.min(1, Math.max(0, (time - spaceDuration) / (tokenContact - spaceDuration)));
  const rebound = Math.min(1, Math.max(0, (time - tokenContact) / 155));
  if (origin) {
    // Rise clear of the source before the lane finishes opening, then
    // decelerate over the new footprint and fall vertically into contact.
    const flight = Math.min(1, Math.max(0, time / tokenContact));
    if (flight === 1) return { scale: 1, landed: true, lift: 0, rect: row };
    const travel = Math.min(1, flight / .78);
    const from = 1 - travel * travel * (3 - 2 * travel);
    const fall = Math.max(0, (flight - .7) / .3);
    const lift = row.height * .68 * (1 - (1 - flight) ** 4) * (1 - fall * fall);
    const scale = 1 - (1 - Math.min(1, flight / .76)) ** 3 + .09 * Math.sin(flight * Math.PI);
    const width = row.width * scale, height = row.height * scale;
    const x = row.x + row.width / 2, y = row.y + row.height / 2;
    const sweep = (index % 2 ? -1 : 1) * row.width * .17 * Math.sin(Math.PI * travel);
    const fan = Math.sin(Math.PI * flight) ** 2;
    return { scale, landed: time >= tokenContact, lift: Math.max(0, lift), fan,
      rect: { x: x + (origin.x - x) * from + sweep - width / 2,
        y: y + (origin.y - y) * from - height / 2, width, height } };
  }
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
    if (!row.card || row.zone || row.card.faceDown) continue;
    const same = sources.get(reflowId(row)) ?? row.stack?.map(card => sources.get(reflowId({ ...row, card }))).find(Boolean);
    if (!same || row.seat !== same.seat) continue;
    // A land tapping to pay Equip in this packet suppresses ordinary
    // same-lane shuffles, but it must not cancel the equipment's flight.
    if (turning.has(row.seat) && row.relation?.host === same.relation?.host) continue;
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
