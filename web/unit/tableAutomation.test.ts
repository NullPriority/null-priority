import assert from "node:assert/strict";
import test from "node:test";

import { activationStopSignature, findSafeAutoPass, observePriorityStop, ownSpellResponseHold, immediateCastPass, priorityActivityHold, priorityHoldForScope,
  priorityResponseSignatures, readSourcePriorityYieldOffer, remainsOfCapturedStack, selectedPriorityStop,
  sourcePriorityYieldStatus, stackItemSignature, turnYieldProgress, PRIORITY_STOPS, type PriorityStop } from "../src/tableAutomation.ts";
import { loopFrame, opponentResponded, repeatableOffer } from "../src/loopShortcuts.ts";
import type { ProjectedView } from "../src/protocol.ts";
import { DEFAULT_TABLE_PREFERENCES, priorityStopsForTurn } from "../src/tablePreferences.ts";

test("a public trace does not change the captured stack's priority signature", () => {
  const item = { id: "S3", kind: "activated_ability", ctl: "A", targets: ["B2"] };
  const signature = stackItemSignature(item);
  assert.equal(stackItemSignature({ ...item, trace: { source: { ref: "A1" }, paid: { mana: { U: 2 } } } }), signature);
  assert.notEqual(stackItemSignature({ ...item, targets: ["B3"], trace: {} }), signature);
});

test("loop playback recognizes its own new stack occurrences and observes public opponent responses", () => {
  const ability = { id: "S31", kind: "activated_ability", ctl: "A", label: "Equip", targets: ["A7"] };
  const view = {
    principal: "pilot:A", decision: { kind: "priority", actor: "A" },
    state: { stack: [ability], turn: { seq: 3 }, players: {} },
    events: [
      { id: 3, c: "stack.cast", a: "C", pub: true },
      { id: 4, c: "priority.pass", a: "B", pub: true },
      { id: 5, c: "stack.cast", a: "A", pub: true },
      { id: 6, c: "stack.cast", a: "B", pub: false },
      { id: 7, c: "stack.activate", a: "B", pub: true },
    ],
  } as unknown as ProjectedView;
  const frame = loopFrame(view);
  const withAbility = (changes: object) => ({ ...view, state: { ...view.state, stack: [{ ...ability, ...changes }] } });
  assert.equal(loopFrame(withAbility({ id: "S32" })), frame);
  assert.notEqual(loopFrame(withAbility({ id: "S32", targets: ["A8"] })), frame);
  assert.notEqual(loopFrame(withAbility({ ctl: "B" })), frame);
  assert.equal(opponentResponded(view, 6), true);
  assert.equal(opponentResponded({ ...view, events: view.events.slice(0, 4) }, 3), false);
});

test("loop observation tolerates only renewed capabilities and the pilot's accumulating mana", () => {
  const action = { id: "activate:A12:ab1", action: "activate", expiry_revision: 20, proposal_fingerprint: "old" };
  const view = {
    principal: "pilot:A", decision: { kind: "priority", actor: "A" },
    state: { turn: { seq: 6, phase: "precombat_main", step: "main", active: "A" },
      players: { A: { life: 40, mana: { G: 1 }, bf: [{ id: "A12", tap: 0 }] },
        B: { life: 40, mana: { U: 1 }, bf: [] } }, stack: [] },
  } as unknown as ProjectedView;
  const initial = loopFrame(view);
  assert.ok(initial);
  const players = { A: { life: 40, mana: { G: 4 }, bf: [{ id: "A12", tap: 0 }] },
    B: { life: 40, mana: { U: 1 }, bf: [] } };
  assert.equal(loopFrame({ ...view, state: { ...view.state, players } }), initial);
  players.B.mana.U = 0;
  assert.notEqual(loopFrame({ ...view, state: { ...view.state, players } }), initial);
  assert.equal(loopFrame({ ...view, decision: { ...view.decision!, kind: "semantic.search" } }), null);
  assert.equal(repeatableOffer({ ...action, expiry_revision: 21, proposal_fingerprint: "renewed" }), repeatableOffer(action));
  assert.notEqual(repeatableOffer({ ...action, id: "activate:A14:ab1" }), repeatableOffer(action));
});

test("automatic passing accepts only pass, concede, and bare mana actions", () => {
  const pass = { action: "pass", id: "pass:1" };
  assert.equal(findSafeAutoPass([pass]), pass);
  assert.equal(
    findSafeAutoPass([pass, { action: "activate", mana_ability: true }]),
    pass,
  );
  assert.equal(findSafeAutoPass([pass, { action: "concede" }]), pass);
});

