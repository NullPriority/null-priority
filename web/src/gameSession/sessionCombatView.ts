import type { JsonValue } from "../generated/protocol.ts";
import type { ProjectedView } from "../protocol.ts";
import { asList, asRecord } from "../CardSurface.tsx";
import { tableSeat } from "../SeatLabel.tsx";
import { targetZones } from "../TargetArrowLayer.tsx";
import { arrowEndpoints, combatLinks, type CombatAim } from "../combatPresentation.ts";
import { companionLinks } from "../CompanionLinks.tsx";
import type { TableObjectSelection } from "../PublicActionDraft.tsx";
import type {
  SessionBattlefieldAttacks,
  SessionBlockDraft,
  SessionEnteringAttackers,
  SessionInspectables,
  SessionInspectionOwner,
  SessionMeridianCombat,
} from "./types.ts";

const noCombatPriorityRefs: ReadonlySet<string> = new Set();

export function countOpponentTargets(publicSelection: TableObjectSelection | null, seat: string, player: JsonValue) {
  if (!publicSelection) return 0;
  const board = asRecord(player);
  const refs = [seat, ...["bf", "cmd", "gy", "ex", "known_top"].flatMap((zone) =>
    asList(board[zone]).map((card) => String(asRecord(card).id ?? "")))];
  return refs.filter((ref) => publicSelection.refs.includes(ref)).length;
}

export function deriveCombatAndDetachedState({
  view,
  orderedPlayers,
  stack,
  opponents,
  detached,
  isSpectator,
  tabletop,
  turnStep,
  combat,
  battlefieldAttacks,
  meridianCombat,
  entering,
  blockDraft,
  draftSource,
  ownSeat,
  draftTargets,
  detachedTraceStackId,
  detachedStackFocus,
  detachedInspectionRef,
  inspection,
  inspectables,
}: {
  view: ProjectedView;
  orderedPlayers: readonly (readonly [string, JsonValue])[];
  stack: readonly JsonValue[];
  opponents: readonly (readonly [string, JsonValue])[];
  detached: ReadonlySet<string>;
  isSpectator: boolean;
  tabletop: boolean;
  turnStep: unknown;
  combat: Record<string, JsonValue>;
  battlefieldAttacks: SessionBattlefieldAttacks;
  meridianCombat: SessionMeridianCombat | SessionEnteringAttackers;
  entering: SessionEnteringAttackers;
  blockDraft: SessionBlockDraft | undefined;
  draftSource: string;
  ownSeat: string;
  draftTargets: string[];
  detachedTraceStackId: string;
  detachedStackFocus: string;
  detachedInspectionRef: string;
  inspection: SessionInspectionOwner;
  inspectables: SessionInspectables | undefined;
}) {
  const { seats: arrowSeats, battlefield: combatObjects } = arrowEndpoints(orderedPlayers, stack);
  const stagedBlocks = !isSpectator && view.decision?.kind === "combat.blockers" && blockDraft?.decision === view.decision.id
    ? blockDraft.blocks : undefined;
  const showingAssignment = !tabletop || view.decision?.kind === "combat.damage" ||
    (turnStep !== "combat_damage" && turnStep !== "end_combat");
  const combatArrows = !showingAssignment ? [] : combatLinks(combat, battlefieldAttacks?.staged, meridianCombat?.blocks ?? stagedBlocks, tabletop)
    .filter(({ from, to }) => combatObjects.has(from) && (combatObjects.has(to) || tableSeat(to)));
  if (entering) combatArrows.push(...entering.links);
  const links = tabletop && detached.size && !isSpectator
    ? companionLinks(detached, arrowSeats, combatArrows, draftSource ? ownSeat || "" : "", draftTargets) : [];
  const attackAim: CombatAim | undefined = meridianCombat?.aim ?? (battlefieldAttacks?.enabled && battlefieldAttacks.source ? {
    source: battlefieldAttacks.source, sources: battlefieldAttacks.pending,
    destinations: battlefieldAttacks.targets.filter(battlefieldAttacks.canChooseTarget),
  } : undefined);
  const combatPriorityRefs = combatArrows.length || attackAim
    ? new Set([...combatArrows.flatMap(({ from, to }) => [from, to]), ...(attackAim ? attackAim.sources ?? [attackAim.source] : [])])
    : noCombatPriorityRefs;
  const zones = targetZones(view);
  const detachedTraceItem = stack.find((item) => asRecord(item).id === detachedTraceStackId);
  const detachedStack = asRecord(detachedTraceItem
    ?? stack.find((item) => asRecord(item).id === detachedStackFocus) ?? stack[0]);
  const detachedTraceOrigin = asRecord(asRecord(asRecord(detachedTraceItem).trace).source).ref;
  const detachedTargets = asList(detachedStack.targets).map(String);
  const detachedCards = opponents.filter(([seat]) => detached.has(seat)).flatMap(([, player]) => {
    const projected = asRecord(player);
    return [...asList(projected.bf), ...asList(projected.cmd)];
  });
  const detachedInspection = tabletop
    ? inspection.companionCard ?? inspectables?.companion.get(detachedInspectionRef)?.card ?? null
    : [...detachedCards, ...stack].find((card) => asRecord(card).id === detachedInspectionRef) ?? null;

  return {
    arrowSeats,
    combatArrows,
    links,
    attackAim,
    combatPriorityRefs,
    zones,
    detachedStack,
    detachedTraceOrigin,
    detachedTargets,
    detachedInspection,
  };
}
