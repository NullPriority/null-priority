import { list, record } from "../../choices.ts";
import type { JsonValue } from "../../generated/protocol.ts";

export function visibleCardRules(
  card: Record<string, JsonValue>, definition: Record<string, JsonValue> | undefined, faceIndex = Number(card.face ?? 0),
) {
  const current = faceIndex === Number(card.face ?? 0);
  if (card.n === "?") return { printed: "", oracle: "This card’s identity is hidden.", display: {} };
  const faces = list(definition?.faces);
  const printedFace = faces.length ? record(faces[faceIndex]) : definition;
  const compact = printedFace?.o;
  const printed = String(printedFace?.o_full ?? compact ?? "");
  if (!current) return { printed, oracle: printed, display: {} };
  if (card.fd) {
    return { printed, oracle: String(card.o || "This card is face down."), display: {} };
  }
  const projected = typeof card.o_full === "string" ? card.o_full : card.o !== compact ? card.o : undefined;
  return { printed, oracle: String(projected ?? printed), display: record(card.display_v1) };
}
