import { battleSeats, faceKeywords, landscapePrint, paragraphs, publicSource, ruleGroups, ruleLines, sourceHighlight } from "../src/table/inspection/ruleChanges.ts";
import assert from "node:assert/strict";
import test from "node:test";
import { activityAction, activityRowSummary, activityTurns } from "../src/activityPresentation.ts";
import { deckSubmissionNotice } from "../src/deckSubmissionNotice.ts";
import type { LegalAction } from "../src/generated/protocol.ts";
import { modeEffects, activationCosts, activationTargetQuote, activationText } from "../src/tablePresentation.ts";

import { paymentPrompt, actionTitle, activationCostLabel, battlefieldStackShape, cardActionCost, projectedKeywords, decisionDetail, isMandatorySelection, needsActivationConfirmation, orderedTableSeats, personalTurnNumber, manaCostOptionLabels, presentTurn, publicEventSummary, summarizeTableActivity, visibleActionLabel, visibleObjectLabel } from "../src/tablePresentation.ts";

const pass = { id: "pass", action: "pass", label: "Pass priority" };

test("activation quotes match both target group and mode and only replace the mana component", () => {
  const offer: LegalAction = {
    id: "paid", source: "A1", action: "activate", cost_summary: {
      tap: 1, m: { GENERIC: 1 }, life: 2, choose_cost: [{ z: "battlefield", q: { types_any: ["creature"], exclude_ref: "A1" } }],
    },
    form: { v: 1, submit_label: "Activate", fields: [{ name: "cost_cards", label: "Sacrifice", maximum: 1 }] },
    target_costs: { prices: [
      { targets: { to: ["A2"], from: ["A3"] }, modes: ["move"], label: "Pay {1}" },
      { targets: { to: ["A3"], from: ["A2"] }, modes: ["move"], label: "Pay {3}{B}" },
    ] },
  };
  const selected = { from: ["A2"], to: ["A3"] };
  assert.equal(activationTargetQuote(offer, selected, []), undefined);
  assert.equal(activationCosts(offer)[0], "Mana varies by target");
  assert.equal(activationTargetQuote(offer, { from: ["A2"] }, ["move"]), undefined);
  const quote = activationTargetQuote(offer, selected, ["move"]);
  assert.equal(quote, "Pay {3}{B}");
  assert.deepEqual(activationCosts(offer, true, quote), ["{3}{B}", "Tap this card", "Pay 2 life", "Sacrifice another creature"]);
  const alternatives = { ...offer, target_costs: { prices: [
    { targets: selected, cost_option: "mana", label: "Pay {4}" },
    { targets: selected, cost_option: "life", label: "Pay {2}", life_payment: 2 },
  ] } };
  assert.equal(activationTargetQuote(alternatives, selected, [], "life"), "Pay {2}, 2 life");
  assert.equal(activationTargetQuote(alternatives, selected, []), undefined);
});

test("effective equip prices preserve printed costs, colored mana and independent charges", () => {
  const original = { id: "gear", action: "activate", source: "blade", ability: "ab2",
    cost_summary: { m: { GENERIC: 1 } } };
  const free = { ...original, activation_mana: { kind: "equip", printed: { GENERIC: 1 }, current: { GENERIC: 0 } } };
  assert.equal(activationCostLabel(free), "Equip {0} · Reduced from {1}");
  assert.equal(cardActionCost([free]), "Equip {0} · Reduced from {1}");
  assert.equal(activationCostLabel(original), "{1}");
  assert.deepEqual(free.cost_summary.m, { GENERIC: 1 });
  assert.equal(activationCostLabel({ ...original, cost_summary: { m: {} } }), "{0}");
  assert.equal(activationCostLabel({ ...original, cost_summary: { m: { GENERIC: 0 } } }), "{0}");
  assert.equal(activationCostLabel({ ...original, cost_summary: {} }), "");
  assert.deepEqual(activationCosts({ ...original, cost_summary: { m: { GENERIC: 2, W: 2 }, tap: 1, life: 1 },
    activation_mana: { kind: "equip", printed: { GENERIC: 2, W: 2 }, current: { W: 2 } } }),
  ["Equip {W}{W} · Reduced from {2}{W}{W}", "Tap this card", "Pay 1 life"]);
  assert.equal(activationCostLabel({ ...free, target_costs: { prices: [] } }), "Mana varies by target");
  assert.deepEqual(activationCosts(free, true, "Pay {2}"), ["{2}"]);
  assert.equal(activationCostLabel({ ...free, cost_summary: { m: {}, announced_x_symbols: 1 } }), "{X}");
  assert.equal(activationCostLabel({ ...free, equip_payment_options: [] }), "{1}");
  assert.equal(activationCostLabel({ ...free, activation_mana: { ...free.activation_mana, current: { W: -1 } } }), "{1}");
  assert.equal(activationCostLabel({ ...free, activation_mana: { kind: "equip" } }), "{1}");
  assert.equal(activationCostLabel({ ...free, activation_mana: { ...free.activation_mana, kind: "cycling" } }), "{1}");
});

