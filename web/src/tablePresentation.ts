import type { HandZoneOffer } from "./handZoneOffers.ts";
import type { PublicGameEvent } from "./api";
import type { Decision, JsonValue, LegalAction } from "./generated/protocol";
import { nativeMandatorySelection, nativeOrderedTableSeats } from "./nativeBrowserRules.ts";

export function actionTone(action: LegalAction): string {
  const value = `${action.id} ${action.action} ${action.kind ?? ""}`.toLowerCase();
  if (value.includes("pass") || value.includes("decline") || value.includes("cancel")) return "quiet";
  if (value.includes("concede")) return "danger";
  return "primary";
}

const actionNames: Record<string, string> = {
  activate: "Activate ability", attack: "Declare attackers", block: "Declare blockers",
  bottom: "Put cards on the bottom", cast: "Cast spell", choose: "Make a choice",
  concede: "Concede game", discard: "Discard cards", keep: "Keep this hand",
  mulligan: "Take a mulligan", order: "Confirm order", pass: "Pass priority",
  play_land: "Play land", undo_mana: "Undo mana activation",
};

const manaColors: Record<string, string> = {
  W: "white", U: "blue", B: "black", R: "red", G: "green", C: "colorless",
};

type CardTransferVerb = "drew" | "milled";

function publicCardTransfer(
  event: Pick<PublicGameEvent, "code" | "summary">,
): { seat: string; verb: CardTransferVerb; count: number } | undefined {
  const verb = event.code === "card.draw" ? "drew" : event.code === "card.mill" ? "milled" : undefined;
  if (!verb) return undefined;
  const match = /^([ABCD]) (drew|milled) (\d+) card\(s\)\.$/.exec(event.summary);
  if (match?.[2] !== verb) return undefined;
  return { seat: match[1], verb, count: Number(match[3]) };
}

function cardTransferText(verb: CardTransferVerb, count: number): string {
  return `${verb} ${count} ${count === 1 ? "card" : "cards"}`;
}

export function projectedKeywords(value: JsonValue | undefined): string[] {
  if (!Array.isArray(value)) return [];
  return [...new Set(value.flatMap((entry) =>
    typeof entry === "string" && entry.trim() ? [entry.trim()] : [],
  ))];
}

export function battlefieldStackShape(row: Readonly<Record<string, JsonValue>>): string {
  const keywords = [...new Set(projectedKeywords(row.k).map((keyword) => keyword.toLowerCase()))].sort();
  return JSON.stringify([
    row.cid, row.face, row.t, row.n, row.p, row.q, row.ctl, row.owner, row.o, row.colors, keywords,
  ]);
}

export function orderedTableSeats(seats: readonly string[], ownSeat: string): string[] {
  const native = nativeOrderedTableSeats(seats, ownSeat);
  if (native !== undefined) return native;
  const ordered = [...seats].sort();
  const own = ordered.indexOf(ownSeat);
  return own < 0 ? ordered : [...ordered.slice(own + 1), ...ordered.slice(0, own + 1)];
}

export function summarizeTableActivity(events: readonly PublicGameEvent[], ownSeat: string) {
  const ownCounts = new Map<CardTransferVerb, number>();
  let latestPublic: PublicGameEvent | undefined;
  for (const event of events) {
    if (!["card.draw", "card.mill", "stack.cast", "land.play", "combat.damage", "player.eliminated"].includes(event.code)) continue;
    const transfer = publicCardTransfer(event);
    if (transfer?.seat === ownSeat && transfer.count > 0) {
      ownCounts.set(transfer.verb, (ownCounts.get(transfer.verb) ?? 0) + transfer.count);
    } else {
      latestPublic = event;
    }
  }
  const transfers = [...ownCounts].map(([verb, count]) => cardTransferText(verb, count));
  return {
    ownText: transfers.length ? `You ${transfers.join(" and ")}.` : "",
    drew: ownCounts.has("drew"),
    milled: ownCounts.has("milled"),
    latestPublic,
  };
}

function hideInternalRefs(summary: string): string {
  return summary.replace(/\b(?:[ABCDST]|DT)\d+(?=[\s:.,!?]|$):?\s*/g, "").replace(/\.\.+$/g, ".");
}