test("automatic passing stops for every meaningful action category", () => {
  for (const action of ["play_land", "cast", "activate", "undo_mana", "choose", "attack", "block"]) {
    assert.equal(
      findSafeAutoPass([{ action: "pass" }, { action }]),
      null,
      action,
    );
  }
  assert.equal(findSafeAutoPass([{ action: "concede" }]), null);
});

test("each armed phase stop holds only its first issued priority until the boundary changes", () => {
  const incoming = observePriorityStop(null, "turn-4/main-1", null);
  assert.deepEqual(incoming, { boundary: "turn-4/main-1", firstDecision: null, released: false });
  const first = observePriorityStop(incoming, "turn-4/main-1", "D18");
  assert.deepEqual(first, { boundary: "turn-4/main-1", firstDecision: "D18", released: false });
  assert.equal(observePriorityStop(first, "turn-4/main-1", null), first);
  assert.equal(observePriorityStop(first, "turn-4/main-1", "D22"), first);
  const explicit = { ...first!, released: true };
  assert.equal(observePriorityStop(explicit, "turn-4/main-1", "D18"), explicit);
  assert.deepEqual(observePriorityStop(explicit, "turn-4/main-2", "D38"), {
    boundary: "turn-4/main-2", firstDecision: "D38", released: false,
  });
  assert.equal(observePriorityStop(first, null, "D25"), null);
});

test("routine passing preserves complex mana choices", () => {
  const pass = { action: "pass", id: "pass:main" };
  assert.equal(findSafeAutoPass([pass]), pass);
  assert.equal(findSafeAutoPass([pass, {
    action: "activate", id: "mana", mana_ability: true, cost_summary: { sac_self: 1 },
  }]), null);
});

test("activity holds distinguish a new stack item, a graveyard change, and a graveyard effect on the stack", () => {
  const acknowledged = { stack: ["S1"], graveyard: "A1", graveyardStack: [] };
  const stack = { ...acknowledged, stack: ["S2", "S1"] };
  const graveyardSpell = { ...stack, graveyardStack: ["S2"] };
  const both = { stack: true, graveyard: true };
  assert.equal(priorityActivityHold(acknowledged, acknowledged, both), undefined);
  assert.equal(priorityActivityHold(acknowledged, stack, both), "New object on the stack");
  assert.equal(priorityActivityHold(acknowledged, { ...acknowledged, stack: [] }, both), undefined);
  assert.equal(priorityActivityHold(acknowledged, { ...acknowledged, graveyard: "A2" }, both), "Graveyard activity");
  assert.equal(priorityActivityHold(acknowledged, graveyardSpell, both), "Graveyard activity");
  assert.equal(priorityActivityHold(graveyardSpell, graveyardSpell, both), undefined);
  assert.equal(priorityActivityHold(acknowledged, graveyardSpell, { stack: false, graveyard: false }), undefined);
});

test("priority stops hold only the selected timing window, including the distinct damage steps", () => {
  assert.equal(selectedPriorityStop("precombat_main", "main", false, 0, ["combat"]), undefined);
  assert.equal(selectedPriorityStop("precombat_main", "main", false, 0, ["precombat_main"]), "First main phase");
  assert.equal(selectedPriorityStop("combat", "beginning_combat", false, 0, ["declare_attackers"]), undefined);
  assert.equal(selectedPriorityStop("combat", "declare_attackers", false, 0, ["declare_attackers"]), "After attackers are declared");
  assert.equal(selectedPriorityStop("combat", "combat_damage", true, 1, ["combat_damage"]), undefined);
  assert.equal(selectedPriorityStop("combat", "combat_damage", true, 1, ["first_strike_damage"]), "After first-strike damage");
  assert.equal(selectedPriorityStop("combat", "combat_damage", true, 2, ["first_strike_damage"]), undefined);
  assert.equal(selectedPriorityStop("combat", "combat_damage", true, 2, ["combat_damage"]), "After combat damage");
  assert.equal(selectedPriorityStop("combat", "end_combat", false, 0, ["combat"]), "End of combat");
  assert.equal(selectedPriorityStop("ending", "end_step", false, 0, ["before_my_turn"], true), "End step before your turn");
  assert.equal(selectedPriorityStop("ending", "end_step", false, 0, ["before_my_turn"], false), undefined);
  assert.equal(selectedPriorityStop("ending", "cleanup", false, 0, ["before_my_turn"], true), undefined);
});

