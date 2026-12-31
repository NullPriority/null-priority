import type { JsonValue } from "../../generated/protocol";
import type { ProjectedView } from "../../protocol";
import { printedStats } from "./statReadout.ts";
import { dungeonVisit } from "../../dungeonVisit.ts";
import type { attachedBattlefieldCards } from "../../PlayerBoard";
import type { HandZoneOffer } from "../../handZoneOffers";
import type { meridianGroupMana } from "../groupMana";
import type { RelatedCardGroup } from "../../table/inspection/relatedCards";
import { list, record } from "../../choices";
import { requiresManaPaymentChoice } from "../../tableAutomation";
import { visibleCardImageUrl } from "../../CardSurface";
import { battlefieldAbilities, effectiveCardKeywords, projectedCounters } from "../../CardConditions";
import { battlefieldStackShape } from "../../tablePresentation";
import type { BattlefieldLaneKind } from "../battlefieldLayout";
import type { SceneCard, SceneSeat, SceneZone, Zone } from "./boardLayout";

const palette: Record<string, string> = { A: "#82e5d0", B: "#93c4ff", C: "#ffb886", D: "#d6adff" };

type ActionAvailability = Readonly<{
  showCardActions: boolean;
  manualMana: boolean;
  zoneOffers: ReadonlyMap<string, HandZoneOffer>;
}>;

type SceneSelection = readonly [
  view: ProjectedView,
  displayed: readonly (readonly [string, JsonValue])[],
  pending: readonly string[],
  attachments: ReturnType<typeof attachedBattlefieldCards>,
  groups: ReadonlyMap<string, RelatedCardGroup> | undefined,
  actions: ActionAvailability,
  groupMana: ReturnType<typeof meridianGroupMana>,
];

function sameSelection(previous: SceneSelection, next: SceneSelection) {
  const [oldView, oldSeats, oldPending, oldAttachments, oldGroups, oldActions, oldMana] = previous;
  const [view, seats, pending, attachments, groups, actions, mana] = next;
  return view === oldView && attachments === oldAttachments && groups === oldGroups
    && actions.zoneOffers === oldActions.zoneOffers && actions.manualMana === oldActions.manualMana
    && actions.showCardActions === oldActions.showCardActions && mana.disabled === oldMana.disabled
    && seats.length === oldSeats.length && seats.every(([id, player], index) =>
      id === oldSeats[index][0] && player === oldSeats[index][1])
    && pending.length === oldPending.length && pending.every((ref, index) => ref === oldPending[index]);
}

// A session owns this selector. Hovering changes the inspection, while a
// new projection, visible seat, group split or action gate changes the scene.
export function createSceneSeatSelector(localAiSeats: readonly string[] = []) {
  let last: { input: SceneSelection; seats: SceneSeat[] } | undefined;
  return (...input: SceneSelection) => {
    if (last && sameSelection(last.input, input)) return last.seats;
    const [view, displayed, pending, attachments, groups, actions, groupMana] = input;
    const playable = new Set<string>();
    if (actions.showCardActions) for (const action of view.decision?.legal_actions ?? []) {
      const ref = action.card ?? action.source;
      if (typeof ref === "string" && (actions.manualMana || action.mana_ability !== true || requiresManaPaymentChoice(action))) playable.add(ref);
    }
    const canPlay = (ref: string) => {
      if (!actions.showCardActions) return false;
      const offer = actions.zoneOffers.get(ref);
      return offer ? offer.actions.length > 0 : playable.has(ref);
    };
    const seats = selectSceneSeats(view, displayed, pending, attachments, groups, canPlay, groupMana.signature, localAiSeats);
    last = { input, seats };
    return seats;
  };
}

export function sceneCommanderDamage(value: JsonValue | undefined) {
  return list(value).map((value, index) => {
    const damage = record(value);
    return { ref: String(damage.cid ?? index), name: String(damage.n ?? "Commander"),
      seat: String(damage.owner ?? ""), amount: Number(damage.amount ?? 0) };
  }).filter(damage => damage.amount > 0);
}