export function visibleObjectLabel(label: string, resolve: (ref: string) => string | undefined): string {
  return label.replace(/\b(?:[ABCDST]|DT)\d+\b/g, (ref) => {
    const name = resolve(ref);
    return name && name !== ref && name !== "Unavailable object" && name !== "?" ? name : "an unavailable card";
  });
}

export function publicEventSummary(
  event: Pick<PublicGameEvent, "code" | "summary">,
  cardLabel?: (ref: string) => string | undefined,
): string {
  if (event.code === "replacement.apply") {
    const change = /^(.*?)\s*replaced the zone change for\s*(.*?)\.?$/i.exec(event.summary.trim());
    if (change) {
      const visibleName = (ref: string) => {
        const name = ref && cardLabel?.(ref)?.trim();
        return name && name !== ref && name !== "?" && name !== "Unavailable object" ? name : undefined;
      };
      const source = visibleName(change[1]);
      const card = visibleName(change[2]);
      return `${source ?? "A replacement effect"} changed where ${card ?? "the card"} moved.`;
    }
  }
  if (event.code === "step.begin") {
    const step = /^(\d+):(\w+)\/(\w+)\.$/.exec(event.summary);
    if (!step) return "The turn advanced.";
    const label = exactStepLabel({ phase: step[2], step: step[3], firstStrikeStep: false, combatDamageStep: 0 });
    return `Turn ${step[1]} · ${label}`;
  }
  if (event.code === "stack.cast" && event.summary) return event.summary.replace(/^[ABCD] cast S\d+ /, "Cast ");
  const transfer = publicCardTransfer(event);
  if (transfer) return `Seat ${transfer.seat} ${cardTransferText(transfer.verb, transfer.count)}.`;
  if (event.code === "land.play" && event.summary) return event.summary.replace(/^[ABCD] played [ABCD]\d+ /, "Played ");
  if (event.code === "mana.ability") {
    const activation = /^[ABCD] activated (\S+) \S+ for mana\.$/.exec(event.summary);
    if (activation) {
      const source = cardLabel?.(activation[1]);
      return source ? `Activated ${source} for mana.` : "Activated a mana ability.";
    }
  }
  if (event.code === "mana.produce") {
    const tap = /^[ABCD] tapped (\S+) for \{(.*)\}\.$/.exec(event.summary);
    if (tap) {
      const [, ref, pool] = tap;
      const source = cardLabel?.(ref) || "a mana source";
      const produced = [...pool.matchAll(/'([WUBRGC])': (\d+)/g)].map(([, color, amount]) => `${amount} ${manaColors[color]}`);
      return `Tapped ${source} for ${produced.length ? produced.join(" and ") + " " : ""}mana.`;
    }
  }
  if (event.code === "mana.undo") {
    const undo = /^[ABCD] undid (\S+)'s mana activation\.$/.exec(event.summary);
    if (undo) {
      const source = cardLabel?.(undo[1]);
      return source ? `Undid mana from ${source}.` : "Undid a mana activation.";
    }
  }
  const legacyCopy = /^\S+ created (\d+) (storm|gravestorm) copy\/copies\.$/.exec(event.summary);
  if (legacyCopy && event.code === `stack.${legacyCopy[2]}.copy`) {
    const [, count, ability] = legacyCopy;
    return `Created ${count} ${count === "1" ? "copy" : "copies"} with ${ability}.`;
  }
  return hideInternalRefs(event.summary || "Game event recorded.");
}

// Canonical mode IDs retain their printed ordinal even when some choices
// are unavailable. Never index by the filtered list or mix distinct abilities.
export function modeEffects(oracle: unknown): Record<string, string> {
  if (typeof oracle !== "string") return {};
  const lines = oracle.trim().split(/\r?\n| \/ /).map(line => line.trim()).filter(Boolean);
  // Display the printed effect once for repeated price-bound occurrences.
  // This affects labels only. Amounts and IDs always come from the form.
  const bullet = /^(?:•|(?:\{P\})+\s*—)\s*/;
  const first = lines.findIndex(line => bullet.test(line));
  if (first < 0) return {};
  const bullets = lines.slice(first);
  const end = bullets.findIndex(line => !bullet.test(line));
  if (end >= 0 && bullets.slice(end).some(line => bullet.test(line))) return {};
  return Object.fromEntries(bullets.slice(0, end < 0 ? undefined : end)
    .map((line, index) => [`mode_${index + 1}`, line.replace(bullet, "").trim()]));
}

