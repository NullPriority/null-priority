import type { DecisionPacket } from "../../generated/protocol";

export const DISPLAY_TEXT_PROTOCOL = "commander.display-text.v1";
const textPath = "/display_v1/text";
const displayPath = "/display_v1";

function isLegacyRulesPath(path: string): boolean {
  if (!path.endsWith("/o")) return false;
  const parts = path.split("/");
  return parts.length === 6 && parts[1] === "players" && parts[3] === "bf";
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === "object" && !Array.isArray(value);
}

// Restore the freshly parsed frame before any state hash or consumer can see it.
export function restoreProjectionText(packet: DecisionPacket, texts: unknown): DecisionPacket {
  if (texts === undefined) return packet;
  if (!Array.isArray(texts) || !texts.length || !texts.every(text => typeof text === "string")) {
    throw new Error("Invalid projection text table");
  }

  const table: string[] = texts;

  function restoreText<T>(value: T): T | string {
    if (!isRecord(value) || !Object.hasOwn(value, "text_ref")) return value;
    const index = value.text_ref;
    if (Object.keys(value).length !== 1 || typeof index !== "number" || !Number.isSafeInteger(index)
      || index < 0 || index >= table.length) {
      throw new Error("Invalid projection text reference");
    }
    return table[index];
  }

  function restoreDisplay(value: unknown) {
    if (isRecord(value) && value.text_mode === "override" && Object.hasOwn(value, "text")) {
      value.text = restoreText(value.text);
    }
  }

  function restoreState(value: unknown) {
    if (Array.isArray(value)) {
      for (const child of value) restoreState(child);
    } else if (isRecord(value)) {
      for (const [key, child] of Object.entries(value)) {
        if (key === "display_v1") restoreDisplay(child);
        else if (key === "o" && typeof value.id === "string" && !value.fd && value.n !== "?") {
          value.o = restoreText(child);
        } else restoreState(child);
      }
    }
  }

  if (packet.mode === "full") restoreState(packet.state);
  else {
    for (const change of packet.patch ?? []) {
      if (change.op === "remove") continue;
      if (change.path.endsWith(textPath) || isLegacyRulesPath(change.path)) change.value = restoreText(change.value);
      else if (change.path.endsWith(displayPath)) restoreDisplay(change.value);
      else restoreState(change.value);
    }
  }
  return packet;
}
