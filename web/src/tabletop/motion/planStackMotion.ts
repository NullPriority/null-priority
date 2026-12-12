import { list, record } from "../../choices.ts";
import type { JsonValue } from "../../generated/protocol.ts";
import { consecutiveMotion, type BoardMotion } from "./planCues.ts";
import { transferEndpoint, zoneShowsTransferCard, type TransferEndpoint } from "./planOutcomeMotion.ts";

type Destination = TransferEndpoint & { ref: string };
export type StackCue = {
  ref: string;
  kind: "enter" | "resolve" | "counter" | "did-not-resolve";
  source?: string;
  arrival?: Destination;
};

const entryKinds: Readonly<Record<string, string>> = {
  "stack.cast": "spell",
  "stack.activate": "activated_ability",
  "stack.trigger": "triggered_ability",
};

function stackRows(value: JsonValue | undefined) {
  const rows = new Map<string, Record<string, JsonValue>>();
  for (const item of list(value)) {
    const row = record(item);
    if (typeof row.id === "string") rows.set(row.id, row);
  }
  return rows;
}

function entryMatches(code: string, row: Record<string, JsonValue>, actor: JsonValue | undefined) {
  return typeof actor === "string" && row.ctl === actor && (code === "stack.copy"
    ? row.kind === "spell_copy" || record(row.trace).copied === true
    : row.kind === entryKinds[code]);
}

export function planStackCues(previous: BoardMotion, current: BoardMotion): StackCue[] {
  if (!consecutiveMotion(previous, current)) return [];
  const before = stackRows(previous.view.state.stack);
  const after = stackRows(current.view.state.stack);
  const seen = previous.view.events.reduce((latest, event) =>
    typeof event.id === "number" && Number.isSafeInteger(event.id) ? Math.max(latest, event.id) : latest, 0);
  const cues = new Map<string, StackCue>();
  const ambiguous = new Set<string>();
  for (const event of current.view.events) {
    const motion = record(event.motion);
    const ref = motion.ref;
    if (typeof event.id !== "number" || !Number.isSafeInteger(event.id) || event.id <= seen
      || event.pub !== true || motion.v !== 1 || motion.kind !== "stack"
      || typeof ref !== "string" || !/^S[0-9]{1,23}$/.test(ref)) continue;
    const old = before.get(ref), live = after.get(ref);
    const code = event.c;
    let cue: StackCue;
    if (!old && live && !live.fd && live.n !== "?" && typeof code === "string"
      && (Object.hasOwn(entryKinds, code) || code === "stack.copy") && entryMatches(code, live, event.a)) {
      const source = code === "stack.trigger" || code === "stack.activate"
        ? record(record(live.trace).source).ref : undefined;
      cue = { ref, kind: "enter", ...(typeof source === "string" ? { source } : {}) };
    } else if (old && !live && !old.fd && old.n !== "?" && (code === "stack.resolve" || code === "stack.counter")) {
      const kind = code === "stack.resolve" ? "resolve" : motion.did_not_resolve === true ? "did-not-resolve" : "counter";
      const arrival = record(motion.arrival);
      const endpoint = transferEndpoint(arrival);
      const card = old.kind === "spell" && typeof arrival.ref === "string" && endpoint
        && zoneShowsTransferCard(current.view.state.players, endpoint, arrival.ref)
        && !zoneShowsTransferCard(previous.view.state.players, endpoint, arrival.ref)
        ? { ...endpoint, ref: arrival.ref } : undefined;
      cue = { ref, kind, ...(card ? { arrival: card } : {}) };
    } else continue;
    if (cues.has(ref)) ambiguous.add(ref);
    cues.set(ref, cue);
  }
  return cues.size > 8 ? [] : [...cues.values()].filter(cue => !ambiguous.has(cue.ref));
}