export function modeLabel(mode: JsonValue, index: number): string {
  if (typeof mode !== "string" || !mode.trim() || /^[a-f\d-]{20,}$/i.test(mode)) return `Mode ${index + 1}`;
  const repeat = /^mode_(\d+)_repeat_(\d+)$/.exec(mode);
  if (repeat) return "Mode " + repeat[1] + " · use " + repeat[2];
  const text = mode.replace(/[_-]/g, " ").replace(/^mode(\d+)/i, "mode $1").trim();
  return text ? text[0].toUpperCase() + text.slice(1) : `Mode ${index + 1}`;
}

export function openingActionLabel(action: LegalAction, decision?: Decision | null) {
  const redraw = decision?.ctx.if_mulligan;
  if (redraw && typeof redraw === "object" && !Array.isArray(redraw) && typeof redraw.draw === "number"
    && typeof redraw.bottom === "number") {
    if (action.action === "mulligan") return redraw.bottom === 0 ? "Free mulligan"
      : "Mulligan to " + (redraw.resulting_hand_size ?? redraw.draw - redraw.bottom);
    const current = decision?.ctx.bottom_on_keep;
    if (action.action === "keep" && typeof current === "number" && current > 0) return "Keep " + (redraw.draw - current);
  }
  return actionTitle(action);
}

export function actionTitle(action: LegalAction): string {
  if (action.action === "choose" && typeof action.player === "string" &&
      /^[ABCD]$/.test(action.player) && action.id === "nominate:" + action.player) {
    return "Nominate Seat " + action.player;
  }
  const label = action.label?.trim();
  const printedPrice = action.action === "cast" && typeof action.cost === "string" && action.cost
    ? ` — ${action.cost}` : "";
  if (label && printedPrice && label.endsWith(printedPrice)) return label.slice(0, -printedPrice.length);
  return label && ![action.id, action.kind, action.action].includes(label)
    ? label : actionNames[action.action] ?? "Make a choice";
}

export function isCardDropAction(action: LegalAction): boolean {
  return action.action === "play_land" || action.action === "cast"
    || (action.action === "activate" && action.from === "hand");
}

export function decisionHeading(decision: Pick<Decision, "kind" | "ctx">): string {
  if (decision.kind === "priority") return "Your priority";
  if (decision.ctx.operation === "offer_draw" && decision.ctx.presentation
      && Array.isArray(decision.ctx.previous_choices)) return "Public offer";
  if (typeof decision.ctx.prompt === "string" && decision.ctx.prompt.trim()) return decision.ctx.prompt;
  switch (decision.kind) {
    case "mulligan":
    case "mulligan.declare": return "Keep this hand?";
    case "mulligan.bottom": return "Choose cards to put on the bottom";
    case "cleanup.discard": return "Discard to your hand size";
    case "state.legend": return "Choose the permanent to keep";
    case "battle.enter_protector":
    case "state.battle_protector": return "Choose a battle protector";
    case "trigger.order": return "Order your triggers";
    case "combat.damage": return "Assign combat damage";
    case "semantic.target": return "Choose targets";
    default: return "Make a choice";
  }
}

