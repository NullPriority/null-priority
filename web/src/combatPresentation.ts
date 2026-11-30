import { asList, asRecord } from "./CardSurface";
import type { JsonValue } from "./generated/protocol";
import type { ProjectedView } from "./protocol";

export type CombatLink = { from: string; to: string; kind: "attack" | "block"; staged?: boolean };
export type CombatAim = { source: string; destinations: readonly string[] };

function references(value: JsonValue | undefined): string[] {
  const rows = Array.isArray(value) ? value : [value];
  return rows.filter((item): item is string => typeof item === "string" && item !== "");
}

export function combatLinks(
  projectedCombat: JsonValue | undefined,
  attackDraft: Record<string, string> = {},
  blockDraft?: JsonValue,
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
  return [...pairs.values()];
}

export function combatKeywords(card: JsonValue | undefined, definitions: ProjectedView["definitions"]): string[] {
  const data = asRecord(card);
  const definition = definitions[String(data.cid ?? "")];
  const effective = Object.hasOwn(data, "o");
  const keywords = asList(effective ? data.k : data.k ?? definition?.k).map((item) => String(item).toLowerCase());
  const text = String(effective ? data.o ?? "" : definition?.o ?? "");
  const name = String(data.n ?? definition?.n ?? "").toLowerCase();
  const self = new Set([name, "this creature", "this permanent"]);
  const unblockable = text.split(/\n| \/ |(?<=\.)\s+/).some((line) => {
    const match = /^(.+?) can['’]t be blocked\.$/i.exec(line.trim());
    return Boolean(match && self.has(match[1].toLowerCase()));
  });
  return [
    ...(keywords.includes("flying") ? ["Flying"] : []),
    ...(keywords.includes("unblockable") || unblockable ? ["Unblockable"] : []),
  ];
}

export function isEliminatedSeat(player: JsonValue | undefined): boolean {
  const inGame = asRecord(player).in;
  return inGame === 0 || inGame === false;
}
