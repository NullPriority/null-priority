import { asList, asRecord, cardName } from "./CardSurface";
import { activeFields, initialChoices, targetGroups } from "./choices";
import type { JsonValue, LegalAction } from "./generated/protocol";
import type { ProjectedView } from "./protocol";

type VisibleRow = Record<string, JsonValue>;
type Protection = { key: string; name: string };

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
    ? targetGroups(field, choices).flatMap((group) => asList(group.legal_refs)) : []));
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
  const savesObject = grantsProtection || /\bregenerate target\b|\bphases? out\b|\breturn target [^.]* to (?:its|their) owner's? hand\b/.test(rule);
  if (savesObject && legalTargets.has(ref)) return true;
  if (action.source === ref && (grantsProtection || /\bregenerate this\b|\bthis [^.]* phases out\b/.test(rule))) return true;

  const group = /\b(creatures|permanents|artifacts|enchantments|lands) you control (?:gain|have) (?:[a-z, ]*\b)?indestructible\b/.exec(rule);
  return Boolean(group && (group[1] === "permanents" || types(view, permanent).includes(group[1].slice(0, -1))));
}

export function possiblePermanentProtection(view: ProjectedView, seat: string, threat: VisibleRow,
  actions: LegalAction[]): Protection | undefined {
  if (threat.ctl === seat || !threat.id) return;
  // Use only projected text of spells and the exact displayed body of an ability.
  // Hidden faces and unknown or conditional effects are never simulated here.
  const rule = threat.kind === "activated_ability" || threat.kind === "triggered_ability"
    ? String(threat.label ?? "").toLowerCase() : visibleText(view, threat);
  if (!rule || !/\bdestroy\b|\bdeals [0-9]+ damage\b/.test(rule)) return;
  const player = asRecord(asRecord(view.state.players)[seat]);
  const targets = asList(threat.targets);
  const permanents = asList(player.bf).map(asRecord).filter((permanent) =>
    typeof permanent.id === "string" && isThreatened(view, permanent, rule, targets));
  if (!permanents.length) return;
  const visible = new Map<string, VisibleRow>();
  for (const zone of ["hand", "bf", "cmd", "ex", "gy", "known_top"]) {
    for (const card of asList(player[zone]).map(asRecord)) {
      if (typeof card.id === "string") visible.set(card.id, card);
    }
  }
  const responses = actions.flatMap((action) => {
    const rule = responseText(view, action, visible);
    return /\bcounter target\b|\bindestructible\b|\bhexproof\b|\bshroud\b|\bregenerate\b|\bphases? out\b|\breturn target\b/.test(rule)
      ? [{ action, rule, legalTargets: offeredTargets(action) }] : [];
  });
  const saved = permanents.find((permanent) => responses.some(({ action, rule, legalTargets }) =>
    protects(view, action, rule, legalTargets, permanent, threat, targets.includes(permanent.id))));
  if (saved) return { key: JSON.stringify([threat.id, targets]), name: cardName(saved) };
}