export function decisionDetail(decision: Pick<Decision, "kind" | "ctx">): string {
  const count = typeof decision.ctx.count === "number" ? decision.ctx.count : 0;
  switch (decision.kind) {
    case "mulligan.declare": {
      const redraw = decision.ctx.if_mulligan;
      if (!redraw || typeof redraw !== "object" || Array.isArray(redraw) || typeof redraw.draw !== "number") return "";
      if (decision.ctx.bottom_on_keep === redraw.draw) return "Keep and put all cards on the bottom.";
      if (!redraw.bottom) return `Draw ${redraw.draw} new cards for free.`;
      return typeof decision.ctx.bottom_on_keep === "number"
        ? `Redraw ${redraw.draw}. Put ${redraw.bottom} on the bottom if you keep the new hand.`
        : `Draw ${redraw.draw} new cards, then put ${redraw.bottom} on the bottom.`;
    }
    case "mulligan.bottom": return `Put ${count} ${count === 1 ? "card" : "cards"} from your hand on the bottom of your library.`;
    case "cleanup.discard": return `Discard ${count} ${count === 1 ? "card" : "cards"} to reach your maximum hand size.`;
    case "state.legend": return "Keep one of the matching legendary permanents. Put the others into their owners’ graveyards.";
    case "battle.enter_protector":
    case "state.battle_protector":
      return typeof decision.ctx.instruction === "string" && decision.ctx.instruction.trim()
        ? decision.ctx.instruction : "Choose an eligible player to protect this battle.";
    case "trigger.order": {
      const triggers = Array.isArray(decision.ctx.triggers) ? decision.ctx.triggers.length : 0;
      const direction = typeof decision.ctx.instruction === "string" ? decision.ctx.instruction.trim() : "";
      const instruction = direction || "Choose the order in which the abilities go on the stack.";
      return triggers ? `${triggers} triggered ${triggers === 1 ? "ability" : "abilities"}. ${instruction}` : instruction;
    }
    default: return "";
  }
}

export function isMandatorySelection(kind: string): boolean {
  return nativeMandatorySelection(kind)
    ?? ["mulligan.bottom", "cleanup.discard", "state.legend", "trigger.order", "combat.damage"].includes(kind);
}

export function canMinimizeChoice(decision: Decision | null | undefined): boolean {
  return Boolean(decision && (isMandatorySelection(decision.kind)
    || ["scry", "surveil"].includes(String(decision.ctx.operation ?? ""))));
}

function manaRequirementSymbols(requirements: JsonValue | undefined, snow = 0): string {
  const mana = (requirements ?? {}) as Record<string, JsonValue>;
  const generic = Number(mana.GENERIC ?? 0);
  return (generic > 0 ? `{${generic}}` : "")
    + [..."WUBRGC"].map((color) => `{${color}}`.repeat(Number(mana[color] ?? 0))).join("")
    + "{S}".repeat(snow);
}

export function manaCostOptionLabels(action: LegalAction): Record<string, string> {
  const options = action.cost_options;
  if (!Array.isArray(options)) return {};
  return Object.fromEntries(options.flatMap((raw) => {
    const option = raw as Record<string, JsonValue>;
    if (typeof option.id !== "string" || !(option.kind === "hybrid"
      || option.id.startsWith("hybrid-") || option.id.startsWith("printed-phyrexian-"))) return [];
    const mana = manaRequirementSymbols(option.requirements, Number(option.snow ?? 0));
    const life = Number(option.additional_life ?? 0);
    const parts = [mana, life > 0 ? `${life} life` : ""].filter(Boolean);
    const variable = (option.choice_schema as Record<string, JsonValue> | undefined)?.x;
    return [[option.id, `${variable ? "Choose X · " : ""}Pay ${parts.join(" and ") || "no mana"}`]];
  }));
}

function counterPayment(value: JsonValue, verb: "Remove" | "Put"): string {
  if (!value || typeof value !== "object" || Array.isArray(value)) return "";
  if (value.schema_version === 2 && value.counter_name === null && (value.amount === 1 || value.amount === 2))
    return value.amount === 1 ? "Remove a counter" : "Remove 2 counters";
  const count = verb === "Put" && value.schema_version === 1 && value.recipient_scope === "source" ? 1
    : value.schema_version === 3 && value.amount === 0 ? "X" : value.amount;
  if ((!count || (count !== "X" && typeof count !== "number")) || typeof value.counter_name !== "string") return "";
  return `${verb} ${count} ${value.counter_name} counter${count === 1 ? "" : "s"}${verb === "Put" ? " on this card" : ""}`;
}

