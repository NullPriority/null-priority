import type {
  Decision,
  DecisionPacket,
  JsonValue,
  PatchOperation,
} from "./generated/protocol";
import { initializeNativeBrowserRules, nativeProjectionPatch } from "./nativeBrowserRules.ts";

function pointerTokens(path: string): string[] {
  if (path === "") return [];
  if (!path.startsWith("/")) throw new Error(`Invalid JSON Pointer: ${path}`);
  return path
    .slice(1)
    .split("/")
    .map((token) => token.replaceAll("~1", "/").replaceAll("~0", "~"));
}

function patchAt(value: JsonValue, tokens: string[], depth: number, operation: PatchOperation): JsonValue {
  if (depth === tokens.length) {
    return operation.op === "remove" ? null : structuredClone(operation.value ?? null);
  }
  const token = tokens[depth];
  const leaf = depth === tokens.length - 1;
  if (Array.isArray(value)) {
    const index = token === "-" ? value.length : Number(token);
    const result = value.slice();
    if (!leaf) result[index] = patchAt(value[index], tokens, depth + 1, operation);
    else if (operation.op === "remove") result.splice(index, 1);
    else if (operation.op === "add") result.splice(index, 0, structuredClone(operation.value ?? null));
    else result[index] = structuredClone(operation.value ?? null);
    return result;
  }
  if (!value || typeof value !== "object") {
    throw new Error(`Patch path is not a container: ${operation.path}`);
  }
  if (leaf && operation.op === "remove") {
    const result = { ...value };
    delete result[token];
    return result;
  }
  const replacement = leaf ? structuredClone(operation.value ?? null)
    : patchAt(Object.hasOwn(value, token) ? value[token] : null, tokens, depth + 1, operation);
  return { ...value, [token]: replacement };
}

export function applyPatch(document: JsonValue, operations: PatchOperation[]): JsonValue {
  // Projected views are read-only snapshots. Keeping untouched branches lets
  // the table reuse its derived battlefield data across priority updates.
  let result = document;
  for (const operation of operations) {
    result = patchAt(result, pointerTokens(operation.path), 0, operation);
  }
  return result;
}

const canonicalBranches = new WeakMap<object, string>();

function canonical(value: JsonValue, depth = 0): string {
  if (value === null || typeof value !== "object") return JSON.stringify(value);
  const cached = canonicalBranches.get(value);
  if (cached !== undefined) return cached;

  const encoded = Array.isArray(value)
    ? "[" + value.map((child) => canonical(child, depth + 1)).join(",") + "]"
    : "{" + Object.keys(value).sort()
        .map((key) => JSON.stringify(key) + ":" + canonical(value[key], depth + 1)).join(",") + "}";
  // Only owned, deeply frozen branches enter the cache. Retain the large
  // projection sections and player rows without duplicating every leaf string.
  Object.freeze(value);
  if (depth <= 2) canonicalBranches.set(value, encoded);
  return encoded;
}

function mergeEventTail(previous: ProjectedView["events"], incoming: ProjectedView["events"]): ProjectedView["events"] {
  const rows = new Map<number | Record<string, JsonValue>, Record<string, JsonValue>>();
  for (const row of [...previous, ...incoming]) rows.set(typeof row.id === "number" ? row.id : row, row);
  return [...rows.values()].slice(-64);
}

async function sha256(value: string): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(value));
  return [...new Uint8Array(digest)]
    .map((byte) => byte.toString(16).padStart(2, "0"))
    .join("");
}

export interface ProjectedView {
  principal: string;
  state: Record<string, JsonValue>;
  viewHash: string;
  baseViewHash?: string;
  viewRevision: number;
  packetNumber: number;
  fullSnapshot?: boolean;
  timeline?: string;
  decision: Decision | null;
  definitions: Record<string, Record<string, JsonValue>>;
  events: Record<string, JsonValue>[];
  tokenArt?: Readonly<Record<string, string>>;
  receivedAt?: number;
}

type ProjectionPrincipal = Pick<ProjectedView, "principal" | "state">;

type ProjectionLifecycle = {
  seat: string | null;
  timeline_id?: string | null;
  rewind?: { status: string; timeline_id?: string | null };
};

