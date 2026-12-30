import type { JsonValue } from "../../generated/protocol.ts";
import type { ProjectedView } from "../../protocol.ts";
import { scenario } from "../../tabletop/dev/cardMotionScenarios.ts";
import type { MotionCase } from "../../tabletop/dev/animationCases.ts";

export type Faces = Record<string, Record<string, JsonValue>>;

export function faceLookup(cards: Faces) {
  return (name: string, id: string, seat = "A") => {
    const row = cards[name];
    if (!row?.cid || row.n !== name) throw Error("Missing card in the installed catalog: " + name);
    return { ...row, id, owner: seat, ctl: seat, incarnation: 1 };
  };
}

// A constructed teaching table. Only the fictional pilot sees an open hand.
// Nothing in this view is taken from the administrator's matches or decks.
export function teachingTable(cards: Faces): ProjectedView {
  const face = faceLookup(cards);
  const definitions: Faces = {};
  const players: Faces = {};
  const roster = [
    ["A", "Sefris of the Hidden Ways", "Aarakocra Sneak", "Mulldrifter", "Plains", "Island", "Swamp"],
    ["B", "Lathril, Blade of the Elves", "Llanowar Elves", "Elvish Mystic", "Forest", "Swamp", "Forest"],
    ["C", "Emmara, Soul of the Accord", "Birds of Paradise", "Serra Angel", "Plains", "Forest", "Forest"],
    ["D", "Mishra, Eminent One", "Solemn Simulacrum", "Ornithopter", "Mountain", "Island", "Swamp"],
  ];
  for (const [seat, commander, ...board] of roster) {
    const make = (name: string, i: number) => {
      const row = face(name, seat + (100 + i), seat);
      definitions[String(cards[name].cid)] = cards[name];
      return row;
    };
    players[seat] = {
      name: "Seat " + seat, life: 40, in: 1, lib_n: 90, hand_n: 4,
      bf: board.map(make), cmd: [{ ...make(commander, 10), cmd: 1 }], gy: [], ex: [],
      ...(seat === "A" ? { hand: ["Opt", "Island", "Arcane Signet", "Swamp"].map((n,i) => make(n, i+20)) } : {}),
    };
  }
  return {
    principal: "pilot:A", viewHash: "animation-start", viewRevision: 1, packetNumber: 1, fullSnapshot: true,
    definitions, decision: null, events: [], state: {
      players, stack: [], turn: { seq: 7, number: 7, phase: "precombat_main", step: "main", active: "A", priority: "A", passes: [] },
    },
  };
}

const contexts = [
  ["trigger", "Stack", "Blossoming Sands triggers on entry"],
  ["mana", "Battlefield", "Tap an Island for blue mana"],
  ["reattach", "Battlefield", "Move Lightning Greaves to a second creature"],
  ["transform", "Battlefield", "Archangel Avacyn transforms in place"],
  ["loyalty", "Counters & stats", "Elspeth Tirel spends loyalty"],
  ["stats", "Counters & stats", "Power and toughness increase together"],
  ["energy", "Counters & stats", "A player gains two energy counters"],
  ["poison", "Counters & stats", "An opponent gains a poison counter"],
  ["double", "Combat & life", "Second strike after first-strike damage"],
  ["multiple", "Combat & life", "Two unblocked attackers hit different players"],
] as const;

export const boardCases: MotionCase[] = contexts.map(([key, group, title]) => ({
  key, title, group, id: "table/" + key, kind: "Cards", durationMs: 2500,
}));

export function boardFrames(item: MotionCase, base: ProjectedView, lookup: ReturnType<typeof faceLookup>) {
  const { before, after, player, rows, add, motion, event } = scenario(base, item.key, item.title, lookup);
  const a = rows(before, "bf"), b = rows(after, "bf");
  switch (item.key) {
    case "trigger": {
      const source = { ...lookup("Blossoming Sands", "A951"), tap: 1 };
      for (const view of [before, after]) add(view, "bf", source);
      after.state.stack = [{ ...source, id: "S951", kind: "triggered_ability",
        trace: { source: { ref: source.id, label: "Blossoming Sands" } }, label: "You gain 1 life." }];
      event("stack.trigger", motion("stack", { ref: "S951" }));
      break;
    }
    case "mana":
      b[3].tap = 1;
      player(after).mana = { U: 1 };
      event("permanent.tap", { cards: [b[3]] });
      event("mana.produce");
      break;
    case "reattach":
      add(before, "bf", { ...lookup("Lightning Greaves", "A951"), at: a[0].id });
      add(after, "bf", { ...lookup("Lightning Greaves", "A951"), at: b[1].id });
      event("permanent.attach");
      break;
    case "transform": {
      const body = { ...lookup("Archangel Avacyn // Avacyn, the Purifier", "A951"), t: "Legendary Creature — Angel" };
      add(before, "bf", { ...body, n: "Archangel Avacyn", face: 0, p: 4, q: 4 });
      add(after, "bf", { ...body, n: "Avacyn, the Purifier", face: 1, p: 6, q: 5 });
      event("permanent.transform");
      break;
    }
    case "loyalty":
      add(before, "bf", { ...lookup("Elspeth Tirel", "A951"), ctr: { loyalty: 4 } });
      add(after, "bf", { ...lookup("Elspeth Tirel", "A951"), ctr: { loyalty: 2 } });
      event("counter.remove");
      break;
    case "stats":
      b[0].p = Number(a[0].p) + 3;
      b[0].q = Number(a[0].q) + 3;
      event("effect.modify");
      break;
    case "energy":
    case "poison":
      player(after, item.key === "energy" ? "A" : "B")[item.key] = item.key === "energy" ? 2 : 1;
      event("counter.add");
      break;
    case "double":
    case "multiple": {
      const second = item.key === "double", step = second ? 2 : 1;
      const attacks = second ? ["B"] : ["B", "C"];
      const atk: Record<string,string> = {};
      const hits = attacks.map((ref, i) => {
        for (const row of [a[i], b[i]]) {
          row.tap = 1;
          row.atk = ref;
          if (second) row.k = ["Flying", "Double strike"];
        }
        atk[String(a[i].id)] = ref;
        const amount = Number(a[i].p);
        player(before, ref).life = second ? 40 - amount : 40;
        player(after, ref).life = Number(player(before, ref).life) - amount;
        return { source: {kind: "card", ref: a[i].id}, recipient: {kind: "seat", ref}, amount };
      });
      const turn = { seq: 7, phase: "combat", active: "A", priority: "A" };
      before.state.turn = { ...turn, step: second ? "combat_damage" : "declare_blockers" };
      after.state.turn = { ...turn, step: "combat_damage" };
      before.state.combat = { atk, blk: {}, damage_step: step - 1, first_strike_step: Number(second) };
      after.state.combat = { atk, blk: {}, damage_step: step, first_strike_step: 0 };
      event("combat.damage", { a: null, cards: a.slice(0, attacks.length),
        ...motion("hits", { turn: 7, step, firstStrike: false, hits }) });
      break;
    }
    default: throw Error("Unknown table case");
  }
  return [before, after] as const;
}
