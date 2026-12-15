import { asList, asRecord } from "./CardSurface";
import { tableSeat } from "./SeatLabel";
import type { JsonValue } from "./generated/protocol";
import type { ProjectedView } from "./protocol";

export type CombatLink = { from: string; to: string; kind: "attack" | "block"; staged?: boolean };
export type CombatAim = { source: string; sources?: readonly string[]; destinations: readonly string[]; kind?: CombatLink["kind"] };

function references(value: JsonValue | undefined): string[] {
  const rows = Array.isArray(value) ? value : [value];
  return rows.filter((item): item is string => typeof item === "string" && item !== "");
}

export function combatAssignmentRows(value: JsonValue | undefined) {
  return asList(value).map(asRecord).map(row => ({
    ref: String(row.value),
    options: asList(row.options).map(option => String(asRecord(option).value)),
    capacity: Number(row.maximum ?? 1),
  }));
}

export function toggleCombatAssignment(
  row: ReturnType<typeof combatAssignmentRows>[number] | undefined,
  selected: Record<string, JsonValue>,
  target: string,
) {
  if (!row?.options.includes(target)) return undefined;
  const existing = references(selected[row.ref]);
  const next = { ...selected };
  if (existing.includes(target)) {
    const retained = existing.filter(ref => ref !== target);
    if (retained.length) next[row.ref] = retained;
    else delete next[row.ref];
  } else if (row.capacity === 1) {
    next[row.ref] = target;
  } else if (existing.length < row.capacity) {
    next[row.ref] = [...existing, target];
  } else return undefined;
  return next;
}

export function combatLinks(
  projectedCombat: JsonValue | undefined,
  attackDraft: Record<string, string> = {},
  blockDraft?: JsonValue,
  replaceBlocked = false,
): CombatLink[] {
  const combat = asRecord(projectedCombat);
  const pairs = new Map<string, CombatLink>();
  function add(from: string, to: string, kind: CombatLink["kind"], staged = false) {
    if (!from || !to) return;
    const key = JSON.stringify([kind, from, to]);
    if (!pairs.has(key)) pairs.set(key, { from, to, kind, staged });
  }
  for (const [attacker, defender] of Object.entries(asRecord(combat.atk))) {
    if (typeof defender === "string") add(attacker, defender, "attack");
  }
  for (const [attacker, blockers] of Object.entries(asRecord(combat.blk))) {
    for (const blocker of references(blockers)) add(blocker, attacker, "block");
  }
  for (const [attacker, defender] of Object.entries(attackDraft)) add(attacker, defender, "attack", true);
  for (const [blocker, attackers] of Object.entries(asRecord(blockDraft))) {
    for (const attacker of references(attackers)) add(blocker, attacker, "block", true);
  }
  const links = [...pairs.values()];
  if (!replaceBlocked) return links;
  const blocked = new Set(Object.keys(asRecord(combat.blk)));
  for (const link of links) if (link.kind === "block") blocked.add(link.to);
  return links.filter(link => link.kind !== "attack" || !blocked.has(link.from));
}

export function combatKeywords(
  card: JsonValue | undefined,
  definitions: ProjectedView["definitions"],
  unblockable = false,
): string[] {
  const data = asRecord(card);
  const definition = definitions[String(data.cid ?? "")];
  const effective = Object.hasOwn(data, "o");
  const keywords = asList(effective ? data.k : data.k ?? definition?.k).map((item) => String(item).toLowerCase());
  return [
    ...(keywords.includes("flying") ? ["Flying"] : []),
    ...(keywords.includes("reach") ? ["Reach"] : []),
    ...(unblockable ? ["Unblockable"] : []),
  ];
}

export { isEliminatedSeat } from "./table/session/tablePort";

export function arrowEndpoints(players: readonly (readonly [string, JsonValue])[], stack: readonly JsonValue[]) {
  const seats = new Map<string, string>();
  const battlefield = new Set<string>();
  for (const [seat, player] of players) {
    seats.set(seat, seat);
    const zones = asRecord(player);
    for (const zone of ["bf", "cmd", "hand", "gy", "ex", "known_top"]) {
      for (const card of asList(zones[zone])) {
        const ref = asRecord(card).id;
        if (typeof ref !== "string") continue;
        seats.set(ref, seat);
        if (zone === "bf") battlefield.add(ref);
      }
    }
  }
  for (const item of stack) {
    const row = asRecord(item);
    const seat = tableSeat(row.ctl);
    if (typeof row.id === "string" && seat) seats.set(row.id, seat);
  }
  return { seats, battlefield };
}
