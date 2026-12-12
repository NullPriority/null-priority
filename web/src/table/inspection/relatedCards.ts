import { list, record } from "../../choices.ts";
import type { JsonValue } from "../../generated/protocol";
import type { ProjectedView } from "../../protocol";
import type { attachedBattlefieldCards } from "../../PlayerBoard";
import { visibleCardRules } from "./visibleCardRules.ts";

export type RelatedCardKind = "host" | "equipment" | "aura" | "attachment" | "exile";
export type RelatedCard = Readonly<{ card: JsonValue; kind: RelatedCardKind }>;
export type RelatedCardGroup = Readonly<{ host: string; cards: readonly RelatedCard[] }>;

export function relatedCardIndex(view: ProjectedView, attachments: ReturnType<typeof attachedBattlefieldCards>) {
  const cards = new Map<string, JsonValue>();
  const exile = new Map<string, JsonValue>();
  for (const player of Object.values(record(view.state.players))) {
    for (const value of list(record(player).bf)) {
      const row = record(value);
      if (typeof row.id === "string") cards.set(row.id, value);
    }
    for (const value of list(record(player).ex)) {
      const row = record(value);
      if (typeof row.id === "string") exile.set(row.id, value);
    }
  }
  const index = new Map<string, RelatedCardGroup>();
  for (const [host, value] of cards) {
    if (attachments.hiddenFromLanes.has(host)) continue;
    const related: RelatedCard[] = [];
    const seen = new Set([host]);
    for (const attachment of attachments.byTarget.get(host) ?? []) {
      const row = record(attachment);
      if (typeof row.id !== "string" || seen.has(row.id)) continue;
      seen.add(row.id);
      const kind = exile.has(row.id) ? "exile" : attachmentKind(attachment, view);
      related.push({ card: attachment, kind });
    }
    // A face-down card can join a group only when the projected relationship names its ref.
    for (const ref of list(record(value).linked_exile)) {
      if (typeof ref !== "string" || seen.has(ref)) continue;
      const linked = exile.get(ref);
      if (!linked) continue;
      seen.add(ref);
      related.push({ card: linked, kind: "exile" });
    }
    if (!related.length) continue;
    const group: RelatedCardGroup = { host, cards: [{ card: value, kind: "host" }, ...related] };
    for (const entry of group.cards) {
      const ref = record(entry.card).id;
      if (typeof ref === "string" && !index.has(ref)) index.set(ref, group);
    }
  }
  return index;
}

function attachmentKind(value: JsonValue, view: Pick<ProjectedView, "definitions">): RelatedCardKind {
  const row = record(value);
  const definition = row.n !== "?" && !row.fd && typeof row.cid === "string" ? view.definitions[row.cid] : undefined;
  const type = String(row.t ?? definition?.t ?? "");
  return /\bEquipment\b/.test(type) ? "equipment" : /\bAura\b/.test(type) ? "aura" : "attachment";
}

export function relatedCardDetails(value: JsonValue, view: Pick<ProjectedView, "definitions">) {
  const row = record(value);
  const faceDown = Boolean(row.fd || row.n === "?");
  const known = typeof row.n === "string" && row.n !== "?" && (!faceDown || typeof row.cid === "string");
  const definition = known && typeof row.cid === "string" ? view.definitions[row.cid] : undefined;
  const face = record(list(definition?.faces)[Number(row.face ?? 0)]);
  const name = faceDown ? "Face-down card" : known ? String(row.n) : "Card";
  const rules = visibleCardRules(row, definition);
  return {
    name,
    faceDown,
    knownName: faceDown && known ? String(row.n) : undefined,
    type: String(row.t ?? (!faceDown ? face.t ?? definition?.t : "") ?? ""),
    mana: !faceDown ? String(row.m ?? face.m ?? definition?.m ?? "") : "",
    oracle: known ? (faceDown ? rules.printed : rules.oracle) : "",
    stats: row.p != null && row.q != null ? String(row.p) + "/" + String(row.q) : "",
  };
}
