import assert from "node:assert/strict";
import test from "node:test";
import { list, record } from "../src/choices.ts";
import type { ProjectedView } from "../src/protocol.ts";
import { cardMotionCases, cardMotionFrames } from "../src/tabletop/dev/cardMotionCases.ts";
import { publicClashes } from "../src/tabletop/motion/combatClash.ts";
import { libraryShuffles } from "../src/tabletop/motion/libraryShuffle.ts";
import { planOutcomeCues } from "../src/tabletop/motion/planOutcomeMotion.ts";
import { resolutionPlan } from "../src/tabletop/motion/resolutionPlan.ts";

const base: ProjectedView = {
  principal: "pilot:A", viewRevision: 1, viewHash: "before", packetNumber: 1,
  definitions: {}, decision: null, events: [],
  state: { players: Object.fromEntries([..."ABCD"].map(seat => [seat, {
    in: 1, life: 40, hand_n: 1, lib_n: 75, gy: [], ex: [],
    ...(seat === "A" ? { hand: [{ id: "A4", n: "Forest", t: "Basic Land", cid: "test" }] } : {}),
    bf: [["Black", "B"], ["Green", "G"]].map(([n, color], i) =>
      ({ id: seat + i, owner: seat, ctl: seat, n, colors: [color], p: 2, q: 2, t: "Creature", cid: n })),
  }])) },
};
const player = (view: ProjectedView, seat = "A") => record(record(view.state.players)[seat]);
const field = (view: ProjectedView, seat = "A") => list(player(view, seat).bf).map(record);
const stack = (view: ProjectedView) => list(view.state.stack).map(record);
function pair(id: string) {
  const [a, b] = cardMotionFrames(id, base);
  return [{ view: a, scope: "demo" }, { view: b, scope: "demo" }] as const;
}

test("activations point to visible permanents and spells target the correct stack object", () => {
  for (const [id, name] of [["ability", "Grenzo, Dungeon Warden"], ["copy", "Lithoform Engine"], ["tokens", "Elspeth Tirel"]]) {
    const [before, after] = cardMotionFrames(id, base);
    const [activation, original] = stack(id === "ability" ? after : before);
    const ref = record(record(activation.trace).source).ref;
    assert.equal(activation.kind, "activated_ability");
    assert.equal(field(before).find(c => c.id === ref)?.n, name);
    assert.equal(field(after).find(c => c.id === ref)?.n, name);
    if (id === "copy") {
      assert.deepEqual(activation.targets, [original.id]);
      assert.equal(record(record(stack(after)[0].trace).source).ref, original.id);
    }
    if (id === "tokens") assert.deepEqual(field(after).filter(c => c.tok).map(c => c.n), Array(3).fill("Soldier"));
  }
  const [a, b] = pair("counter");
  const [response, victim] = stack(a.view);
  assert.equal(response.n, "Counterspell");
  assert.deepEqual(response.targets, [victim.id]);
  const [action] = resolutionPlan(a, b);
  assert.equal(action.sourceRef, response.id);
  assert.equal(action.targets[0].ref, victim.id);
  assert.equal(action.targets[0].kind, "stack");
  assert.deepEqual(stack(b.view), []);
});

test("Doom Blade avoids black creatures and Wrath leaves only indestructible creatures", () => {
  const [a, b] = pair("destroy");
  assert.equal(stack(a.view)[0].n, "Doom Blade");
  assert.deepEqual(stack(a.view)[0].targets, ["B1"]);
  assert.deepEqual(field(b.view, "B").map(c => c.n), ["Black"]);
  for (const id of ["sweep", "banish"]) {
    const [old, live] = pair(id);
    assert.equal(resolutionPlan(old, live)[0].total, 8);
    const survivors = [..."ABCD"].flatMap(seat => field(live.view, seat));
    assert.deepEqual(survivors.map(c => c.n), id === "sweep" ? ["Darksteel Myr"] : []);
  }
});

test("gallery keeps remote hands concealed and corroborates large public transfers", () => {
  for (const { id } of cardMotionCases) {
    for (const view of cardMotionFrames(id, base)) for (const seat of ["B", "C", "D"]) {
      assert.equal(player(view, seat).hand, undefined, id);
      assert.equal(player(view, seat).known_top, undefined, id);
    }
  }
  assert.equal(planOutcomeCues(...pair("grave-exile-many")).length, 85);
  for (const id of ["discard-many", "remote-discard"]) {
    const [move] = planOutcomeCues(...pair(id));
    assert.equal(move.kind === "pile" && move.count, 3);
  }
});

test("only explicitly shuffled examples lose the known top or add a shuffle after movement", () => {
  assert.equal(list(player(pair("put-back")[1].view).known_top).length, 1);
  for (const id of ["put-back", "search-hand"]) assert.deepEqual(libraryShuffles(...pair(id)), []);
  for (const id of ["put-back-shuffle", "search-shuffle"]) {
    const [a, b] = pair(id);
    assert.equal(player(b.view).known_top, undefined);
    assert.ok(libraryShuffles(a, b)[0].delay > 0);
  }
  assert.equal(libraryShuffles(...pair("shuffle-remote"))[0].seat, "B");
});

test("Revitalize resolves the gain before the draw and lands in its owner's graveyard", () => {
  const [a, b] = cardMotionFrames("restore", base);
  const [spell] = stack(a);
  assert.equal(spell.n, "Revitalize");
  assert.deepEqual(b.events.map(e => e.c), ["effect.life", "card.draw", "stack.resolve"]);
  assert.deepEqual(b.events[0].source, { v: 1, kind: "spell", label: spell.n });
  assert.deepEqual(b.events[0].life_cues, { v: 1, gains: { A: 3 }, losses: {} });
  assert.equal(player(b).life, 43);
  assert.equal(player(b).lib_n, 74);
  assert.equal(player(b).hand_n, 2);
  assert.equal(record(list(player(b).hand)[1]).id, record(b.events[1].motion).ref);
  const release = record(b.events[2].motion);
  assert.equal(release.ref, spell.id);
  const card = record(list(player(b).gy)[0]);
  assert.equal(card.n, spell.n);
  assert.deepEqual(release.arrival, { seat: "A", zone: "gy", ref: card.id });
});