test("ability price labels keep grant payments, energy X and off-board card scope", () => {
  const offer = { id: "power", source: "A1", action: "activate" };
  const attachment = { ...offer, label: "Source — Draw a card. — Unattach Gear (A2)",
    cost_summary: { granting_attachment: { kind: "unattach", card: "A2" } } };
  assert.deepEqual(activationText(attachment, "Source"), { effect: "Draw a card.", attachment: "Unattach Gear" });
  assert.equal(activationCostLabel(attachment), "Unattach Gear");
  assert.equal(activationCostLabel({ ...offer, cost_summary: { announced_energy_reanimation: true } }), "Pay X energy");
  assert.equal(activationCostLabel({ ...offer, cost_summary: { announced_x_symbols: 2, m: { R: 1 } } }), "{X}{X}{R}");
  const hand = { ...offer, cost_summary: { choose_cost: [{ z: "hand", q: { types_any: ["Creature"] } }] } };
  assert.deepEqual(paymentPrompt(hand, "Discard", 1), { payment: "Discard a creature card", prompt: "Choose 1 creature card" });
  const graveyard = { ...offer, cost_summary: { choose_cost: [{ z: "graveyard", n: 2, q: { types_any: ["creature"] } }] } };
  assert.deepEqual(paymentPrompt(graveyard, "Exile from your graveyard", 2),
    { payment: "Exile 2 creature cards from your graveyard", prompt: "Choose 2 creature cards" });
});

test("replacement summaries stay complete when the source and card refs are unavailable", () => {
  const event = { code: "replacement.apply", summary: "S15 replaced the zone change for A18." };
  assert.equal(publicEventSummary(event), "A replacement effect changed where the card moved.");
  assert.equal(publicEventSummary(event, ref => ref === "A18" ? "Walking Ballista" : undefined),
    "A replacement effect changed where Walking Ballista moved.");
  const names = new Map([["B3", "Rest in Peace"], ["DT4", "Goblin"], ["A18", "?"]]);
  const describe = (summary: string) => publicEventSummary({ ...event, summary }, ref => names.get(ref));
  assert.equal(describe("B3 replaced the zone change for DT4."), "Rest in Peace changed where Goblin moved.");
  assert.equal(describe("B3 replaced the zone change for A18."), "Rest in Peace changed where the card moved.");
  assert.equal(describe("replaced the zone change for ."), "A replacement effect changed where the card moved.");
});

