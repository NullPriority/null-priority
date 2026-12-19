import { list, record } from "../../choices.ts";
import type { JsonValue } from "../../generated/protocol.ts";
import { projectedKeywords } from "../../tablePresentation.ts";
import { visibleCardRules } from "./visibleCardRules.ts";
import type { ProjectedView } from "../../protocol.ts";

export type InspectionView = Pick<ProjectedView, "definitions" | "tokenArt"> & Partial<Pick<ProjectedView, "state">>;
export type Row = Record<string, JsonValue>;
export type RuleLine = {
  text: string;
  keyword?: string;
  change?: "added" | "removed";
  reasons?: Row[];
};

const normalized = (text: string) => text.trim().toLowerCase();
export const paragraphs = (text: string) => text.split(/\r?\n| \/ /).map(line => line.trim()).filter(Boolean);
const keys = (value?: JsonValue) => new Map(projectedKeywords(value).map(text => [normalized(text), text]));

function keywordFor(text: string, names: string[]) {
  const lower = normalized(text);
  return names.find(name => lower === name || lower.startsWith(name + " (")
    || lower.startsWith(name + " {") || lower.startsWith(name + "—") || lower.startsWith(name + " ")
    && /^(ward|protection|hexproof|annihilator|toxic|crew|equip|mutate|cycling)$/.test(name));
}

// Split only whole keyword lists. Keep costs, qualifications and reminders with the ability.
function splitRules(text: string, names: string[]): RuleLine[] {
  return paragraphs(text).flatMap(line => {
    const parts = line.split(/,\s+/);
    const tokens = parts.map(text => ({ text, keyword: keywordFor(text, names) }));
    return tokens.every(token => token.keyword) ? tokens : [{ text: line, keyword: keywordFor(line, names) }];
  });
}

function reasonsFor(line: RuleLine, changes: Row[]) {
  const removed = line.change === "removed";
  const matches = changes.filter(reason => {
    if (reason.operation === "remove_all_abilities") return removed;
    if (reason.operation === "replace_text") return false;
    if (EXTERNAL_RULE_OPERATIONS.has(String(reason.operation ?? ""))) {
      const lower = normalized(line.text);
      if (typeof reason.match === "string" && reason.match.trim()) {
        return lower.includes(normalized(reason.match));
      }
      if (typeof reason.value !== "string") return false;
      const value = normalized(reason.value);
      if (value.startsWith("goaded")) return lower.includes("goad");
      if (reason.operation === "tax") return lower.includes("unless") || lower.includes("pay");
      if (value.includes("can't attack or block")) return lower.includes("can't attack or block");
      if (value.includes("can't attack")) return lower.includes("can't attack");
      if (value.includes("can't block")) return lower.includes("can't block");
      if (value.includes("must attack")) return lower.includes("attack if able") || lower.includes("attacks each combat");
      if (value.includes("must block")) return lower.includes("block if able") || lower.includes("blocks each combat");
      return lower.includes(value);
    }
    if (typeof reason.value !== "string") return false;
    const value = normalized(reason.value);
    const direction = reason.operation === "remove_ability" || reason.operation === "prohibit_ability";
    return removed === direction && (value === line.keyword || value === normalized(line.text));
  });
  if (matches.length) return matches;
  return changes.length === 1 && changes[0].operation === "replace_text" ? changes : [];
}

export const EXTERNAL_RULE_OPERATIONS = new Set(["requirement", "restriction", "tax", "prevention"]);

export function externalRuleChanges(display: Row): Row[] {
  return list(display.changes).map(record).filter(row =>
    EXTERNAL_RULE_OPERATIONS.has(String(row.operation ?? "")) && typeof row.value === "string" && row.value.trim().length > 0);
}

export function durationLabel(duration?: JsonValue): string {
  switch (duration) {
    case "until_end_of_turn": return "until end of turn";
    case "until_end_of_combat": return "until end of combat";
    case "until_next_turn": return "until next turn";
    case "until_end_of_next_turn": return "until end of next turn";
    case "until_controller_next_turn": return "until controller’s next turn";
    case "until_unattached": return "while attached";
    case "until_source_leaves_or_untaps": return "until source untaps or leaves";
    case "until_source_control_changes": return "while controlled by same player";
    case "until_used": return "until used";
    default: return "";
  }
}