export function paymentPrompt(action: LegalAction, label: string, count: number) {
  const price = (action.cost_summary ?? {}) as Record<string, JsonValue>;
  const raw = Array.isArray(price.choose_cost) ? price.choose_cost[0] : undefined;
  const choice = raw && typeof raw === "object" && !Array.isArray(raw) ? raw : {};
  const query = choice.q && typeof choice.q === "object" && !Array.isArray(choice.q) ? choice.q : {};
  const required = Array.isArray(query.types_all) && query.types_all.length ? query.types_all : query.types_any;
  const exact = !choice.predicate_union && Array.isArray(required) && required.length === 1 ? required[0] : "";
  const kind = /\b(creature|artifact|enchantment|planeswalker|land|permanent|token|battle|instant|sorcery|card)s?\b/i.exec(String(choice.t || exact || label))?.[1]?.toLowerCase();
  const outside = choice.z ? choice.z !== "battlefield" : /^(Discard\b|Exile from your (?:hand|graveyard))/.test(label);
  const noun = kind && kind !== "card" ? kind + (outside ? " card" : "")
    : !outside && (choice.z === "battlefield" || /^(Sacrifice|Tap)\b/.test(label)) ? "permanent" : "card";
  const another = choice.other || (query.exclude_ref && query.exclude_ref === action.source);
  const article = another ? "another" : /^[aeiou]/.test(noun) ? "an" : "a";
  const plural = noun + (count === 1 ? "" : "s");
  const amount = count === 1 ? `${article} ${noun}` : `${count} ${another ? "other " : ""}${plural}`;
  const payment = /^(Sacrifice|Discard|Tap|Exile|Return)(?:$| (?:from |to owner's hand))/.test(label)
    ? label.replace(/^\w+/, verb => verb + " " + amount) : label;
  return { payment, prompt: `Choose ${count} ${plural}` };
}

// Only the server's explicit attachment payment identifies a granting object.
// The engine appends its public name and reference to the effect label.
export function activationText(action: LegalAction, name?: string) {
  const label = actionTitle(action);
  const prefix = name && name + " — ";
  const effect = prefix && label.startsWith(prefix) ? label.slice(prefix.length) : label;
  const price = (action.cost_summary ?? {}) as Record<string, JsonValue>;
  const grant = price.granting_attachment;
  if (grant && typeof grant === "object" && !Array.isArray(grant)
    && typeof grant.kind === "string" && typeof grant.card === "string") {
    const verb = grant.kind.charAt(0).toUpperCase() + grant.kind.slice(1);
    const start = effect.lastIndexOf(" — " + verb + " ");
    const suffix = " (" + grant.card + ")";
    if (start >= 0 && effect.endsWith(suffix)) {
      return { effect: effect.slice(0, start), attachment: effect.slice(start + 3, -suffix.length) };
    }
    return { effect, attachment: verb + " the granting attachment" };
  }
  return { effect, attachment: "" };
}

// Activation prices are scoped to exact, grouped target assignments on the
// action. A cast instead gets its price clauses from its chosen form variant.
export function activationTargetQuote(action: LegalAction, groups: Record<string, JsonValue>, modes: JsonValue[], option?: JsonValue) {
  const costs = action.target_costs as JsonValue | undefined;
  if (!costs || typeof costs !== "object" || Array.isArray(costs) || !Array.isArray(costs.prices)) return;
  const same = (a: JsonValue, b: JsonValue) => {
    if (!Array.isArray(a) || !Array.isArray(b) || a.length !== b.length) return false;
    const sorted = [...b].sort();
    return [...a].sort().every((ref, i) => ref === sorted[i]);
  };
  const quotes = new Set<string>();
  for (const row of costs.prices) {
    if (!row || typeof row !== "object" || Array.isArray(row) || !same(row.modes ?? [], modes)) continue;
    if (row.cost_option !== undefined && row.cost_option !== option) continue;
    const targets = row.targets;
    if (!targets || typeof targets !== "object" || Array.isArray(targets)) continue;
    const keys = new Set([...Object.keys(groups), ...Object.keys(targets)]);
    if (![...keys].every(key => same(groups[key] ?? [], targets[key] ?? [])) || typeof row.label !== "string") continue;
    quotes.add([row.label, row.life_payment ? `${row.life_payment} life` : "",
      row.snow_payment ? `${row.snow_payment} snow mana` : ""].filter(Boolean).join(", "));
  }
  // A sparse witness set or multiple reduction orders cannot supply one exact quote.
  return quotes.size === 1 ? [...quotes][0] : undefined;
}

export function activationCosts(action: LegalAction, includeCardChoice = true, quote?: string): string[] {
  const price = (action.cost_summary ?? {}) as Record<string, JsonValue>;
  const loyalty = typeof price.loyalty === "number" ? price.loyalty : null;
  const x = typeof price.announced_x_symbols === "number" ? Math.min(20, Math.max(0, price.announced_x_symbols)) : 0;
  const symbols = action.target_costs && !quote ? "Mana varies by target"
    : "{X}".repeat(x) + (quote?.replace(/^Pay (?=\{)/, "") || manaRequirementSymbols(price.m));
  const selectedCost = action.form?.fields.find((field) => field.name === "cost_cards");
  const options = action.form?.variants?.options;
  const choices = Array.isArray(options) ? options.map((option) =>
    String((option as Record<string, JsonValue>).label ?? "")) : [];
  return [
    symbols || choices.join(" / "),
    price.tap ? "Tap this card" : "",
    price.exert_source ? "Exert this card" : "",
    activationText(action).attachment,
    price.sac_self ? "Sacrifice this card" : "",
    price.discard_self ? "Discard this card" : "",
    price.exile_self ? "Exile this card" : "",
    price.life ? `Pay ${price.life} life` : "",
    price.announced_energy_reanimation ? "Pay X energy" : price.energy ? `Pay ${price.energy} energy` : "",
    price.discard_hand ? "Discard your hand" : "",
    price.loyalty_x ? "−X loyalty" : loyalty === null ? "" : `${loyalty > 0 ? "+" : loyalty < 0 ? "−" : ""}${Math.abs(loyalty)} loyalty`,
    price.random_discard ? `Discard ${price.random_discard} ${price.random_discard === 1 ? "card" : "cards"} at random` : "",
    counterPayment(price.remove_source_counter, "Remove"),
    counterPayment(price.place_source_counter, "Put"),
    price.return_self_to_hand ? "Return this card to hand" : "",
    price.bottom_library_self ? "Put this card on the bottom of your library" : "",
    price.exile_library_top ? "Exile the top card of your library" : "",
    price.mill_library ? `Mill ${price.mill_library}` : "",
    includeCardChoice && selectedCost?.label ? paymentPrompt(action, String(selectedCost.label), Number(selectedCost.maximum ?? 1)).payment : "",
  ].filter(Boolean);
}

export function activationCostLabel(action: LegalAction): string {
  return activationCosts(action).join(" · ");
}

export function needsActivationConfirmation(action: LegalAction): boolean {
  if (action.action !== "activate" || action.form) return false;
  const price = action.cost_summary as Record<string, JsonValue> | undefined;
  return Boolean(price?.sac_self || price?.discard_self || price?.exile_self
    || price?.life || price?.energy || price?.random_discard);
}

export function commanderCardCost(printed: string, tax: number): string {
  if (!printed || !tax) return printed;
  const generic = /^\{(\d+)\}/.exec(printed);
  return generic ? `{${Number(generic[1]) + tax}}${printed.slice(generic[0].length)}` : `{${tax}}${printed}`;
}

export function cardActionCost(actions: readonly LegalAction[]): string {
  if (actions.length > 1) return "Choose an action";
  const action = actions[0];
  if (!action) return "";
  if (Array.isArray(action.cost_options) && action.cost_options.length > 1) return "Choose a cost";
  if (action.action === "activate") return activationCostLabel(action);
  if (action.action !== "cast" || !Array.isArray(action.cost_options)) return "";
  const cost = action.cost_options[0] as Record<string, JsonValue> | undefined;
  if (!cost?.requirements) return "";
  if (cost.target_costs) return "Cost depends on targets";
  const options = action.form?.variants?.options;
  const variant = Array.isArray(options) ? (options as Record<string, JsonValue>[]).find((row) => row.value === cost.id) : undefined;
  const variantFields = Array.isArray(variant?.fields) ? variant.fields as Record<string, JsonValue>[] : [];
  const fields = [...(action.form?.fields ?? []), ...variantFields];
  const mana = (fields.some((field) => field.name === "x") ? "{X}" : "")
    + manaRequirementSymbols(cost.requirements, Number(cost.snow ?? 0));
  return [
    mana || "{0}",
    cost.additional_life ? `Pay ${cost.additional_life} life` : "",
    ...fields.filter((field) => field.name === "cost_cards" && field.required && typeof field.label === "string")
      .map((field) => String(field.label)),
  ].filter(Boolean).join(" · ");
}

export function isRoutineCast(action: LegalAction): boolean {
  if (action.action !== "cast" || !action.form || action.form.fields.length > 0) return false;
  const variants = action.form.variants?.options;
  if (!Array.isArray(variants) || variants.length !== 1) return false;
  const variant = variants[0] as Record<string, JsonValue>;
  const costs = action.cost_options;
  if (!Array.isArray(costs) || costs.length !== 1) return false;
  const cost = costs[0] as Record<string, JsonValue>;
  return variant.value === "normal" && Array.isArray(variant.fields) && variant.fields.length === 0
    && !cost.additional_life && !cost.snow;
}

export function choiceSubmitLabel(
  action: LegalAction, manualMana: boolean, submitting: boolean, allocation: JsonValue | undefined,
): string {
  if (submitting) return "Submitting…";
  if (action.action === "activate") return "Pay cost and activate";
  if (action.action !== "cast") return action.form?.submit_label ?? "Submit";
  const selectedPool = allocation && typeof allocation === "object" && !Array.isArray(allocation)
    && Object.keys(allocation).length > 0;
  const label = actionTitle(action);
  return manualMana || selectedPool ? label : `Auto-mana & ${label}`;
}

export const MACRO_PHASES = [
  { id: "untap", label: "Untap" },
  { id: "upkeep", label: "Upkeep" },
  { id: "draw", label: "Draw" },
  { id: "main1", label: "Main 1" },
  { id: "combat", label: "Combat" },
  { id: "main2", label: "Main 2" },
  { id: "end", label: "End" },
] as const;

export type MacroPhase = typeof MACRO_PHASES[number]["id"];

// Sequence numbers identify engine transitions, including extra turns. Never
// divide them by the pod size to infer how many turns a seat has taken.
export function personalTurnNumber(projected: unknown, turnsBegun: unknown): number | undefined {
  return [projected, turnsBegun].find((value): value is number =>
    typeof value === "number" && Number.isSafeInteger(value) && value > 0);
}

export type TurnPresentationInput = {
  turnSequence: number;
  personalTurn?: number;
  activeSeat: string;
  prioritySeat: string;
  phase: string;
  step: string;
  combatDamageStep: number;
  firstStrikeStep: boolean;
  lifecycleStatus: string;
};

export type PhaseRailEntry = {
  id: MacroPhase;
  label: string;
  state: "past" | "current" | "future";
};

export type TurnPresentation = {
  terminal: boolean;
  headline: string;
  priority: string;
  exactStep: string;
  macroPhase: MacroPhase;
  rail: PhaseRailEntry[];
};

function macroPhase(phase: string, step: string): MacroPhase {
  if (phase === "beginning") {
    if (step === "untap") return "untap";
    if (step === "upkeep") return "upkeep";
    return "draw";
  }
  if (phase === "precombat_main") return "main1";
  if (phase === "combat") return "combat";
  if (phase === "postcombat_main") return "main2";
  return "end";
}

function exactStepLabel(input: Pick<TurnPresentationInput, "phase" | "step" | "firstStrikeStep" | "combatDamageStep">): string {
  const key = `${input.phase}/${input.step}`;
  const labels: Record<string, string> = {
    "beginning/untap": "Untap",
    "beginning/upkeep": "Upkeep",
    "beginning/draw": "Draw",
    "precombat_main/main": "Main Phase 1",
    "combat/beginning_combat": "Beginning of Combat",
    "combat/declare_attackers": "Declare Attackers",
    "combat/declare_blockers": "Declare Blockers",
    "combat/end_combat": "End of Combat",
    "postcombat_main/main": "Main Phase 2",
    "ending/end_step": "End Step",
    "ending/cleanup": "Cleanup",
  };
  if (key === "combat/combat_damage") {
    return input.firstStrikeStep && input.combatDamageStep === 1 ? "First-Strike Damage" : "Combat Damage";
  }
  return labels[key] ?? "Game setup";
}

export function presentTurn(input: TurnPresentationInput): TurnPresentation {
  const terminal = ["complete", "aborted"].includes(input.lifecycleStatus);
  const opening = !terminal && input.turnSequence === 0;
  const current = macroPhase(input.phase, input.step);
  const currentIndex = opening ? -1 : MACRO_PHASES.findIndex((entry) => entry.id === current);
  const turnNumber = input.personalTurn ?? 0;
  const lastTwo = turnNumber % 100;
  const suffix = lastTwo >= 11 && lastTwo <= 13 ? "th" : ({ 1: "st", 2: "nd", 3: "rd" } as Record<number, string>)[turnNumber % 10] ?? "th";
  const liveHeadline = input.activeSeat && turnNumber > 0
    ? `Seat ${input.activeSeat}'s ${turnNumber}${suffix} turn`
    : `${input.activeSeat ? `Seat ${input.activeSeat}'s Turn · ` : ""}Turn ${input.turnSequence}`;
  const livePriority = input.prioritySeat ? `Priority: Seat ${input.prioritySeat}` : "Resolving game actions";
  const finalHeadline = input.lifecycleStatus === "aborted" ? "Game ended" : "Game complete";
  return {
    terminal,
    headline: terminal ? finalHeadline : opening ? "Choosing opening hands" : liveHeadline,
    priority: terminal ? "No live priority" : opening ? "Before the first turn" : livePriority,
    exactStep: terminal ? "Final result" : opening ? "" : exactStepLabel(input),
    macroPhase: current,
    rail: MACRO_PHASES.map((entry, index) => ({
      ...entry,
      state: index === currentIndex
        ? "current"
        : index < currentIndex
          ? "past"
          : "future",
    })),
  };
}

export type ActionWindow = {
  activeSeat: string;
  ownSeat: string;
  phase: string;
  stackDepth: number;
};

export function visibleActionLabel(
  action: LegalAction,
  window: ActionWindow,
): string {
  if (action.action === "pass" && window.stackDepth > 0) return "Resolve";
  if (
    action.action === "pass"
    && window.activeSeat === window.ownSeat
    && window.stackDepth === 0
  ) {
    if (window.phase === "precombat_main") return "Continue to combat";
    if (window.phase === "postcombat_main") return "End turn";
  }
  return actionTitle(action);
}

/** Derive all control groups from the same set of currently issued actions. */
export function groupTableActions(
  offers: readonly LegalAction[],
  labels: ReadonlyMap<string, string>,
  zoneOffers: ReadonlyMap<string, HandZoneOffer>,
  handManuallyCollapsed: boolean,
  manualMana: boolean,
) {
  const legalActions = offers.map((action) => {
    if (action.action !== "undo_mana" || typeof action.source !== "string") return action;
    const source = labels.get(action.source);
    return { ...action, label: source ? `Undo mana from ${source}` : "Undo mana" };
  });
  const cardActions = legalActions.filter((action) =>
    typeof (action.card ?? action.source) === "string",
  );
  const manaActions = legalActions.filter((action) =>
    action.action === "activate" && action.mana_ability === true,
  );
  const manaUndoActions = legalActions.filter((action) =>
    action.action === "undo_mana",
  );
  const handActionIds = new Set(handManuallyCollapsed ? [] : Array.from(zoneOffers.values())
    .filter((offer) => offer.zone !== "cmd").flatMap((offer) => offer.actions.map((action) => action.id)));
  const displayActions = legalActions.filter((action) =>
    action.action !== "concede" && !handActionIds.has(action.id) && (action.mana_ability !== true || manualMana),
  );
  const concedeAction = legalActions.find((action) => action.action === "concede");
  const optionalActivations = legalActions.filter((action) => action.action === "activate" && action.mana_ability !== true);
  return { legalActions, cardActions, manaActions, manaUndoActions, displayActions, concedeAction, optionalActivations };
}