test("ability costs include source counters and payments without duplicating card picks", () => {
  const offer = { id: "activate", action: "activate" };
  const sacrifice = { ...offer, cost_summary: { choose_cost: [{ z: "battlefield", t: "Creature", other: 1 }] } };
  assert.deepEqual(paymentPrompt(sacrifice, "Sacrifice", 1), { payment: "Sacrifice another creature", prompt: "Choose 1 creature" });
  const filter = { ...offer, cost_summary: { choose_cost: [{ z: "battlefield", q: { types_any: ["creature"], types_all: [] } }] } };
  assert.deepEqual(paymentPrompt(filter, "Sacrifice", 1), { payment: "Sacrifice a creature", prompt: "Choose 1 creature" });
  assert.equal(paymentPrompt(offer, "Discard a creature card", 1).prompt, "Choose 1 creature card");
  assert.equal(activationCostLabel({ ...offer, cost_summary: { loyalty_x: true } }), "−X loyalty");
  assert.equal(activationCostLabel({ ...offer, cost_summary: {
    remove_source_counter: { schema_version: 3, counter_name: "charge", amount: 0 },
  } }), "Remove X charge counters");
  assert.equal(activationCostLabel({ ...offer, cost_summary: {
    place_source_counter: { schema_version: 1, counter_name: "-1/-1", recipient_scope: "source" },
  } }), "Put 1 -1/-1 counter on this card");
  assert.equal(activationCostLabel({ ...offer, cost_summary: {
    remove_source_counter: { counter_name: "+1/+1", amount: 1 },
  } }), "Remove 1 +1/+1 counter");
  assert.equal(activationCostLabel({ ...offer, cost_summary: { tap: 1, life: 1, sac_self: 1 } }),
    "Tap this card · Sacrifice this card · Pay 1 life");
  assert.equal(activationCostLabel({ ...offer, cost_summary: {
    remove_source_counter: { counter_name: "charge", amount: 2 },
  } }), "Remove 2 charge counters");
});

test("verified deck cards get the green success message independently of the format audit", () => {
  const preflight = { trusted_only_ready: false, card_rules_ready: true };
  assert.deepEqual(deckSubmissionNotice({ preflight, format_legality: { status: "legal" } }), {
    kind: "success", message: "All cards passed rules verification.",
  });
  assert.equal(deckSubmissionNotice({
    preflight: { ...preflight, card_rules_ready: false }, format_legality: { status: "legal" },
  }).kind, "warning");
  assert.equal(deckSubmissionNotice({ preflight, format_legality: { status: "preview_override_confirmed" } }).kind, "warning");
});

test("Wurm tokens with different current abilities have separate battlefield stacks", () => {
  const wurm = { cid: "same-wurm", n: "Wurm", t: "Token Artifact Creature — Wurm", p: 3, q: 3, tok: 1 };
  const deathtouch = { ...wurm, id: "T1", k: ["Deathtouch"] };
  const lifelink = { ...wurm, id: "T2", k: ["Lifelink"] };
  assert.notEqual(battlefieldStackShape(deathtouch), battlefieldStackShape(lifelink));
  assert.notEqual(battlefieldStackShape(deathtouch), battlefieldStackShape(wurm));
  assert.equal(battlefieldStackShape(lifelink), battlefieldStackShape({ ...lifelink, id: "T3" }));
  assert.equal(
    battlefieldStackShape({ ...wurm, k: ["Deathtouch", "Lifelink"] }),
    battlefieldStackShape({ ...wurm, k: ["lifelink", "Deathtouch", "lifelink"] }),
  );
  assert.deepEqual(projectedKeywords(deathtouch.k), ["Deathtouch"]);
  assert.deepEqual(projectedKeywords(lifelink.k), ["Lifelink"]);
});

test("table seating rotates from the viewer independently of the starting player", () => {
  assert.deepEqual(orderedTableSeats(["D", "A", "B", "C"], "A"), ["B", "C", "D", "A"]);
  assert.deepEqual(orderedTableSeats(["D", "A", "B", "C"], "C"), ["D", "A", "B", "C"]);
  assert.deepEqual(orderedTableSeats(["D", "A", "B"], "B"), ["D", "A", "B"]);
  assert.deepEqual(orderedTableSeats(["D", "A", "B", "C"], ""), ["A", "B", "C", "D"]);
});