test("the same trigger can gain life after its source has left play", () => {
  for (const id of ["life-permanent", "life-fallback", "drain"]) {
    const [a, b] = cardMotionFrames(id, base);
    const [trigger] = stack(a);
    const [life, release] = b.events;
    const drain = id === "drain";
    assert.equal(trigger.kind, "triggered_ability");
    assert.equal(trigger.n, drain ? "Zulaport Cutthroat" : "Blossoming Sands");
    assert.equal(release.c, "stack.resolve");
    assert.equal(record(release.motion).ref, trigger.id);
    assert.deepEqual(stack(b), []);
    assert.equal(life.c, "effect.life");
    assert.deepEqual(life.source, { v: 1, kind: "ability", label: trigger.n });
    assert.deepEqual(life.life_cues, { v: 1, gains: { A: 1 }, losses: drain ? { B: 1, C: 1, D: 1 } : {} });
    assert.equal(player(b).life, 41);
    for (const seat of ["B", "C", "D"]) assert.equal(player(b, seat).life, drain ? 39 : 40);
    if (drain) {
      assert.deepEqual(life.motion, { v: 1, kind: "opponent_loss", losses: { B: 1, C: 1, D: 1 } });
      assert.equal(record(list(player(a).gy)[0]).n, "Grizzly Bears");
    }
    if (id === "life-fallback") {
      assert.equal(trigger.trace, undefined);
      assert.equal(field(a).some(c => c.n === trigger.n), false);
      assert.equal(record(list(player(a).gy)[0]).n, trigger.n);
    } else {
      const ref = record(record(trigger.trace).source).ref;
      for (const view of [a, b]) assert.equal(field(view).find(c => c.id === ref)?.n, trigger.n);
    }
  }
});

test("Ponder leaves the next two cards in order only for the pilot who reordered them", () => {
  const [old, live] = pair("ponder");
  const ordered = list(player(old.view).known_top).map(record);
  assert.equal(ordered.length, 3);
  assert.equal(stack(old.view)[0].n, "Ponder");
  assert.equal(record(list(player(live.view).hand).at(-1)).id, ordered[0].id);
  assert.deepEqual(player(live.view).known_top, ordered.slice(1));
  assert.equal(player(live.view).lib_n, 74);
  assert.deepEqual(libraryShuffles(old, live), []);
  for (const principal of ["pilot:B", "spectator"]) {
    const other = structuredClone(base);
    other.principal = principal;
    delete player(other).hand;
    const [before, after] = cardMotionFrames("ponder", other);
    for (const view of [before, after]) {
      assert.equal(player(view).known_top, undefined);
      assert.equal(player(view).hand, undefined);
      assert.equal(player(view).public_top, undefined);
    }
    assert.equal(record(after.events[0].motion).ref, undefined);
    assert.equal(player(after).hand_n, 2);
  }
});

test("Blasphemous Act marks the surviving 20/20 and deals the same damage to every casualty", () => {
  const [old, live] = pair("blast");
  const [action] = resolutionPlan(old, live);
  assert.equal(action.family, "blast");
  assert.equal(action.source?.n, "Blasphemous Act");
  const bodies = [..."ABCD"].flatMap(seat => field(old.view, seat));
  assert.equal(action.total, bodies.length);
  const [batch, release, ...deaths] = live.view.events;
  assert.equal(batch.c, "effect.damage.fixed_set");
  assert.equal(release.c, "stack.resolve");
  assert.deepEqual(list(record(batch.motion).hits), bodies.map(card => ({
    recipient: { kind: "card", ref: card.id }, amount: 13,
  })));
  const survivors = [..."ABCD"].flatMap(seat => field(live.view, seat));
  assert.equal(survivors.length, 1);
  const [hydra] = survivors;
  assert.equal(hydra.n, "Primordial Hydra");
  assert.deepEqual([hydra.p, hydra.q, hydra.dmg], [20, 20, 13]);
  assert.equal(record(hydra.ctr)["+1/+1"], 20);
  const gone = deaths.filter(event => event.c === "permanent.destroyed");
  assert.deepEqual(gone.map(event => record(event.motion).ref), bodies.filter(c => c.id !== hydra.id).map(c => c.id));
  assert.equal(deaths.at(-1)?.c, "state.creatures_died");
});

test("first strike destroys the assigned blocker without a fabricated hit on a departed card", () => {
  const [old, live] = pair("death");
  const [clash] = publicClashes(old, live);
  const attacker = field(old.view).find(c => c.id === clash.attacker)!;
  const blocker = field(old.view, "B").find(c => c.id === clash.blocker)!;
  assert.ok(list(attacker.k).includes("First strike"));
  assert.ok(Number(attacker.p) >= Number(blocker.q));
  const combat = record(old.view.state.combat);
  assert.deepEqual(record(combat.blk)[clash.attacker], [clash.blocker]);
  assert.equal(record(combat.atk)[clash.attacker], "B");
  assert.equal(record(live.view.state.combat).first_strike_step, 1);
  assert.equal(record(live.view.events[0]).motion, undefined);
  assert.equal(record(list(player(live.view, "B").gy)[0]).id, clash.blocker);
  assert.equal(resolutionPlan(old, live)[0].combat, true);
});