function selectSceneSeats(
  view: ProjectedView, displayed: readonly (readonly [string, JsonValue])[], pending: readonly string[],
  attachments: ReturnType<typeof attachedBattlefieldCards>, groups: ReadonlyMap<string, RelatedCardGroup> | undefined,
  canPlay: (ref: string) => boolean = () => false,
  manaSignature: (ref: string) => string = () => "",
  localAiSeats: readonly string[] = [],
): SceneSeat[] {
  const turn = record(view.state.turn);
  const individual = new Set(pending);
  // A Siege is defended across the table. Only move its visible placement.
  // Never rewrite the controller, the offered actions or the card's identity.
  // Identical blockers must have distinct anchors throughout damage assignment.
  const damageRefs = new Set<JsonValue>();
  for (const action of view.decision?.legal_actions ?? []) {
    if (action.action !== "assign_damage") continue;
    for (const field of action.form?.fields ?? []) {
      for (const [source, data] of Object.entries(record(record(field.combat).damage_sources))) {
        damageRefs.add(source);
        for (const target of list(record(data).targets)) damageRefs.add(target);
      }
    }
  }
  const fields=new Map(displayed.map(([seat])=>[seat,[] as JsonValue[]]));
  for(const [seat,data] of displayed)for(const card of list(record(data).bf)){
    const row=record(card);
    const protector=!row.fd && typeof row.protect==="string" && fields.has(row.protect)?row.protect:seat;
    fields.get(protector)!.push(card);
  }
  return displayed.map(([id, value]) => {
    const row = record(value);
    const counters = record(row.counters);
    const playerCounters = Object.entries({ ...counters, poison: row.poison ?? counters.poison, energy: row.energy ?? counters.energy })
      .flatMap(([kind, amount]) => typeof amount === "number" && Number.isSafeInteger(amount) && amount > 0
        ? [{ kind, amount }] : []);
    const lanes: Record<BattlefieldLaneKind, SceneCard[]> = { creatures: [], support: [], planeswalkers: [], lands: [] };
    for (const card of fields.get(id) ?? []) {
      const raw = record(card);
      const visible = sceneCard(card);
      if (!visible || attachments.hiddenFromLanes.has(visible.id)) continue;
      const group = groups?.get(visible.id);
      const related = (group?.host === visible.id ? group.cards.slice(1) : []).flatMap(value => {
        const child = sceneCard(value.card);
        if (!child) return [];
        const placement = value.kind === "exile" ? "under" : "side";
        return [{ card: child, placement } as const];
      });
      const definition = typeof raw.cid === "string" ? view.definitions[raw.cid] : undefined;
      const type = String(raw.t ?? (!visible.faceDown ? definition?.t : "") ?? "").split(" — ")[0];
      const lane = /\bPlaneswalker\b/.test(type) ? "planeswalkers" : /\bCreature\b/.test(type) ? "creatures"
        : /\bLand\b/.test(type) ? "lands" : "support";
      const mana = list(definition?.produced_mana).filter((part): part is string => typeof part === "string");
      const manaKey = manaSignature(visible.id);
      const groupable = !damageRefs.has(visible.id) && !related.length && !raw.at && !visible.faceDown && !raw.cmd && !raw.phased_out
        && !raw.attacking && !raw.blocking && !individual.has(visible.id);
      const exposedState = Object.entries(raw).filter(([key]) => key !== "id").sort(([a], [b]) => a.localeCompare(b));
      const badges = battlefieldAbilities(effectiveCardKeywords(raw, definition?.k), true);
      const sick = raw.summoning_sick === 1 && !visible.faceDown && !raw.phased_out;
      lanes[lane].push({
        ...visible,
        landscape: !visible.faceDown && (typeof raw.protect==="string" || /\bBattle\b/.test(type)),
        summoningSick: sick,
        abilities: badges,
        related,
        stackKey: groupable && (raw.tok || typeof raw.cid === "string")
          ? JSON.stringify([battlefieldStackShape(raw), exposedState, visible.art, manaKey]) : undefined,
        landProfile: lane === "lands" && mana.length && groupable && !raw.ctr && !raw.dmg
          ? { mana, equivalence: JSON.stringify([battlefieldStackShape(raw), exposedState, visible.art, manaKey]) } : undefined,
      });
    }
    const command = list(row.cmd);
    const exile = list(row.ex);
    const graveyard = list(row.gy);
    const top = list(row.known_top);
    const zones: Record<Zone, SceneZone> = {
      ex: { count: Number(row.ex_n ?? exile.length), representative: sceneCard(exile.find(card => !record(card).fd) ?? exile[0]),
        playable: zoneHasAction(exile) },
      cmd: {
        count: command.length, representative: sceneCard(command[0]), partner: sceneCard(command[1]),
        taxes: command.slice(0, 2).map(card => Number(record(card).cmd_tax ?? 0)),
        playable: zoneHasAction(command),
      },
      lib: { count: Number(row.lib_n ?? 0), representative: sceneCard(top[0]), playable: zoneHasAction(top) },
      gy: { count: Number(row.gy_n ?? graveyard.length), representative: sceneCard(graveyard.at(-1)), playable: zoneHasAction(graveyard) },
    };
    return {
      id, name: localAiSeats.includes(id) ? "Local AI " + id : typeof row.name === "string" ? row.name : "Seat " + id,
      life: Number(row.life ?? 0), hand: Number(row.hand_n ?? 0), accent: palette[id] ?? "#edc88b",
      // Deliberately separate the visible subset from the anonymous count.
      knownHandCount: list(row.known_hand).length || undefined,
      playerCounters,
      mana: Object.fromEntries(
        Object.entries(record(row.mana)).flatMap(([color, amt]) =>
          typeof amt === "number" && Number.isSafeInteger(amt) && amt > 0 ? [[color, amt]] : []),
      ),
      manaDetail: Array.isArray(row.mana_detail)
        ? (row.mana_detail as unknown as import("../../generated/protocol").PublicManaLot[])
        : undefined,
      counterSummary: playerCounters.map(({kind, amount}) =>
        `${amount} ${kind} ${amount === 1 ? "counter" : "counters"}`).join(", "),
      active: turn.active === id, priority: turn.priority === id, lanes, zones,
      dungeon: dungeonVisit(row),
      damage: sceneCommanderDamage(row.cmd_dmg),
    };
  });

  function zoneHasAction(cards: readonly JsonValue[]) {
    return cards.some(card => {
      const ref = record(card).id;
      return typeof ref === "string" && canPlay(ref);
    });
  }

  function sceneCard(value: JsonValue | undefined): SceneCard | undefined {
    const row = record(value);
    if (typeof row.id !== "string") return undefined;
    const rawStats = row.p != null && row.q != null ? `${row.p}/${row.q}` : undefined;
    const counters = record(row.ctr);
    const loyalty = counters.loyalty;
    const defense = typeof row.protect==="string" && typeof counters.defense==="number" ? counters.defense : undefined;
    const faceDown = Boolean(row.fd || row.n === "?");
    return {
      baseStats: printedStats(value, view), token: Boolean(row.tok && !faceDown),
      id: row.id, tapped: Boolean(row.tap), faceDown, playable: canPlay(row.id),
      name: faceDown ? "Face-down card" : String(row.n ?? "Card"),
      art: visibleCardImageUrl(value, "png", view, 976),
      // A failed variant should not strand an entire token pile without art.
      fallbackArt: visibleCardImageUrl(value, "normal", row.tok ? {} : view), stats: rawStats,
      defense,
      loyalty: typeof loyalty === "number" ? loyalty : undefined,
      counters: projectedCounters(counters).filter(([name]) => name !== "loyalty" && (name!=="defense" || defense===undefined))
        .sort(([left], [right]) => left.localeCompare(right)),
      damage: typeof row.dmg === "number" && Number.isInteger(row.dmg) && row.dmg > 0 ? row.dmg : undefined,
    };
  }
}
