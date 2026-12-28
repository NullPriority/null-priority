import { list, record } from "../../choices.ts";
import type { JsonValue } from "../../generated/protocol.ts";
import type { ProjectedView } from "../../protocol.ts";

export function printedStats(value: JsonValue | undefined, view: Pick<ProjectedView, "definitions">) {
  const row = record(value);
  if (row.fd || row.n === "?") return undefined;
  const base = list(record(record(row.display_v1).stats).base);
  // The display projection knows the actual face, including token originals.
  // Never compare an alternate face or token to a front-face definition.
  if (!base.length && !row.tok && !row.face && typeof row.cid === "string") {
    const definition = view.definitions[row.cid];
    if (definition?.p != null && definition.q != null) return String(definition.p) + "/" + String(definition.q);
  }
  if (base.length === 2 && base.every(v => typeof v === "string" || typeof v === "number")) return base.join("/");
  return undefined;
}

export const statInk = {
  neutral: "#fffaf0", up: "#76f5a6", down: "#ff8686", lethal: "#491075",
};
export const lethalWash = "#e6d4ff";

function integer(text?: string) {
  return text && /^-?\d+$/.test(text) && Number.isSafeInteger(Number(text)) ? Number(text) : undefined;
}

function tone(actual: number | undefined, base: number | undefined) {
  if (actual === undefined || base === undefined || actual === base) return "neutral";
  return actual > base ? "up" : "down";
}

// Damage affects the readout only. Never overwrite the creature's current P/T.
export function statReadout(stats: string, baseStats?: string, damage = 0, lethal = false) {
  const [power, toughness] = stats.split("/");
  const [printedP, printedT] = baseStats?.split("/") ?? [];
  const current = integer(toughness);
  const remaining = current !== undefined && damage > 0 ? Math.max(0, current - damage) : undefined;
  const zero = remaining === 0 || (lethal && current !== undefined && current <= 0);
  const left = toughness === undefined ? stats : power;
  const slash = toughness === undefined ? "" : "/";
  // A confirmed lethal hit such as deathtouch need not reduce health to zero.
  const right = lethal && !zero ? "×" : String(remaining ?? toughness ?? "");
  const powerTone = tone(integer(left), integer(printedP));
  const toughnessTone = lethal || zero ? "lethal" : tone(remaining ?? current, integer(printedT));
  return { left, slash, right, powerTone, toughnessTone, remaining, text: left + slash + right } as const;
}
