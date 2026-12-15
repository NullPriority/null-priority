import { asList, asRecord, cardName } from "./CardSurface";
import { activeFields, initialChoices, targetGroups, visibleTargetMaximum } from "./choices";
import type { JsonValue, LegalAction } from "./generated/protocol";
import type { ProjectedView } from "./protocol";

type VisibleRow = Record<string, JsonValue>;
type Protection = { key: string; reason: string };

function visibleText(view: ProjectedView, row: VisibleRow): string {
  if (row.n === "?") return "";
  const definition = typeof row.cid === "string" ? view.definitions[row.cid] : undefined;
  return String(row.o ?? definition?.o ?? "").toLowerCase();
}

function types(view: ProjectedView, row: VisibleRow) {
  const definition = typeof row.cid === "string" ? view.definitions[row.cid] : undefined;
  return String(row.t ?? definition?.t ?? "").toLowerCase().split("—", 1)[0].split(/\s+/);
}

function offeredTargets(action: LegalAction): Set<JsonValue> {
  if (!action.form) return new Set();
  const choices = initialChoices(action.form);
  return new Set(activeFields(action.form, choices).flatMap((field) => field.control === "targets"
    ? targetGroups(field, choices).flatMap((group) => visibleTargetMaximum(group) > 0 ? asList(group.legal_refs) : []) : []));
}

function responseText(view: ProjectedView, action: LegalAction, visible: Map<string, VisibleRow>) {
  if (action.action === "activate") return action.mana_ability === true ? "" : String(action.label ?? "").toLowerCase();
  return action.action === "cast" ? visibleText(view, visible.get(String(action.card)) ?? {}) : "";
}

function isThreatened(view: ProjectedView, permanent: VisibleRow, rule: string, targets: JsonValue[]) {
  const targeted = targets.includes(permanent.id);
  if (targeted && /\bdestroy (?:up to [a-z0-9]+ )?target\b/.test(rule)) return true;
  const sweep = /\bdestroy all (?:other )?(nonland )?(creature|artifact|enchantment|land|planeswalker|battle|permanent)s\b/.exec(rule);
  const cardTypes = types(view, permanent);
  if (sweep && !/^ you control\b/.test(rule.slice(sweep.index + sweep[0].length))
      && (!sweep[1] || !cardTypes.includes("land"))
      && (sweep[2] === "permanent" || cardTypes.includes(sweep[2]))) return true;
  const burn = /\bdeals ([0-9]+) damage to (?:any target|target creature)\b/.exec(rule);
  return Boolean(targeted && burn && cardTypes.includes("creature")
    && typeof permanent.q === "number" && Number(burn[1]) + Number(permanent.dmg ?? 0) >= permanent.q);
}

function protects(view: ProjectedView, action: LegalAction, rule: string, legalTargets: Set<JsonValue>, permanent: VisibleRow,
  threat: VisibleRow, isTargeted: boolean): boolean {
  if (!rule) return false;
  const ref = String(permanent.id);
  if (/\bcounter target\b/.test(rule) && legalTargets.has(threat.id)) return true;

  const grantsProtection = /\b(?:gains?|have|has) [^.]*\bindestructible\b/.test(rule)
    || (isTargeted && /\b(?:gains?|have|has) [^.]*\b(?:hexproof|shroud)\b/.test(rule));
  // Target legality already accounts for ownership, control and type restrictions.
  // A move to a library can save the same permanent as a return to hand.
  const movesToSafety = /\b(?:put|return|shuffle) (?:up to [a-z0-9]+ )?target [^.]* (?:to|on|into) (?:the (?:top or bottom|top|bottom) of )?(?:your|its owner's|their owners'?) (?:hand|library|libraries)\b/.test(rule);
  const savesObject = grantsProtection || movesToSafety || /\bregenerate target\b|\bphases? out\b/.test(rule);
  if (savesObject && legalTargets.has(ref)) return true;
  if (action.source === ref && (grantsProtection || /\bregenerate this\b|\bthis [^.]* phases out\b/.test(rule))) return true;

  const group = /\b(creatures|permanents|artifacts|enchantments|lands) you control (?:gain|have) (?:[a-z, ]*\b)?indestructible\b/.exec(rule);
  return Boolean(group && (group[1] === "permanents" || types(view, permanent).includes(group[1].slice(0, -1))));
}

function unrelatedResponse(threat: string, response: string): boolean {
  if (/\b(?:destroy target|deals? \d+ damage to (?:any target|target))\b/.test(response)) return true;
  if (/\bexile target\b/.test(response) && !/\breturn\b/.test(response)) return true;
  if (/\b(?:hexproof|shroud|protection|phases? out)\b/.test(response)) return false;
  if (/\bexile\b/.test(threat) && /\b(?:indestructible|regenerate)\b/.test(response)) return true;
  return /\b(?:destroy|exile)\b/.test(threat) && /(?:\+\d+\/\+\d+|[+-]\d+\/[+-]?\d+ counters?)/.test(response);
}

export function possiblePermanentProtection(view: ProjectedView, seat: string, threat: VisibleRow,
  actions: LegalAction[]): Protection | undefined {
  if (typeof threat.ctl !== "string" || threat.ctl === seat || !threat.id) return;
  // Use only projected text of spells and the exact displayed body of an ability.
  // Hidden faces and unknown or conditional effects are never simulated here.
  const rule = threat.kind === "activated_ability" || threat.kind === "triggered_ability"
    ? String(threat.label ?? "").toLowerCase() : visibleText(view, threat);
  const targets = asList(threat.targets);
  if (!targets.length && !/\bdestroy all\b/.test(rule)) return;
  const player = asRecord(asRecord(view.state.players)[seat]);
  const permanents = asList(player.bf).map(asRecord).filter((permanent) =>
    typeof permanent.id === "string" && (targets.includes(permanent.id) || isThreatened(view, permanent, rule, targets)));
  if (!permanents.length) return;
  const visible = new Map<string, VisibleRow>();
  for (const zone of ["hand", "bf", "cmd", "ex", "gy", "known_top"]) {
    for (const card of asList(player[zone]).map(asRecord)) {
      if (typeof card.id === "string") visible.set(card.id, card);
    }
  }
  const responses = actions
    .filter(action => action.action === "cast" || action.action === "activate" && action.mana_ability !== true)
    .map(action => ({ action, rule: responseText(view, action, visible), legalTargets: offeredTargets(action) }));
  const key = JSON.stringify([threat.id, targets]);
  const saved = permanents.find(permanent => isThreatened(view, permanent, rule, targets)
    && responses.some(response => protects(view, response.action, response.rule, response.legalTargets,
      permanent, threat, targets.includes(permanent.id))));
  if (saved) return { key, reason: "Possible response to protect " + cardName(saved) };

  // The offered target groups are authoritative even when a mode or effect
  // has unfamiliar wording. Do not promise a save from a target match alone.
  const shared = permanents.find(permanent => targets.includes(permanent.id)
    && responses.some(response => response.legalTargets.has(threat.id)
      || response.legalTargets.has(permanent.id) && !unrelatedResponse(rule, response.rule)));
  if (shared) return { key, reason: "Can respond for " + cardName(shared) };
}
