import type { EmptyPriorityHolds, PriorityStop } from "../../tableAutomation";
import { PRIORITY_STOPS } from "../../tableAutomation";
import { isJsonRecord } from "../../jsonRecord.ts";

export type PriorityHoldSeat = "A" | "B" | "C" | "D";
export type PriorityPolicyEdit = {
  version: 1;
  expected_revision: string;
  request_id: string;
};
export type PriorityPolicyBoundary = {
  state_revision: number;
  turn_sequence: number;
  decision_id?: string;
};
export type PriorityPolicyReceipt = {
  version: 1;
  seat: PriorityHoldSeat;
  revision: string;
  request_id?: string;
  enforced_by: "match";
  scopes: ["empty_windows"];
  applies_after: PriorityPolicyBoundary;
};
export type PriorityPolicySnapshot = {
  holds: EmptyPriorityHolds | null;
  defaults?: EmptyPriorityHolds;
  policy: PriorityPolicyReceipt;
};

const seats: readonly PriorityHoldSeat[] = ["A", "B", "C", "D"];
const stopIds: ReadonlySet<string> = new Set(PRIORITY_STOPS.map(stop => stop.id));
const isId = (value: unknown): value is string => typeof value === "string" && /^[a-f0-9]{32}$/.test(value);
const isRecord = (value: unknown): value is Record<string, unknown> => isJsonRecord(value);
const isCount = (value: unknown): value is number => typeof value === "number" && Number.isSafeInteger(value) && value >= 0;

function isStopList(value: unknown, global: boolean): value is PriorityStop[] {
  return Array.isArray(value) && new Set(value).size === value.length
    && value.every(id => typeof id === "string" && stopIds.has(id) && (global || id !== "before_my_turn"));
}

function isHoldSettings(value: unknown): value is EmptyPriorityHolds {
  if (!isRecord(value) || !isStopList(value.steps, true) || typeof value.preserve_empty !== "boolean"
    || value.resume_turn_after !== undefined && (!isCount(value.resume_turn_after) || value.resume_turn_after === 0)
    || value.concede_on_return !== undefined && typeof value.concede_on_return !== "boolean") return false;
  const scoped = value.seat_steps;
  return scoped === undefined || isRecord(scoped) && Object.entries(scoped)
    .every(([seat, stops]) => seats.some(id => id === seat) && isStopList(stops, false));
}

export function readPriorityPolicy(value: unknown, seat: PriorityHoldSeat): PriorityPolicySnapshot {
  const policy = isRecord(value) ? value.policy : undefined;
  const boundary = isRecord(policy) ? policy.applies_after : undefined;
  if (!isRecord(value) || !isRecord(policy) || policy.version !== 1 || policy.seat !== seat
    || policy.enforced_by !== "match" || !isId(policy.revision)
    || policy.request_id !== undefined && !isId(policy.request_id)
    || !Array.isArray(policy.scopes) || policy.scopes.length !== 1 || policy.scopes[0] !== "empty_windows"
    || !isRecord(boundary) || !isCount(boundary.state_revision) || !isCount(boundary.turn_sequence)
    || boundary.decision_id !== undefined && typeof boundary.decision_id !== "string"
    || value.holds !== null && !isHoldSettings(value.holds)
    || value.defaults !== undefined && !isHoldSettings(value.defaults)) {
    throw new Error("The match did not acknowledge its priority settings.");
  }
  return {
    holds: value.holds as EmptyPriorityHolds | null,
    defaults: value.defaults as EmptyPriorityHolds | undefined,
    policy: {
      version: 1, seat, revision: policy.revision, request_id: policy.request_id,
      enforced_by: "match", scopes: ["empty_windows"],
      applies_after: {
        state_revision: boundary.state_revision, turn_sequence: boundary.turn_sequence, decision_id: boundary.decision_id,
      },
    },
  };
}

export function priorityHoldKey(value: EmptyPriorityHolds): string {
  const scoped = seats.flatMap(seat => {
    const stops = value.seat_steps?.[seat];
    return stops?.length ? [[seat, [...stops].sort()]] : [];
  });
  return JSON.stringify([[...value.steps].sort(), scoped, value.preserve_empty, value.resume_turn_after, value.concede_on_return === true]);
}