test("global and active-seat priority stop scopes cover the supported Magic windows", () => {
  const windows: Record<PriorityStop, readonly [phase: string, step: string, firstStrike?: boolean, damageStep?: number]> = {
    upkeep: ["beginning", "upkeep"],
    draw: ["beginning", "draw"],
    precombat_main: ["precombat_main", "main"],
    combat: ["combat", "beginning_combat"],
    beginning_combat: ["combat", "beginning_combat"],
    declare_attackers: ["combat", "declare_attackers"],
    declare_blockers: ["combat", "declare_blockers"],
    first_strike_damage: ["combat", "combat_damage", true, 1],
    combat_damage: ["combat", "combat_damage", true, 2],
    end_combat: ["combat", "end_combat"],
    postcombat_main: ["postcombat_main", "main"],
    end_step: ["ending", "end_step"],
    before_my_turn: ["ending", "end_step"],
    cleanup: ["ending", "cleanup"],
  };
  for (const { id } of PRIORITY_STOPS) {
    const [phase, step, firstStrike = false, damageStep = 0] = windows[id];
    const global = { ...DEFAULT_TABLE_PREFERENCES, priorityStops: [id], seatPriorityStops: {} };
    const evaluate = (stops: readonly PriorityStop[], nextIsMine = false) => selectedPriorityStop(
      phase, step, firstStrike, damageStep, stops, nextIsMine,
    );
    if (id === "before_my_turn") {
      assert.equal(evaluate(priorityStopsForTurn(global, "B")), undefined);
      assert.equal(evaluate(priorityStopsForTurn(global, "B"), true), "End step before your turn");
    } else {
      const globalHold = evaluate(priorityStopsForTurn(global, "C"));
      const scoped = { ...global, priorityStops: [], seatPriorityStops: { B: [id] } };
      assert.ok(globalHold, id);
      assert.equal(evaluate(priorityStopsForTurn(scoped, "B")), globalHold, id);
      assert.equal(evaluate(priorityStopsForTurn(scoped, "C")), undefined, id);
    }
  }
  assert.equal(selectedPriorityStop("combat", "declare_attackers", false, 0, ["declare_attackers"], false, false), undefined);
  assert.equal(selectedPriorityStop("combat", "declare_attackers", false, 0, ["combat"], false, false), "After attackers are declared");
});

test("auto-mana ignores only tap-only mana colour choices", () => {
  const pass = { action: "pass" };
  const mana = { action: "activate", mana_ability: true, cost_summary: { tap: true },
    form: { v: 1, fields: [{ name: "mana_output" }] } };
  assert.equal(findSafeAutoPass([pass, mana], { autoMana: true }), pass);
  assert.equal(findSafeAutoPass([pass, mana], { autoMana: false }), null);
  assert.equal(findSafeAutoPass([pass, { ...mana, cost_summary: { life: 1 } }], { autoMana: true }), null);
  assert.equal(findSafeAutoPass([pass, { ...mana, form: { v: 1, fields: [{ name: "target" }] } }], { autoMana: true }), null);
});

test("optional-activation auto-pass leaves spell, land, and manual mana responses available", () => {
  const pass = { action: "pass" };
  const activation = { action: "activate", id: "activate:lantern", cost_summary: { sacrifice: true } };
  const window = { passWithOptionalActivations: true };
  assert.equal(findSafeAutoPass([pass, activation], window), pass);
  assert.equal(findSafeAutoPass([pass], window), pass);
  for (const action of ["cast", "play_land", "undo_mana", "decline"]) {
    assert.equal(findSafeAutoPass([pass, activation, { action }], window), null, action);
  }
});

test("an ignored activation survives renewal and stops again when its choices change", () => {
  const pass = { action: "pass" };
  const offered = {
    action: "activate", id: "activate:1", expiry_revision: 10, proposal_fingerprint: "first",
    cost_summary: { life: 1 }, form: { legal_refs: ["B"] },
  };
  const window = { ignoredActivations: new Map([[offered.id, activationStopSignature(offered)]]) };
  assert.equal(findSafeAutoPass([pass, offered], window), pass);
  const renewed = { ...offered, expiry_revision: 12, proposal_fingerprint: "renewed" };
  assert.equal(findSafeAutoPass([pass, renewed], window), pass);
  assert.equal(findSafeAutoPass([pass, { ...renewed, form: { legal_refs: ["B", "C"] } }], window), null);
  assert.equal(findSafeAutoPass([pass, { ...renewed, cost_summary: { life: 2 } }], window), null);
  assert.equal(findSafeAutoPass([pass, offered]), null);
});


