import { useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError } from "../../api";
import type { EmptyPriorityHolds } from "../../tableAutomation";
import { priorityHoldKey, readPriorityPolicy, type PriorityHoldSeat, type PriorityPolicyEdit, type PriorityPolicySnapshot } from "./priorityHoldPolicy";

type Resolution = "retry" | "match" | "mine";
type Mode = "legacy" | "revisioned";
type PendingEdit = { key: string; holds: EmptyPriorityHolds; edit: PriorityPolicyEdit };
type MatchAuthority = {
  scope: string;
  mode?: Mode;
  snapshot?: PriorityPolicySnapshot;
  readAt?: number;
  appliedKey?: string;
  pending?: PendingEdit;
  conflict?: boolean;
  adopted?: boolean;
  resolutionSerial?: number;
};

function acknowledges(snapshot: PriorityPolicySnapshot, pending: PendingEdit): boolean {
  return snapshot.policy.request_id === pending.edit.request_id && snapshot.policy.revision !== pending.edit.expected_revision
    && snapshot.holds !== null && priorityHoldKey(snapshot.holds) === pending.key;
}

export function usePriorityHoldSync({
  gameId, scope, stream, required, online, seat, negotiate, holds, adopt,
}: {
  gameId: string; scope: string; stream: number; required: boolean; online: boolean;
  seat?: PriorityHoldSeat; negotiate: boolean; holds: EmptyPriorityHolds;
  adopt: (holds: EmptyPriorityHolds, keepPreservation: boolean) => boolean;
}) {
  const key = priorityHoldKey(holds);
  const request = JSON.stringify(holds);
  const [attempt, setAttempt] = useState<{ serial: number; choice?: Resolution }>({ serial: 0 });
  const desired = useMemo(() => ({ gameId, scope, stream, required, online, negotiate, seat, key, request, attempt }),
    [gameId, scope, stream, required, online, negotiate, seat, key, request, attempt]);
  const [view, setView] = useState<{
    desired: typeof desired; status: "syncing" | "applied" | "error" | "conflict"; mode?: Mode; receipt?: PriorityPolicySnapshot;
  }>();
  const authority = useRef<MatchAuthority | undefined>(undefined);
  const queue = useRef(Promise.resolve());
  const adoptCurrent = useRef(adopt);
  adoptCurrent.current = adopt;

  useEffect(() => {
    if (!desired.required || !desired.online) {
      if (authority.current?.scope === desired.scope) authority.current.readAt = undefined;
      return;
    }
    let active = true;
    queue.current = queue.current.then(async () => {
      if (!active) return;
      let match = authority.current;
      if (match?.scope !== desired.scope) match = authority.current = { scope: desired.scope };
      const current = match;
      const publish = (status: NonNullable<typeof view>["status"]) => {
        if (active) setView({ desired, status, mode: current.mode, receipt: current.snapshot });
      };
      const requested = JSON.parse(desired.request) as EmptyPriorityHolds;
      const allowNegotiation = desired.negotiate && desired.seat !== undefined;
      const action = desired.attempt.choice;
      const resolving = current.conflict && desired.attempt.serial !== current.resolutionSerial
        && (action === "match" || action === "mine");
      try {
        if (!allowNegotiation) current.mode = "legacy";
        if (current.conflict && !resolving) { publish("conflict"); return; }
        if (resolving) current.resolutionSerial = desired.attempt.serial;
        if (current.mode !== "legacy" && desired.seat !== undefined && (
          current.readAt !== desired.stream || resolving || current.pending && current.pending.key !== desired.key
        )) {
          const first = current.mode === undefined;
          const previous = current.snapshot;
          const seat = desired.seat;
          let snapshot: PriorityPolicySnapshot | undefined;
          try {
            snapshot = readPriorityPolicy(await api.readPriorityPolicy(desired.gameId), seat);
          } catch (error) {
            if (first && error instanceof ApiError && (error.status === 404 || error.status === 405)) {
              current.mode = "legacy";
              current.readAt = desired.stream;
            } else throw error;
          }
          if (snapshot) {
            const ownAcknowledged = current.pending && acknowledges(snapshot, current.pending);
            const changed = previous !== undefined && previous.policy.revision !== snapshot.policy.revision;
            const dirty = !ownAcknowledged && (Boolean(current.pending)
              || current.appliedKey !== undefined && current.appliedKey !== desired.key);
            current.mode = "revisioned";
            current.snapshot = snapshot;
            current.readAt = desired.stream;
            if (!active) {
              current.readAt = undefined;
              return;
            }
            if (ownAcknowledged) {
              current.appliedKey = current.pending?.key;
              current.pending = undefined;
            } else if (changed && dirty && !resolving) {
              current.conflict = true;
              publish("conflict");
              return;
            }
            if (resolving || !current.adopted || changed && !dirty && !ownAcknowledged) {
              current.adopted = true;
              current.appliedKey = snapshot.holds ? priorityHoldKey(snapshot.holds) : undefined;
              current.pending = undefined;
              current.conflict = false;
              if (action !== "mine" || !resolving) {
                // A new game starts empty. Only a policy actually saved in
                // this match can restore its stops on reconnect.
                const effective = snapshot.holds;
                if (effective && adoptCurrent.current(effective, effective.preserve_empty && !requested.preserve_empty)) {
                  publish("syncing");
                  return;
                }
              }
            }
            if (snapshot.holds && priorityHoldKey(snapshot.holds) === desired.key) current.appliedKey = desired.key;
            else if (changed) current.appliedKey = undefined;
          }
        }
        if (!active) return;
        if (current.mode === "legacy") {
          await api.priorityHolds(desired.gameId, requested);
          publish("applied");
          return;
        }
        if (!current.snapshot || desired.seat === undefined) throw new Error("Priority authority is unavailable.");
        if (current.appliedKey === desired.key && !current.pending) {
          publish("applied");
          return;
        }
        const pending = current.pending?.key === desired.key ? current.pending : {
          key: desired.key, holds: requested, edit: {
            version: 1 as const, expected_revision: current.snapshot.policy.revision, request_id: crypto.randomUUID().replaceAll("-", ""),
          },
        };
        current.pending = pending;
        const receipt = readPriorityPolicy(await api.applyPriorityPolicy(desired.gameId, pending.holds, pending.edit), desired.seat);
        if (!acknowledges(receipt, pending)) throw new Error("The match returned a different priority settings acknowledgement.");
        current.snapshot = receipt;
        current.appliedKey = pending.key;
        current.pending = undefined;
        publish("applied");
      } catch (error) {
        if (current.mode === "revisioned" && error instanceof ApiError && error.status === 409) {
          current.conflict = true;
          current.readAt = undefined;
          publish("conflict");
        } else publish("error");
      }
    });
    return () => { active = false; };
  }, [desired]);

  const status = view?.desired === desired ? view.status : "syncing";
  const selected = view?.desired.scope === scope ? view : undefined;
  const requestResolution = (choice: Resolution) => setAttempt(current => ({ serial: current.serial + 1, choice }));
  return {
    required,
    synced: !required || status === "applied",
    error: required && status === "error",
    conflict: required && status === "conflict",
    receipt: status === "applied" && selected?.mode === "revisioned" ? selected.receipt?.policy : undefined,
    negotiated: negotiate && selected?.mode === "revisioned",
    discovering: required && negotiate && selected?.mode === undefined && status === "syncing",
    retry: () => requestResolution("retry"),
    useMatchStops: () => requestResolution("match"),
    applyMyStops: () => requestResolution("mine"),
  };
}
