import { list, record } from "../../choices.ts";
import type { JsonValue } from "../../generated/protocol.ts";
import type { ProjectedView } from "../../protocol.ts";

export type BoardMotion = { view: ProjectedView; scope: string };
type MotionCursor = {
  scope: string;
  view: Pick<ProjectedView, "principal" | "timeline" | "packetNumber" | "viewRevision" | "viewHash">;
};

// The server can batch revisions and skip packet numbers. Only bridge
// those gaps when the decoder verified this delta against the displayed view.
export function consecutiveMotion(previous: MotionCursor, current: BoardMotion) {
  const { view } = current;
  const before = previous.view;
  const connected = view.baseViewHash === undefined
    ? view.packetNumber === before.packetNumber + 1 && view.viewRevision === before.viewRevision + 1
    : view.baseViewHash === before.viewHash;
  return previous.scope === current.scope && !view.fullSnapshot
    && before.principal === view.principal && before.timeline === view.timeline
    && view.packetNumber > before.packetNumber && view.viewRevision > before.viewRevision
    && connected;
}

export function recentPublicEvents(previous: BoardMotion, current: BoardMotion) {
  const cursor = previous.view.events.reduce((max, event) =>
    typeof event.id === "number" && Number.isSafeInteger(event.id) ? Math.max(max, event.id) : max, 0);
  const ids = new Set<number>();
  return current.view.events.filter(event => {
    if (event.pub !== true || typeof event.id !== "number" || !Number.isSafeInteger(event.id)
      || event.id <= cursor || ids.has(event.id)) return false;
    ids.add(event.id);
    return true;
  });
}

export function departedRef(event: Record<string, JsonValue>) {
  const facts = record(event.motion);
  return facts.v === 1 && facts.kind === "depart" && typeof facts.ref === "string"
    && (event.c === "zone.move" || event.c === "permanent.destroyed" ||
      (event.c === "permanent.exile" && facts.to === "ex")) ? facts.ref : undefined;
}

type Endpoint = { kind: "seat" | "card"; ref: string };
export type CombatCue = {
  key: string;
  event: number;
  step: number;
  firstStrike: boolean;
  source?: Endpoint;
  recipient: Endpoint;
  amount: number;
};

export function combatCueEntities(view: Pick<ProjectedView, "state">): ReadonlySet<string> {
  const entities = new Set<string>();
  for (const [seat, player] of Object.entries(record(view.state.players))) {
    if (/^[ABCD]$/.test(seat)) entities.add("seat:" + seat);
    for (const value of list(record(player).bf)) {
      const card = record(value);
      if (typeof card.id === "string" && !card.fd && card.n !== "?" && !card.phased_out) entities.add("card:" + card.id);
    }
  }
  return entities;
}

export function combatCueEntity(endpoint: Endpoint): string {
  return endpoint.kind + ":" + endpoint.ref;
}

function parseEndpoint(value: JsonValue | undefined): Endpoint | undefined {
  const { kind, ref } = record(value);
  return (kind === "seat" || kind === "card") && typeof ref === "string" && /^[a-zA-Z0-9_.:-]{1,64}$/.test(ref)
    ? { kind, ref } : undefined;
}

function eventCues(
  event: Record<string, JsonValue>, id: number, turn: JsonValue | undefined, entities: ReadonlySet<string>,
): CombatCue[] {
  const motion = record(event.motion);
  if (event.pub !== true || event.c !== "combat.damage" || motion.v !== 1 || motion.kind !== "hits"
    || typeof motion.turn !== "number" || !Number.isSafeInteger(motion.turn) || motion.turn < 1 || motion.turn !== turn
    || motion.step !== 1 && motion.step !== 2 || typeof motion.firstStrike !== "boolean"
    || !Array.isArray(motion.hits) || motion.hits.length > 32) return [];
  const cues: CombatCue[] = [];
  for (const [index, value] of motion.hits.entries()) {
    const { recipient, source, amount } = record(value);
    const target = parseEndpoint(recipient);
    const from = parseEndpoint(source);
    if (!target || source !== undefined && !from || typeof amount !== "number" || !Number.isSafeInteger(amount) || amount <= 0) {
      return [];
    }
    if (!entities.has(combatCueEntity(target))) continue;
    cues.push({
      key: id + "/" + index, event: id, step: motion.step, firstStrike: motion.firstStrike, recipient: target, amount,
      source: from && entities.has(combatCueEntity(from)) ? from : undefined,
    });
  }
  return cues;
}

export function planCombatCues(
  seen: number | undefined, view: Pick<ProjectedView, "state" | "events" | "fullSnapshot">,
  entities: ReadonlySet<string>,
): { seen: number; reset: boolean; cues: CombatCue[] } {
  const reset = seen === undefined || view.fullSnapshot === true;
  let latest = reset ? 0 : seen;
  let cues: CombatCue[] = [];
  const emitted = new Set<number>();
  const turn = record(view.state.turn).seq;
  for (const event of view.events) {
    const id = event.id;
    if (typeof id !== "number" || !Number.isSafeInteger(id) || id < 1) continue;
    latest = Math.max(latest ?? 0, id);
    if (reset || id <= (seen ?? 0) || emitted.has(id)) continue;
    emitted.add(id);
    cues.push(...eventCues(event, id, turn, entities));
  }
  if (cues.length > 32) cues = [];
  return { seen: latest ?? 0, reset, cues };
}