test("routine mana can pass the active main without passing a strategic mana choice", () => {
  const pass = { action: "pass" };
  const mana = { action: "activate", mana_ability: true, cost_summary: { tap: 1 } };
  assert.equal(findSafeAutoPass([pass, mana]), pass);
  assert.equal(findSafeAutoPass([pass, mana, { action: "play_land" }]), null);
  assert.equal(findSafeAutoPass([pass, { ...mana, form: { fields: [] } }]), null);
  assert.equal(findSafeAutoPass([pass, { ...mana, cost_summary: { sac_self: 1 } }]), null);
});

test("immediate passes require auto-pass and an exact own cast receipt", () => {
  const move = {action:"cast", receipt:"accepted", revision:12};
  const spell = {kind:"spell", ctl:"A"};
  assert.equal(immediateCastPass(true,"A",spell,12,move),true);
  assert.equal(immediateCastPass(false,"A",spell,12,move),false);
  assert.equal(immediateCastPass(true,"B",spell,12,move),false);
  assert.equal(immediateCastPass(true,"A",spell,13,move),false);
  assert.equal(immediateCastPass(true,"A",spell,12,{...move,receipt:"rejected"}),false);
  assert.equal(immediateCastPass(true,"A",{...spell,kind:"triggered_ability"},12,move),false);
});

test("a represented response to your own spell stays available", () => {
  const pass = { action: "pass" };
  const mana = { action: "activate", mana_ability: true, cost_summary: { tap: 1 } };
  const response = { action: "activate", cost_summary: { sacrifice: 1 } };
  const spell = { kind: "spell", ctl: "A" };
  assert.equal(ownSpellResponseHold(spell, "A", [pass, mana]), false);
  assert.equal(ownSpellResponseHold(spell, "A", [pass, mana, response]), true);
  assert.equal(ownSpellResponseHold(spell, "B", [pass, response]), false);
  assert.equal(ownSpellResponseHold({ ...spell, kind: "spell_copy" }, "A", [pass, response]), false);
});

test("stack resolve consent covers only its original unmodified remaining suffix", () => {
  const captured = ["top:target-A", "middle", "bottom"];
  for (const current of [captured, ["middle", "bottom"], ["bottom"], []]) {
    assert.equal(remainsOfCapturedStack(captured, current), true);
  }
  for (const current of [["top:target-B", "middle", "bottom"], ["middle", "top:target-A", "bottom"],
    ["new-opponent-object", "bottom"], ["top:target-A", "bottom"]]) {
    assert.equal(remainsOfCapturedStack(captured, current), false);
  }
});

test("pass turn skips routine responses and preserves the player's configured stops", () => {
  assert.equal(priorityHoldForScope(true, false, "Response to your spell"), undefined);
  assert.equal(priorityHoldForScope(true, false, "Response to your spell", "Beginning of combat"), "Beginning of combat");
  assert.equal(priorityHoldForScope(true, false, undefined, "Graveyard activity"), "Graveyard activity");
  assert.equal(priorityHoldForScope(false, false, "Your turn"), "Your turn");
  assert.equal(priorityHoldForScope(true, true, undefined, "End step"), "Loop shortcut");
});

test("pass turn continues through every opponent and returns on the player's next turn", () => {
  const scope = { gameId: "current", seat: "B", startedTurn: 7, releasedPoint: "7/end/end_step/0" };
  for (const [turn, player] of [[7, "B"], [8, "D"], [9, "A"], [10, "C"]] as const) {
    assert.equal(turnYieldProgress(scope, "current", turn, player), "passing");
  }
  assert.equal(turnYieldProgress(scope, "current", 11, "B"), "returned");
  assert.equal(turnYieldProgress(scope, "current", 8, "B"), "returned", "an extra turn also returns control");
  assert.equal(turnYieldProgress(scope, "another-table", 11, "B"), "inactive");
  assert.equal(turnYieldProgress(scope, "current", 6, "B"), "inactive");
});

test("resolve stack continues through existing responses and stops for newly offered responses", () => {
  const pass = { action: "pass" };
  const noInputMana = { action: "activate", mana_ability: true, form: { v: 1, fields: [] }, cost_summary: { tap: 1 } };
  const response = { action: "activate", id: "return", expiry_revision: 10, proposal_fingerprint: "first" };
  const initial = priorityResponseSignatures([pass, noInputMana, response]);
  const renewed = { ...response, expiry_revision: 11, proposal_fingerprint: "renewed" };
  const changed = { ...renewed, form: { v: 1, fields: [{ name: "targets" }] } };
  assert.equal(initial.size, 1);
  assert.deepEqual(priorityResponseSignatures([pass, noInputMana, renewed]), initial);
  assert.equal(initial.has([...priorityResponseSignatures([changed])][0]), false);
  assert.equal(findSafeAutoPass([pass, noInputMana], { stackDepth: 1 }), pass);
  const stackItem = { id: "s1", targets: ["target-1"], source_priority_yield: { id: "old", targeted: false } };
  assert.equal(stackItemSignature(stackItem), stackItemSignature({ ...stackItem, source_priority_yield: { id: "renewed" } }));
  assert.notEqual(stackItemSignature(stackItem), stackItemSignature({ ...stackItem, targets: ["target-2"] }));
});