test("public events use names and counts in plain language", () => {
  assert.equal(publicEventSummary({ code: "stack.cast", summary: "B cast S5 Negate." }), "Cast Negate.");
  assert.equal(publicEventSummary({ code: "land.play", summary: "B played B19 Island." }), "Played Island.");
  assert.equal(publicEventSummary({ code: "stack.storm.copy", summary: "A created 1 storm copy/copies." }),
    "Created 1 copy with storm.");
  assert.equal(publicEventSummary({ code: "stack.gravestorm.copy", summary: "B created 3 gravestorm copy/copies." }),
    "Created 3 copies with gravestorm.");
  assert.equal(publicEventSummary({ code: "priority.pass", summary: "A passed priority." }), "A passed priority.");
  assert.equal(publicEventSummary({ code: "priority.pass", summary: "" }), "Game event recorded.");
  const island = (ref: string) => ref === "B19" ? "Island" : undefined;
  assert.equal(publicEventSummary({ code: "mana.ability", summary: "B activated B19 intrinsic_island for mana." }, island),
    "Activated Island for mana.");
  assert.equal(publicEventSummary({ code: "mana.produce", summary: "B tapped B19 for {'U': 1}." }, island),
    "Tapped Island for 1 blue mana.");
  assert.equal(publicEventSummary({ code: "mana.produce", summary: "A tapped A19 for {'B': 1, 'R': 2}." }, island),
    "Tapped a mana source for 1 black and 2 red mana.");
  assert.equal(publicEventSummary({ code: "mana.undo", summary: "B undid B19's mana activation." }, island),
    "Undid mana from Island.");
});

test("an update keeps both personal library movements and the latest public activity", () => {
  const events = [
    { id: 1, code: "card.mill", actor: "B", summary: "A milled 4 card(s).", importance: 1 },
    { id: 2, code: "card.draw", actor: "A", summary: "A drew 1 card(s).", importance: 1 },
    { id: 3, code: "card.draw.private", actor: "A", summary: "A drew Island.", importance: 1 },
    { id: 4, code: "card.draw", actor: "A", summary: "A drew 1 card(s).", importance: 1 },
    { id: 5, code: "stack.cast", actor: "C", summary: "C cast S4 Negate.", importance: 1 },
  ];
  assert.deepEqual(summarizeTableActivity(events, "A"), {
    ownText: "You milled 4 cards and drew 2 cards.",
    drew: true, milled: true, latestPublic: events[4],
  });
  assert.equal(summarizeTableActivity(events, "B").ownText, "");
  assert.equal(summarizeTableActivity(events, "").ownText, "");
  assert.equal(publicEventSummary(events[0]), "Seat A milled 4 cards.");
});

test("players see a readable action or choice when a label is missing", () => {
  assert.equal(actionTitle({ id: "activate:A18:ab1", action: "activate", label: "activate:A18:ab1" }), "Activate ability");
  assert.equal(actionTitle({ id: "unexpected_internal_action", action: "unexpected_internal_action" }), "Make a choice");
  assert.equal(decisionDetail({ kind: "cleanup.discard", ctx: { count: 2 } }), "Discard 2 cards to reach your maximum hand size.");
});

test("mandatory selection metadata covers the named decision types", () => {
  for (const kind of ["mulligan.bottom", "cleanup.discard", "state.legend", "trigger.order", "combat.damage"]) {
    assert.equal(isMandatorySelection(kind), true, kind);
  }
  assert.equal(isMandatorySelection("priority"), false);
  assert.equal(decisionDetail({ kind: "trigger.order", ctx: { triggers: ["first", "second"] } }),
    "2 triggered abilities. Choose the order in which the abilities go on the stack.");
  assert.equal(decisionDetail({ kind: "trigger.order", ctx: { triggers: ["first", "second"], instruction: "Order bottom-to-top on the stack." } }),
    "2 triggered abilities. Order bottom-to-top on the stack.");
});

test("the hover cost uses the offered alternate price", () => {
  const offer = {
    id: "cast:A15", action: "cast", label: "Cast Faithless Looting — {R}", cost: "{R}",
    cost_options: [{ id: "flashback", requirements: { GENERIC: 2, R: 1 } }],
  };
  assert.equal(actionTitle(offer), "Cast Faithless Looting");
  assert.equal(cardActionCost([offer]), "{2}{R}");
  assert.equal(cardActionCost([{ ...offer, cost_options: [{ ...offer.cost_options[0], target_costs: { prices: [] } }] }]),
    "Cost depends on targets");
});