export function ruleLines(display: Row, oracle: string, printed: string, keywords?: JsonValue, baseline?: JsonValue) {
  const [top, ...under] = list(display.components).map(record);
  const original = keys(top?.k ?? baseline);
  const active = keys(keywords);
  const names = [...new Set([...original.keys(), ...active.keys()])].sort((a, b) => b.length - a.length);
  const override = display.text_mode === "override" && typeof display.text === "string";
  const before = splitRules(String(top?.o ?? printed), names);
  const current = splitRules(override ? String(display.text) : String(top?.o ?? oracle), names);
  const changes = list(display.changes).map(record).filter(row =>
    !EXTERNAL_RULE_OPERATIONS.has(String(row.operation ?? "")));
  const hasBaseline = Array.isArray(baseline) || Boolean(top);
  const wiped = changes.some(row => row.operation === "remove_all_abilities");
  const additions = new Set(changes.filter(row => row.operation === "add_ability" && typeof row.value === "string")
    .map(row => normalized(String(row.value))));
  const lines: RuleLine[] = [];
  const shown = new Set<string>();
  const emit = (line: RuleLine) => {
    if (line.keyword) shown.add(line.keyword);
    if (line.change) line.reasons ??= reasonsFor(line, changes);
    lines.push(line);
  };
  const lost = (keyword: string) => hasBaseline && Array.isArray(keywords) && original.has(keyword) && !active.has(keyword);
  const gained = (keyword: string) => active.has(keyword) && !original.has(keyword) && (hasBaseline || additions.has(keyword));

  // Walk current paragraphs in order, anchoring deleted paragraphs to the next surviving line.
  const remaining = before.filter(old => !(wiped && old.keyword && active.has(old.keyword)));
  // A replacement with no surviving anchor reads in before/after order.
  if (override && !current.some(row => remaining.some(old => normalized(row.text) === normalized(old.text)))) {
    for (const old of remaining.splice(0)) emit({ ...old, change: "removed" });
  }
  for (const row of current) {
    const pos = remaining.findIndex(old => normalized(old.text) === normalized(row.text));
    if (pos >= 0) {
      if (override) {
        for (const old of remaining.splice(0, pos)) emit({ ...old, change: "removed" });
        remaining.shift();
      } else remaining.splice(pos, 1);
    }
    const change = row.keyword && lost(row.keyword) ? "removed"
      : (row.keyword && gained(row.keyword)) || (override && pos < 0 && (hasBaseline || changes.length)) ? "added" : undefined;
    emit({ ...row, change });
  }
  if (override) for (const old of remaining) emit({ ...old, change: "removed" });

  if (!wiped && !(override && !display.text)) {
    for (const part of under) {
      for (const line of splitRules(String(part.o ?? ""), names)) {
        if (line.keyword && (!active.has(line.keyword) || shown.has(line.keyword))) continue;
        emit({ ...line, change: "added", reasons: [{ operation: "mutate", source: part.n,
          component: part, value: line.text }] });
      }
    }
  }
  // Keywords supplied separately by the engine are supplemental, never a second summary.
  for (const [keyword, text] of original) {
    if (!shown.has(keyword) && lost(keyword)) emit({ text, keyword, change: "removed" });
  }
  for (const [keyword, text] of active) {
    if (shown.has(keyword)) continue;
    // A card-wide ability word or keyword action can already occur within a paragraph.
    if (!gained(keyword) && current.some(line => normalized(line.text).includes(keyword))) continue;
    emit({ text: text[0].toUpperCase() + text.slice(1), keyword, change: gained(keyword) ? "added" : undefined });
  }
  return lines;
}

// Keep the engine’s order. A keyword with a cost, qualifier or reminder stays one item.
export function ruleGroups(lines: RuleLine[]) {
  const groups: RuleLine[][] = [];
  const seen = new Set<string>();
  for (const line of lines) {
    if (!line.keyword) {
      groups.push([line]);
      continue;
    }
    const key = normalized(line.text);
    if (seen.has(key)) continue;
    seen.add(key);
    const item = { ...line, text: line.text[0].toUpperCase() + line.text.slice(1) };
    const previous = groups.at(-1);
    if (previous?.[0].keyword) previous.push(item);
    else groups.push([item]);
  }
  return groups;
}

export function faceKeywords(card: Row, definition: Row | undefined, keywords?: JsonValue) {
  const faces = list(definition?.faces);
  if (faces.length < 2 || !Array.isArray(keywords) || card.fd || card.n === "?") return keywords;
  const index = Number(card.face ?? 0);
  const faceText = faces.map(value => normalized(String(record(value).o_full ?? record(value).o ?? "")));
  const additions = list(record(card.display_v1).changes).map(record).filter(row => row.operation === "add_ability");
  // Definitions may list keywords from both sides. Never present a reverse-face-only
  // keyword on this side unless it is also independently granted on the battlefield.
  return projectedKeywords(keywords).filter(keyword => {
    const key = normalized(keyword);
    return faceText[index]?.includes(key) || !faceText.some(text => text.includes(key))
      || additions.some(row => typeof row.value === "string" && normalized(row.value) === key);
  });
}

export function battleSeats(card: Row, view: InspectionView) {
  if (card.fd || card.n === "?" || typeof card.protect !== "string" || !card.protect) return;
  const seat = typeof card.ctl === "string" ? card.ctl : Object.entries(record(view.state?.players))
    .find(([, player]) => list(record(player).bf).some(row => card.id && record(row).id === card.id))?.[0];
  return { controller: seat, protector: card.protect };
}

export function landscapePrint(card: Row, face: Row, definition: Row | undefined) {
  if (card.fd || card.n === "?") return false;
  // Use the selected printed face, including when the permanent has changed types.
  return /\bBattle\b/.test(String(face.t ?? definition?.t ?? card.t ?? "").split(" // ")[0]);
}

