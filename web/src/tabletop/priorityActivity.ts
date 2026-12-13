import { list, record } from "../choices.ts";
import type { ProjectedView } from "../protocol";
import type { TablePreferences } from "../tablePreferences";

export type MeridianPriorityActivity = Readonly<{
  spells: readonly string[];
  creatureCasts: readonly string[];
  otherCasts: readonly string[];
  abilities: readonly string[];
  creatureTargets: readonly string[];
  attackers: readonly string[];
}>;

const emptyActivity: MeridianPriorityActivity = { spells: [], creatureCasts: [], otherCasts: [], abilities: [], creatureTargets: [], attackers: [] };

export function meridianPriorityActivity(view: ProjectedView | null): MeridianPriorityActivity {
  const seat = view?.principal.match(/^pilot:([A-D])$/)?.[1];
  if (!view || !seat) return emptyActivity;
  const spells: string[] = [], creatureCasts: string[] = [], otherCasts: string[] = [];
  const abilities: string[] = [];
  const targeted: [stackRef: string, creatureRef: string][] = [];

  for (const value of list(view.state.stack)) {
    const item = record(value);
    if (typeof item.id !== "string") continue;
    if (item.kind === "spell" || item.kind === "spell_copy") spells.push(item.id);
    if (item.kind === "activated_ability" || item.kind === "triggered_ability") abilities.push(item.id);
    if (typeof item.ctl !== "string" || item.ctl === seat) continue;
    if (item.kind === "spell" && !item.fd && !record(item.trace).copied && item.n !== "?") {
      const definition = typeof item.cid === "string" ? view.definitions?.[item.cid] : undefined;
      const type = String(item.t ?? definition?.t ?? "").split(/—|\/\//, 1)[0].trim();
      if (type) (/\bCreature\b/i.test(type) ? creatureCasts : otherCasts).push(item.id);
    }
    for (const target of list(item.targets)) {
      if (typeof target === "string") targeted.push([item.id, target]);
    }
  }

  const creatureTargets: string[] = [];
  if (targeted.length) {
    const player = record(record(view.state.players)[seat]);
    const creatures = new Set(list(player.bf).map(record).filter(card => {
      const definition = typeof card.cid === "string" ? view.definitions[card.cid] : undefined;
      const typeLine = String(card.t ?? definition?.t ?? "").split("—", 1)[0];
      return /\bCreature\b/.test(typeLine);
    }).map(card => card.id));
    for (const pair of targeted) {
      if (creatures.has(pair[1])) creatureTargets.push(JSON.stringify(pair));
    }
  }

  const turn = record(view.state.turn);
  const attackers = turn.phase === "combat" ? Object.entries(record(record(view.state.combat).atk))
    .filter(([, defender]) => defender === seat)
    .map(([attacker]) => JSON.stringify([turn.seq, turn.active, attacker])) : [];
  return { spells, creatureCasts, otherCasts, abilities, creatureTargets, attackers };
}

export function newStackStops(preferences: Pick<TablePreferences, "holdNewSpells" | "holdNewAbilities" | "holdNewStack">) {
  return {
    spells: preferences.holdNewSpells ?? preferences.holdNewStack,
    abilities: preferences.holdNewAbilities ?? preferences.holdNewStack,
  };
}

export function retainPriorityActivity(acknowledged: MeridianPriorityActivity, current: MeridianPriorityActivity): MeridianPriorityActivity {
  return {
    creatureCasts: acknowledged.creatureCasts.filter(ref => current.creatureCasts.includes(ref)),
    otherCasts: acknowledged.otherCasts.filter(ref => current.otherCasts.includes(ref)),
    spells: acknowledged.spells.filter(ref => current.spells.includes(ref)),
    abilities: acknowledged.abilities.filter(ref => current.abilities.includes(ref)),
    creatureTargets: acknowledged.creatureTargets.filter(ref => current.creatureTargets.includes(ref)),
    attackers: acknowledged.attackers.filter(ref => current.attackers.includes(ref)),
  };
}

export function meridianActivityHold(
  current: MeridianPriorityActivity, previous: MeridianPriorityActivity | undefined,
  preferences: TablePreferences, yieldingSource: boolean,
): string | undefined {
  const acknowledged = previous ?? emptyActivity;
  const changed = (kind: keyof MeridianPriorityActivity) => current[kind].some(ref => !acknowledged[kind].includes(ref));
  if (preferences.holdTargetedCreatures && changed("creatureTargets")) return "Your creature was targeted";
  if (preferences.holdOpponentAttacks && changed("attackers")) return "You are being attacked";
  const stack = newStackStops(preferences);
  if (preferences.holdCreatureCast && changed("creatureCasts")) return "Opponent cast a creature";
  if (preferences.holdOtherCast && changed("otherCasts")) return "Opponent cast a noncreature spell";
  if (!yieldingSource && stack.spells && changed("spells")) return "New spell on the stack";
  if (!yieldingSource && stack.abilities && changed("abilities")) return "New ability on the stack";
}