test("printed Phyrexian choices label the mana and life from the offer", () => {
  const action: LegalAction = {
    id: "cast:A15",
    action: "cast",
    cost_options: [
      { id: "printed-phyrexian-1", requirements: { R: 1 } },
      { id: "printed-phyrexian-2", requirements: {}, additional_life: 2 },
      { id: "printed-phyrexian-3", requirements: { GENERIC: 1, B: 1 }, additional_life: 2 },
      { id: "flashback", requirements: { U: 1 } },
    ],
  };
  assert.deepEqual(manaCostOptionLabels(action), {
    "printed-phyrexian-1": "Pay {R}",
    "printed-phyrexian-2": "Pay 2 life",
    "printed-phyrexian-3": "Pay {1}{B} and 2 life",
  });
});

test("stack trigger captions replace visible references and keep unavailable cards generic", () => {
  assert.equal(visibleObjectLabel("Blitz — sacrifice D87", (ref) => ref === "D87" ? "Etali, Primal Conqueror" : undefined),
    "Blitz — sacrifice Etali, Primal Conqueror");
  assert.equal(visibleObjectLabel("Sacrifice D87", () => undefined), "Sacrifice an unavailable card");
  assert.equal(visibleObjectLabel("A56: enter as a copy of A98", (ref) => ref === "A98" ? "Bitterblossom" : "Estrid's Invocation"),
    "Estrid's Invocation: enter as a copy of Bitterblossom");
});

test("hybrid mana choices show precisely what each option spends", () => {
  const offer: LegalAction = {
    id: "cast:A20", action: "cast",
    cost_options: [
      { id: "hybrid-1", kind: "hybrid", requirements: { B: 2 } },
      { id: "hybrid-2", kind: "hybrid", requirements: { B: 1, G: 1 } },
      { id: "hybrid-3", kind: "hybrid", requirements: { G: 2 } },
      { id: "flashback", requirements: { U: 1 } },
    ],
  };
  assert.deepEqual(manaCostOptionLabels(offer), {
    "hybrid-1": "Pay {B}{B}", "hybrid-2": "Pay {B}{G}", "hybrid-3": "Pay {G}{G}",
  });
  assert.deepEqual(manaCostOptionLabels({ ...offer, action: "activate", cost_options: [
    { id: "hybrid-1", requirements: { GENERIC: 2 } }, { id: "hybrid-2", requirements: { R: 1 } },
  ] }), { "hybrid-1": "Pay {2}", "hybrid-2": "Pay {R}" });
});

test("fixed material activation costs are reviewed before commitment", () => {
  const action = { id: "activate:1", action: "activate", cost_summary: { tap: true, life: 1, sac_self: true } };
  assert.equal(needsActivationConfirmation(action), true);
  assert.equal(activationCostLabel(action), "Tap this card · Sacrifice this card · Pay 1 life");
  assert.equal(needsActivationConfirmation({ ...action, cost_summary: { tap: true } }), false);
  assert.equal(needsActivationConfirmation({ ...action, cost_summary: { m: { GENERIC: 1 } } }), false);
  assert.equal(activationCostLabel({ ...action, cost_summary: { random_discard: 2 } }), "Discard 2 cards at random");
  assert.equal(activationCostLabel({ ...action, cost_summary: { loyalty: 2 } }), "+2 loyalty");
  assert.equal(activationCostLabel({ ...action, cost_summary: { loyalty: -1 } }), "−1 loyalty");
  assert.equal(activationCostLabel({ ...action, cost_summary: { loyalty: 0 } }), "0 loyalty");
});

test("active empty main phases label their intentional turn advance", () => {
  assert.equal(visibleActionLabel(pass, {
    activeSeat: "A", ownSeat: "A", phase: "precombat_main", stackDepth: 0,
  }), "Continue to combat");
  assert.equal(visibleActionLabel(pass, {
    activeSeat: "A", ownSeat: "A", phase: "postcombat_main", stackDepth: 0,
  }), "End turn");
});

test("pass intent identifies when the stack can advance", () => {
  assert.equal(visibleActionLabel(pass, {
    activeSeat: "A", ownSeat: "B", phase: "precombat_main", stackDepth: 0,
  }), "Pass priority");
  assert.equal(visibleActionLabel(pass, {
    activeSeat: "A", ownSeat: "A", phase: "precombat_main", stackDepth: 1,
  }), "Resolve");
});