export function publicSource(reason: Row, view: InspectionView) {
  if (reason.operation === "mutate" && reason.component) return record(reason.component);
  if (!reason.source_ref || typeof reason.source !== "string") return;
  for (const [seat, player] of Object.entries(record(view.state?.players))) {
    for (const zone of ["bf", "gy", "ex", "cmd"]) {
      for (const value of list(record(player)[zone])) {
        const card = record(value);
        if (card.id !== reason.source_ref || card.fd || card.n === "?" || card.n !== reason.source) continue;
        const definition = typeof card.cid === "string" ? view.definitions[card.cid] : undefined;
        const { oracle, display } = visibleCardRules(card, definition);
        const face = record(list(definition?.faces)[Number(card.face ?? 0)]);
        return { ...definition, ...face, ...card, sourceSeat: seat, sourceZone: zone, o: display.text_mode === "override" ? display.text : oracle };
      }
    }
  }
}

// The effect proves its source. Emphasize only a unique literal match on that public face.
export function sourceHighlight(reason: Row, lines: string[]) {
  const signed = (n: number) => (n >= 0 ? "+" : "") + n;
  const matches = lines.filter(line => {
    const lower = normalized(line).replaceAll("−", "-");
    if (reason.origin === "replacement" && reason.mechanic === "Riot") return /^riot\b/.test(lower);
    if (reason.operation === "remove_all_abilities") return /\blos(?:e|es) all abilities\b/.test(lower);
    if (reason.operation === "set_power_toughness" && typeof reason.p === "number" && typeof reason.q === "number") {
      return lower.includes("base power and toughness "+reason.p+"/"+reason.q);
    }
    if (reason.operation === "counters" && typeof reason.counter === "string")
      return lower.includes(reason.counter.toLowerCase() + " counter") &&
        (reason.ability_kind !== "activated" || lower.includes(":")) &&
        (reason.origin !== "entry" || /\benters?\b/.test(lower));
    if (reason.operation === "modify_power_toughness" && typeof reason.p === "number" && typeof reason.q === "number") {
      const delta = signed(reason.p) + "/" + signed(reason.q);
      return lower.split(/\bgets?\s+/).slice(1).some(tail => tail.startsWith(delta) && !/^\d/.test(tail.slice(delta.length)));
    }
    if (EXTERNAL_RULE_OPERATIONS.has(String(reason.operation ?? ""))) {
      if (typeof reason.match === "string" && reason.match.trim()) {
        return lower.includes(normalized(reason.match));
      }
      if (typeof reason.value !== "string") return false;
      const value = normalized(reason.value);
      if (value.startsWith("goaded")) return lower.includes("goad");
      if (reason.operation === "tax") return lower.includes("unless") || lower.includes("pay");
      if (value.includes("can't attack or block")) return lower.includes("can't attack or block");
      if (value.includes("can't attack")) return lower.includes("can't attack");
      if (value.includes("can't block")) return lower.includes("can't block");
      if (value.includes("must attack")) return lower.includes("attack if able") || lower.includes("attacks each combat");
      if (value.includes("must block")) return lower.includes("block if able") || lower.includes("blocks each combat");
      return lower.includes(value);
    }
    if (typeof reason.value !== "string") return false;
    const value = normalized(reason.value);
    if (reason.operation === "mutate") return lower === value || lower.split(/,\s+/).includes(value);
    if (reason.operation === "add_rules_text") return lower.includes(value);
    const verb = reason.operation === "add_ability" ? /\b(?:gains?|has|have)\b/ : /\b(?:loses?|can't have)\b/;
    return lower.split(verb).slice(1).some(tail => {
      const words = tail.split(/[.;]/)[0].trim().replaceAll(",", " ");
      return (" " + words + " ").includes(" " + value + " ");
    });
  });
  return matches.length === 1 ? matches[0] : undefined;
}

// Keep the original amount for matching the granting line in the source preview.
export function statGroups(values: JsonValue[]) {
  const groups: { reason: Row; amount: string; count: number }[] = [];
  const byAbility = new Map<string, number>();
  const signed = (n: number) => n > 0 ? "+" + n : String(n);
  for (const value of values) {
    const reason = record(value);
    const { operation, source_ref, duration, p, q } = reason;
    const delta = (operation === "counters" || operation === "modify_power_toughness")
      && typeof p === "number" && typeof q === "number";
    const key = delta && source_ref ? JSON.stringify([source_ref, reason.source, operation,
      reason.seat, reason.ability_id, reason.ability_index, reason.origin, duration, p, q]) : "";
    const count = typeof reason.count === "number" && reason.count > 0 ? reason.count : 1;
    const index = key ? byAbility.get(key) : undefined;
    if (index !== undefined) {
      groups[index].count += count;
      continue;
    }
    if (key) byAbility.set(key, groups.length);
    groups.push({ reason, amount: delta ? signed(p) + "/" + signed(q) : "", count });
  }
  return groups;
}