test("source yield requires the same opaque owner scope and passive exact top window", () => {
  const id = "f".repeat(64);
  const offer = readSourcePriorityYieldOffer({ id, targeted: false });
  assert.deepEqual(offer, { id, targeted: false });
  assert.equal(readSourcePriorityYieldOffer({ id: "not-opaque", targeted: false }), undefined);
  const pass = { action: "pass" };
  assert.equal(sourcePriorityYieldStatus(id, offer, "priority", [pass]), "ready");
  assert.equal(sourcePriorityYieldStatus("a".repeat(64), offer, "priority", [pass]), "inactive");
  assert.equal(sourcePriorityYieldStatus(id, undefined, "priority", [pass]), "inactive");
  assert.equal(sourcePriorityYieldStatus(id, undefined, "priority", [pass], true), "changed");
  assert.equal(sourcePriorityYieldStatus(id, { id, targeted: true }, "priority", [pass]), "targeted");
  assert.equal(sourcePriorityYieldStatus(id, offer, "semantic.target", []), "choice");
  assert.equal(sourcePriorityYieldStatus(id, offer, "priority", [pass, { action: "activate" }]), "response");
});


import {responseIntent, responseWindow} from "../src/table/responseIntent.ts";

test("queued removal only consumes the owner's fresh priority offer and expires at turn end", () => {
  const spell={id:"A1",incarnation:5,cid:"bolt",t:"Instant",n:"Lightning Bolt"};
  const state={turn:{seq:5},players:{A:{hand:[spell]}},stack:[]};
  const v={state,definitions:{},principal:"pilot:A",decision:null} as unknown as import("../src/protocol.ts").ProjectedView;
  const q=responseIntent(v,"game1",spell)!;
  assert.ok(q);
  assert.equal(responseIntent(v,"game1",{...spell,t:"Sorcery"}),undefined);
  assert.ok(responseIntent(v,"game1",{...spell,t:"Creature",k:["Flash"]}));
  assert.equal(responseIntent({...v,principal:"spectator"},"game1",spell),undefined);
  const cast={id:"cast:A1",card:"A1",action:"cast"};
  const decision={kind:"priority",id:"decision",cap:"fresh",legal_actions:[cast],actor:"B",allow:["pass","cast"],ctx:{},sim:0};
  const offered={...v,decision};
  assert.deepEqual(responseWindow(offered,"game1",q)?.offers,[]);
  assert.equal(responseWindow(offered,"game2",q),undefined);
  decision.actor="A";
  assert.deepEqual(responseWindow(offered,"game1",q)?.offers,[cast]);
  assert.equal(responseWindow({...offered,state:{...state,stack:[{id:"S1"}]}},"game1",q)?.changed,true);
  assert.equal(responseWindow({...offered,state:{...state,turn:{seq:6}}},"game1",q),undefined);
  spell.incarnation++;
  assert.equal(responseWindow(offered,"game1",q),undefined);
});

test("queued activation rejects another ability, revoked text, lost control and a hidden source", () => {
  const card={id:"A2",n:"Archivist",incarnation:2,t:"Creature",fd:0,activation_rows:[{ref:"draw",text:"Draw a card."}]};
  const state={turn:{seq:3},players:{A:{bf:[card]}},stack:[]};
  const action={id:"activate:A2:draw",source:"A2",ability:"draw",action:"activate"};
  const v={state,definitions:{},principal:"pilot:A",decision:{kind:"priority",actor:"A",cap:"current",legal_actions:[
    {...action,ability:"scry"},action]}} as unknown as import("../src/protocol.ts").ProjectedView;
  const q=responseIntent(v,"room",card,"draw")!;
  assert.deepEqual(responseWindow(v,"room",q)?.offers,[action]);
  assert.equal(responseWindow({...v,principal:"pilot:B"},"room",q),undefined);
  card.fd=1;
  assert.equal(responseWindow(v,"room",q),undefined);
  card.fd=0;
  card.activation_rows[0].text="Discard a card.";
  assert.equal(responseWindow(v,"room",q),undefined);
  card.activation_rows=[];
  assert.equal(responseWindow(v,"room",q),undefined);
});