test("turn presentation separates active player, priority, and exact step", () => {
  const value = presentTurn({
    turnSequence: 1,
    activeSeat: "A",
    prioritySeat: "B",
    phase: "beginning",
    step: "upkeep",
    combatDamageStep: 0,
    firstStrikeStep: false,
    lifecycleStatus: "active",
  });
  assert.equal(value.headline, "Seat A's Turn · Turn 1");
  assert.equal(value.priority, "Priority: Seat B");
  assert.equal(value.exactStep, "Upkeep");
  assert.equal(value.macroPhase, "upkeep");
  assert.equal(value.rail.find((entry) => entry.id === "upkeep")?.state, "current");
  assert.equal(value.rail.find((entry) => entry.id === "untap")?.state, "past");
});

test("turn presentation normalizes both main phases and combat damage", () => {
  const base = {
    turnSequence: 4,
    activeSeat: "B",
    prioritySeat: "B",
    combatDamageStep: 0,
    firstStrikeStep: false,
    lifecycleStatus: "active",
  };
  assert.equal(presentTurn({ ...base, phase: "precombat_main", step: "main" }).exactStep, "Main Phase 1");
  assert.equal(presentTurn({ ...base, phase: "postcombat_main", step: "main" }).exactStep, "Main Phase 2");
  assert.equal(presentTurn({ ...base, phase: "combat", step: "combat_damage", combatDamageStep: 1, firstStrikeStep: true }).exactStep, "First-Strike Damage");
  assert.equal(presentTurn({ ...base, phase: "combat", step: "combat_damage", combatDamageStep: 2, firstStrikeStep: true }).exactStep, "Combat Damage");
});

test("completed games replace live turn and priority presentation", () => {
  const value = presentTurn({
    turnSequence: 12,
    activeSeat: "A",
    prioritySeat: "B",
    phase: "ending",
    step: "cleanup",
    combatDamageStep: 0,
    firstStrikeStep: false,
    lifecycleStatus: "complete",
  });
  assert.equal(value.terminal, true);
  assert.equal(value.headline, "Game complete");
  assert.equal(value.priority, "No live priority");
});

test("the opening table describes mulligans before there is an active seat", () => {
  const value = presentTurn({
    turnSequence: 0, activeSeat: "", prioritySeat: "", phase: "setup", step: "",
    combatDamageStep: 0, firstStrikeStep: false, lifecycleStatus: "active",
  });
  assert.equal(value.headline, "Choosing opening hands");
  assert.equal(value.priority, "Before the first turn");
  assert.ok(value.rail.every((phase) => phase.state === "future"));
});

test("personal turn numbers prefer the active projection and never guess a round", () => {
  assert.equal(personalTurnNumber(2, 1), 2);
  assert.equal(personalTurnNumber(undefined, 3), 3);
  assert.equal(personalTurnNumber(0, 2), 2);
  assert.equal(personalTurnNumber(null, 0), undefined);
  assert.equal(personalTurnNumber(-1, 1.5), undefined);
});

test("recent activity labels each seat's own completed turn starts, including extra turns", () => {
  const events = [
    { id: 5, code: "turn.begin", summary: "Turn 7 began for A." },
    { id: 6, code: "card.draw", summary: "A drew 1 card." },
    { id: 11, code: "turn.begin", summary: "Turn 9 began for B." },
    { id: 18, code: "turn.begin", summary: "Turn 10 began for B (extra)." },
    { id: 19, code: "mana.ability", summary: "B activated a mana ability." },
    { id: 24, code: "turn.begin", summary: "Turn 11 began for C." },
  ];
  const turns = activityTurns(events, { A: { turns_begun: 3 }, B: { turns_begun: 4 }, C: { turns_begun: 3 } }, 11);
  assert.deepEqual([...turns.starts], [
    [24, { number: 3, extra: false }], [18, { number: 4, extra: true }], [11, { number: 3, extra: false }],
  ]);
  assert.deepEqual([...turns.labels], [[11, "Turn 3 · C"], [10, "Turn 4 · B (extra)"], [9, "Turn 3 · B"]]);
  assert.equal(turns.byEvent.get(19), 10);
  assert.equal(turns.byEvent.has(6), false);
  assert.equal(activityAction("mana.ability"), "mana");
  assert.equal(activityAction("state.commander_zone"), "movement");
  assert.equal(activityAction("effect.damage.prevented"), "outcomes");
  assert.equal(activityRowSummary("B declared 1 blocker(s).", "B"), "Declared 1 blocker.");
  assert.equal(activityRowSummary("Seat B drew 1 card.", "B"), "Drew 1 card.");
  assert.equal(activityRowSummary("B lost 2 life.", "B"), "Lost 2 life.");
  assert.equal(activityRowSummary("A player drew 1 card.", "A"), "A player drew 1 card.");
});