export function projectionTimeline(lifecycle?: ProjectionLifecycle): string | undefined {
  return lifecycle?.timeline_id ?? lifecycle?.rewind?.timeline_id ?? undefined;
}

function projectionSeat(view: ProjectionPrincipal["state"] | undefined, seat: string) {
  const players = view?.players;
  if (!players || typeof players !== "object" || Array.isArray(players)) return undefined;
  const player = players[seat];
  return player && typeof player === "object" && !Array.isArray(player) ? player.in : undefined;
}

export function canFollowProjection(
  current: ProjectionPrincipal | null,
  next: { principal: string; state?: ProjectionPrincipal["state"] },
  lifecycle?: ProjectionLifecycle,
): boolean {
  if (!current || current.principal === next.principal) return true;
  if (current.principal === "spectator" && lifecycle?.seat && next.principal === `pilot:${lifecycle.seat}`
      && (lifecycle.timeline_id || lifecycle.rewind?.timeline_id || lifecycle.rewind?.status === "complete")) {
    const previous = projectionSeat(current.state, lifecycle.seat);
    const restored = projectionSeat(next.state, lifecycle.seat);
    return (previous === 0 || previous === false) && (restored === 1 || restored === true);
  }
  if (next.principal !== "spectator" || !current.principal.startsWith("pilot:")) return false;
  const seat = current.principal.slice("pilot:".length);
  const players = next.state?.players;
  if (!players || typeof players !== "object" || Array.isArray(players)) return false;
  const player = players[seat];
  return !!player && typeof player === "object" && !Array.isArray(player) && player.in === 0;
}

export async function ingestPacket(
  current: ProjectedView | null,
  packet: DecisionPacket,
  tokenArt?: Readonly<Record<string, string>>,
  lifecycle?: ProjectionLifecycle,
): Promise<ProjectedView> {
  if (packet.v !== "3.0") throw new Error(`Unsupported protocol ${packet.v}`);
  if (!canFollowProjection(current, packet.mode === "full" ? packet : { principal: packet.principal },
    packet.mode === "full" ? lifecycle : undefined)) {
    throw new Error("Projection belongs to another principal");
  }
  if (packet.pkt <= 0) throw new Error("Projection packet number must be positive");
  let state: Record<string, JsonValue>;
  const timeline = projectionTimeline(lifecycle) ?? current?.timeline;
  if (packet.mode === "full") {
    void initializeNativeBrowserRules();
    if (!packet.state) throw new Error("Full projection is missing state");
    state = structuredClone(packet.state);
  } else {
    if (current && packet.pkt <= current.packetNumber) {
      throw new Error("Projection packet is stale or duplicated");
    }
    if (!current) throw new Error("Delta arrived before a full projection");
    if (current.timeline !== timeline) throw new Error("A rewound timeline requires a full projection");
    if (packet.base !== current.viewHash) throw new Error("Delta base mismatch");
    const base = canonicalBranches.has(current.state) ? current.state : structuredClone(current.state);
    const operations = packet.patch ?? [];
    const patched = nativeProjectionPatch(base, operations);
    state = (patched === undefined ? applyPatch(base, operations) : patched) as Record<string, JsonValue>;
  }
  const actualHash = (await sha256(canonical(state))).slice(0, 20);
  if (actualHash !== packet.view) throw new Error("Projected-state hash mismatch");
  const previousDefinitions = current?.principal === packet.principal ? current.definitions : {};
  let definitions = previousDefinitions;
  for (const definition of packet.defs ?? []) {
    const id = String(definition.cid ?? "");
    if (!id) continue;
    if (definitions === previousDefinitions) definitions = { ...previousDefinitions };
    definitions[id] = definition;
  }
  return {
    principal: packet.principal,
    state,
    viewHash: packet.view,
    ...(packet.mode === "delta" && packet.base ? { baseViewHash: packet.base } : {}),
    viewRevision: packet.view_revision,
    packetNumber: packet.pkt,
    fullSnapshot: packet.mode === "full",
    timeline,
    decision: packet.decision,
    definitions,
    tokenArt,
    // A reconnect receives a full packet from a fresh per-connection cursor,
    // so its packet number restarts and its event tail replaces the previous
    // stream's baseline. Deltas continue to append in delivery order.
    events: mergeEventTail(packet.mode === "full" ? [] : current?.events ?? [], packet.events ?? []),
  };
}
