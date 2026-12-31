import test from "node:test";
import assert from "node:assert/strict";
import { parseLobbyRoute } from "../src/lobbyRoutes.ts";
import { allCases } from "../src/tabletop/dev/animationCases.ts";
import { battlefieldTurns } from "../src/tabletop/motion/planTapMotion.ts";
import { consecutiveMotion, planCombatCues, combatCueEntities } from "../src/tabletop/motion/planCues.ts";
import { planStackCues } from "../src/tabletop/motion/planStackMotion.ts";
import { planOutcomeCues } from "../src/tabletop/motion/planOutcomeMotion.ts";
import { defaults } from "../src/tabletop/audio/mix.ts";
import { describeSounds } from "../src/userAdmin/animations/soundReview.ts";
import { boardCases, type Faces } from "../src/userAdmin/animations/boardCases.ts";
import { resolveScene, scenesFor, sceneId, type Catalog } from "../src/userAdmin/animations/sceneCatalog.ts";
import { record, list } from "../src/choices.ts";

function samples() {
  // Stub only the local face lookup. Browser tests exercise hydrated captures.
  const cards: Faces = {};
  const data: Catalog = {
    version: 1, cases: [], cards: new Proxy(cards, {
      get(target, key: string) {
        return target[key] ??= {
          n: key, cid: String(Object.keys(target).length + 1).padStart(8, "0"),
          t: key === "Island" ? "Basic Land — Island" : "Creature", p: 1, q: 3,
        };
      },
    }),
  };
  const scenes = scenesFor(data);
  function pair(id: string) {
    const scene = scenes.find(row => row.id === id)!;
    const {before, after} = resolveScene(data, scene, "observed");
    return [{scope: id, view: before}, {scope: id, view: after}] as const;
  }
  return {data, scenes, pair};
}

test("animation library exposes the complete offline catalog under stable note identifiers", () => {
  assert.deepEqual(parseLobbyRoute("#/admin/animations"), {kind: "administration", section: "animations"});
  const { scenes, pair } = samples();
  assert.equal(scenes.length, allCases.length + boardCases.length);
  assert.equal(new Set(scenes.map(scene => scene.id)).size, scenes.length);
  for (const scene of scenes) {
    assert.match(sceneId(scene, "observed"), /^[a-zA-Z0-9._:/-]{1,128}$/);
    const [before, after] = pair(scene.id);
    if (scene.example?.figure) assert.equal(before.view, after.view);
    else assert.equal(consecutiveMotion(before, after), true, scene.id);
    for (const { view } of [before, after]) {
      assert.equal(view.decision, null);
      for (const seat of ["B", "C", "D"]) assert.equal(record(record(view.state.players)[seat]).hand, undefined);
    }
  }
});

test("reviewed boundaries refuse commands, wrong principals and disconnected observations", () => {
  const { data, pair } = samples();
  const [a,b] = pair("table/trigger");
  const observed = {before: a.view, after: b.view};
  data.cases = [{ id: "capture", name: "Trigger", variants: {observed} }];
  const scene = scenesFor(data)[0];
  assert.throws(() => resolveScene(data, scene, "observed"));
  for (const row of [a,b]) {
    row.view.principal = "spectator";
    delete record(record(row.view.state.players).A).hand;
  }
  assert.equal(resolveScene(data, scene, "observed").after, b.view);
  assert.notEqual(sceneId(scene, "step1"), sceneId(scene, "step2"));
  b.view.baseViewHash = "other";
  assert.throws(() => resolveScene(data, scene, "observed"));
  b.view.baseViewHash = a.view.viewHash;
  b.view.decision = {} as never;
  assert.throws(() => resolveScene(data, scene, "observed"));
});

test("new table cases reach stack, counter and hit planners", () => {
  const {pair} = samples();
  assert.equal(planStackCues(...pair("table/trigger"))[0].kind, "enter");
  for (const key of ["energy", "poison", "stats", "loyalty"]) {
    assert.ok(planOutcomeCues(...pair("table/" + key)).some(row => row.kind === "values"), key);
  }
  for (const key of ["double", "multiple"]) {
    const [,after] = pair("table/" + key);
    const cues = planCombatCues(0, after.view, combatCueEntities(after.view)).cues;
    assert.equal(cues.length, key === "double" ? 1 : 2);
    assert.equal(cues[0].step, key === "double" ? 2 : 1);
  }
});

test("public face turns stay on the same object and skip replacement and hidden cards", () => {
  const {pair} = samples();
  const [old, next] = pair("table/transform");
  assert.deepEqual([...battlefieldTurns(old, next).transforms], ["A951"]);
  const target = record(list(record(record(next.view.state.players).A).bf).at(-1));
  target.incarnation = 2;
  assert.equal(battlefieldTurns(old, next).transforms.size, 0);
  target.incarnation = 1;
  target.fd = true;
  assert.equal(battlefieldTurns(old, next).transforms.size, 0);
  delete target.fd;
  next.view.events.push({pub:true, id:20, c:"zone.move", motion:{kind:"depart",v:1,ref:"A951"}});
  assert.equal(battlefieldTurns(old, next).transforms.size, 0);
});

test("sound descriptions report actual buses and leave silence empty", () => {
  assert.deepEqual(describeSounds([], defaults), []);
  const cue = { bus:"spells", family:"damage", skin:"flame", pan:0, delay:0 } as const;
  assert.deepEqual(describeSounds([cue, cue, {bus:"cards", sample:"mana"}], {...defaults,cards:0}),
    ["Spell FX · damage · Wildfire ×2", "Card FX · mana (off)"]);
});