test("inspection keeps the Bear's printed order and renders the one new ability just once", () => {
  const printed = "This spell can't be countered. / Hexproof, haste";
  const reason = { operation: "add_ability", value: "Trample", source: "Goreclaw", source_ref: "A9" };
  const abilities = ["Hexproof", "Haste", "Trample"];
  const rows = ruleLines({ changes: [reason] }, printed, printed, abilities, ["Hexproof", "Haste"]);
  assert.deepEqual(rows.map(row => [row.text, row.change]), [
    ["This spell can't be countered.", undefined], ["Hexproof", undefined], ["haste", undefined], ["Trample", "added"],
  ]);
  assert.deepEqual(rows.at(-1)?.reasons, [reason]);
  assert.equal(ruleGroups(rows)[1].map(row => row.text).join(" · "), "Hexproof · Haste · Trample");
  const attack = "Whenever Goreclaw attacks, each creature you control with power 4 or greater gets +1/+1 and gains trample until end of turn.";
  const source = ["Creature spells you cast with power 4 or greater cost {2} less to cast.", attack];
  assert.equal(sourceHighlight(reason, source), attack);
  assert.equal(sourceHighlight({ operation: "modify_power_toughness", p: 1, q: 1 }, source), attack);
  assert.equal(sourceHighlight(reason, [...source, "Target creature gains trample."]), undefined);
  assert.equal(sourceHighlight(reason, ["Trample", "Whenever another creature gains flying, draw a card."]), undefined);
});

test("only the public referenced face is eligible for a source preview", () => {
  const reason = { source: "Grant", source_ref: "A9" };
  const linked = { n: "Grant", id: "A9", cid: "abc" };
  const view = { definitions: { abc: { n: "Grant", o: "Equipped creature has first strike. / Equip {2}" } },
    state: { players: { A: { bf: [linked], hand: [linked] } } } };
  const source = publicSource(reason, view);
  const text = paragraphs(String(source?.o));
  assert.equal(sourceHighlight({ operation: "add_ability", value: "First strike" }, text), text[0]);
  assert.equal(publicSource({ source: "Grant" }, view), undefined);
  Object.assign(linked, { fd: 1 });
  assert.equal(publicSource(reason, view), undefined);
  view.state.players.A.bf = [];
  assert.equal(publicSource(reason, view), undefined);
});

test("a printed keyword and parameter, a gained rule and a removed paragraph each appear once", () => {
  const before = "Flying, vigilance\nWard {1}\nThis creature can't block.";
  const after = "Vigilance\nWard {1}\nTrample";
  const rows = ruleLines({ text_mode: "override", text: after }, after, before,
    ["Vigilance", "Ward", "Trample"], ["Flying", "Vigilance", "Ward"]);
  assert.deepEqual(rows.map(row => [row.text.toLowerCase(), row.change]), [
    ["flying", "removed"], ["vigilance", undefined], ["ward {1}", undefined],
    ["trample", "added"], ["this creature can't block.", "removed"],
  ]);
  const jace = "+2: Each player draws a card.\n−10: Target player mills twenty cards.";
  assert.equal(ruleLines({}, jace, jace, ["Mill"], ["Mill"]).length, 2);
});

test("a wipe removes the actual Oracle paragraphs, with later gains preserved", () => {
  const wipe = { operation: "remove_all_abilities", source: "Aura", source_ref: "B1" };
  const rows = ruleLines({ text_mode: "override", text: "", changes: [wipe] },
    "", "Flying\nWhenever this attacks, draw a card.", ["Reach"], ["Flying"]);
  assert.deepEqual(rows.map(row => row.change), ["removed", "removed", "added"]);
  assert.deepEqual(rows[1].reasons, [wipe]);
  assert.equal(sourceHighlight(wipe, ["Enchant creature", "Enchanted creature loses all abilities."]),
    "Enchanted creature loses all abilities.");
});

test("mutate projects lower text and keywords once without inferring the top card's identity", () => {
  const lower = { n: "Heron", o: "Flying\nWhenever this creature mutates, draw a card.", k: ["Flying"] };
  const rows = ruleLines({ components: [{ n: "Bear", k: [], o: "" }, lower] }, "", "", ["Flying"], []);
  assert.deepEqual(rows.map(row => row.text), paragraphs(lower.o));
  assert.equal(rows[0].reasons?.[0].component, lower);
  assert.equal(rows[1].change, "added");
  assert.equal(sourceHighlight(rows[1].reasons![0], paragraphs(lower.o)), rows[1].text);
});

test("only the printed Battle face rotates and visible seats follow public control", () => {
  const battle = { id: "B3", n: "Invasion", protect: "B" };
  const front = { t: "Battle — Siege" };
  const back = { t: "Creature — Elemental" };
  const view = { definitions: {}, state: { players: { A: { bf: [battle] } } } };
  const definition = { faces: [{ ...front, o: "As a Siege enters, choose an opponent." }, { ...back, o: "Vigilance, haste" }] };
  assert.deepEqual(faceKeywords(battle, definition, ["Vigilance", "Haste"]), []);
  assert.deepEqual(faceKeywords({ ...battle, face: 1 }, definition, ["Vigilance", "Haste"]), ["Vigilance", "Haste"]);
  assert.equal(landscapePrint({ ...battle, t: "Creature" }, front, front), true);
  assert.equal(landscapePrint(battle, back, front), false);
  assert.equal(landscapePrint({ ...battle, fd: 1 }, front, front), false);
  assert.deepEqual(battleSeats(battle, view), { controller: "A", protector: "B" });
  assert.deepEqual(battleSeats({ ...battle, ctl: "C" }, view), { controller: "C", protector: "B" });
  assert.equal(battleSeats({ ...battle, n: "?" }, view), undefined);
  assert.equal(battleSeats({ ...battle, protect: null }, view), undefined);
});

test("an intrinsic replacement can highlight Riot without guessing from other haste mentions", () => {
  const riot = { operation: "add_ability", origin: "replacement", mechanic: "Riot", value: "haste" };
  const lines = ["Riot (This creature enters with your choice of a +1/+1 counter or haste.)",
    "Other creatures you control have haste."];
  assert.equal(sourceHighlight(riot, lines), lines[0]);
});

test("consecutive keyword attributes keep their costs, qualifications and unique order", () => {
  const text = "First strike, vigilance\nWard {2}\nHexproof from green\nVigilance";
  const keywords = ["First strike", "Vigilance", "Ward", "Hexproof"];
  const groups = ruleGroups(ruleLines({}, text, text, keywords, keywords));
  assert.equal(groups.length, 1);
  assert.deepEqual(groups[0].map(row => row.text), ["First strike", "Vigilance", "Ward {2}", "Hexproof from green"]);
});

test("modal effects preserve printed ordinals, symbols and ability boundaries", () => {
  const effects = modeEffects("Choose one —\n• Draw.\n• Add {G}.\nOther text.");
  assert.equal(effects.mode_2, "Add {G}.");
  assert.equal(effects.mode_3, undefined);
  assert.deepEqual(modeEffects("Choose one — / • Draw. / • Add {G}."), effects);
  assert.deepEqual(modeEffects("Choose —\n• Draw.\nChoose —\n• Add {G}."), {});
  assert.deepEqual(modeEffects(undefined), {});
});
